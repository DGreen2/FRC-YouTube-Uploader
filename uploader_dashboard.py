"""
Dashboard for FRC YouTube Uploader  ->  http://localhost:8765 (or the next free port)

Started by run_with_truststore.py. It reads the text the uploader prints (which also goes to the GUI's Status Output)
to show the current upload and a history, and looks at the recordings folder for the clips that are waiting.
Nothing here changes how the uploader works. Binds to this PC only.
"""
import collections
import datetime
import filecmp
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.join(os.path.expanduser("~"), ".frcuploader")
FORM_VALUES = os.path.join(HOME, "frc_form_values.json")
TOKEN_FILE = os.path.join(HOME, "frc-oauth2-youtube.json")
HISTORY_FILE = os.path.join(HOME, "dashboard_history.json")
QUOTA_FILE = os.path.join(HOME, "dashboard_quota.json")
VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".flv")
UPLOAD_COST = 1700     # YouTube API units for one upload + thumbnail + playlist (default daily quota is 10,000)
DEFAULT_QUOTA = 10000
# Files whose names start with one of these are recordings OBS has not renamed yet (e.g. "2026-10-25 02-44-34.mp4"),
# so the dashboard raises no warnings for them (no preview image, no sound).
IGNORE_PREFIXES = ("2026",)
SILENT_DB = -60        # a mean volume below this counts as no sound (same threshold as FRUIT's dashboard)
PORT = 8765
# Off by default: the dashboard is then only reachable from this PC. Set FRC_DASHBOARD_LAN=1 (see Start Uploader.bat)
# to let other computers on the same network open it too. It is read-only, but has no password.
LAN = os.environ.get("FRC_DASHBOARD_LAN", "").strip().lower() in ("1", "true", "yes", "on")
BIND = "0.0.0.0" if LAN else "127.0.0.1"

lock = threading.Lock()
started = time.time()
console = collections.deque(maxlen=250)
errors = collections.deque(maxlen=30)
history = []           # finished uploads, newest last
current = None         # the upload in progress
last_failure = None    # the most recent failed upload (cleared by the next successful one)
buffer = ""
online = {"ok": None, "checked": 0.0}
sizes = {}             # video path -> (time, size) to tell if it is still being written
account = {"name": None, "handle": None, "id": None, "error": None}   # the YouTube channel the saved sign-in belongs to


def now_s():
    return time.strftime("%H:%M:%S")


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    try:
        os.makedirs(HOME, exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)
    except OSError:
        pass


def quota_day():
    # YouTube quota resets at midnight Pacific; approximate with UTC-8
    return (datetime.datetime.utcnow() - datetime.timedelta(hours=8)).strftime("%Y-%m-%d")


def quota_used():
    q = load_json(QUOTA_FILE, {})
    return q.get("count", 0) * UPLOAD_COST if q.get("day") == quota_day() else 0


def add_quota():
    q = load_json(QUOTA_FILE, {})
    if q.get("day") != quota_day():
        q = {"day": quota_day(), "count": 0}
    q["count"] += 1
    save_json(QUOTA_FILE, q)


# ---------------- reading what the uploader prints ----------------
def feed(text):
    """Called with every piece of text the uploader prints."""
    global buffer
    with lock:
        buffer += text.replace("\r", "\n")
        *lines, buffer = buffer.split("\n")
        for line in lines:
            if line.strip():
                handle_line(line.strip())


def finish(ok, message=""):
    global current, last_failure
    if current is None:
        return
    last_failure = None if ok else {"file": current["file"], "message": message, "video_id": current.get("video_id")}
    current.update(ok=ok, message=message, ended=now_s(), progress=1.0 if ok else current.get("progress", 0))
    history.append(current)
    save_json(HISTORY_FILE, history[-200:])
    if ok:
        add_quota()
    current = None


def handle_line(line):
    global current, last_failure
    console.append(f"{now_s()}  {line}")
    m = re.match(r"Found (.+) to upload", line)
    if m:
        if current:
            finish(False, "interrupted")
        name = os.path.basename(m.group(1))
        dur, db = clip_media(folders()["where"], name)
        current = {"file": name, "dur": dur, "db": db, "title": "", "progress": 0.0, "started": now_s(),
                   "video_id": None, "thumb": None, "moved": False, "steps": ["found file"]}
        return
    if current is not None:
        if line.startswith("YouTube title is "):
            current["title"] = line[len("YouTube title is "):]
        elif (m := re.match(r"([\d.]+)% uploaded", line)):
            current["progress"] = float(m.group(1)) / 100
        elif (m := re.search(r"watch\?v=([\w-]+)", line)) and line.startswith("Video link"):
            current["video_id"] = m.group(1)
            current["steps"].append("uploaded")
        elif line.startswith("Thumbnail added"):
            current["thumb"] = True
            current["steps"].append("thumbnail set")
        elif "thumbnail.jpg does not exist" in line:
            current["thumb"] = False
        elif line.startswith("Added to playlist"):
            current["steps"].append("added to playlist")
        elif line.startswith("Moving file"):
            current["moved"] = True
        elif line.startswith("DONE UPLOADING"):
            finish(True)
            return
        elif line.startswith(("Failed to Upload", "Title cannot exceed", "Upload failed:", "An HTTP error")):
            finish(False, line)
            return
    elif line.startswith("Upload failed:"):   # failed before a file was picked
        last_failure = {"file": None, "message": line}
    low = line.lower()
    if any(k in low for k in ("error", "failed", "could not", "invalid_grant", "exceeded", "traceback")):
        errors.append({"t": now_s(), "message": line[:300]})


# ---------------- state ----------------
def folders():
    row = load_json(FORM_VALUES, [])
    where = row[0] if len(row) > 0 and isinstance(row[0], str) else ""
    sendto = row[21] if len(row) > 21 and isinstance(row[21], str) else ""
    return {"where": where, "sendto": sendto, "tba": row[15] if len(row) > 15 else None,
            "privacy": row[20] if len(row) > 20 else None, "event": row[5] if len(row) > 5 else "",
            "newest": row[19] if len(row) > 19 else None}


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
media = {}             # video path -> {"key": (mtime, size), "dur": seconds, "db": mean volume dB}
media_tools = {"ok": shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None}


def run_tool(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120, creationflags=NO_WINDOW)


def probe(path):
    """(duration seconds, mean volume dB) of a clip; either may be None"""
    dur = db = None
    out = run_tool(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).stdout.strip()
    if re.fullmatch(r"[\d.]+", out or ""):
        dur = float(out)
    err = run_tool(["ffmpeg", "-hide_banner", "-nostdin", "-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"]).stderr
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", err)
    if m:
        db = float(m.group(1))
    elif "Audio:" not in err:
        db = -91.0  # no audio stream at all counts as silent
    return dur, db


def media_loop():
    """Measure length and sound of each finished clip once (in the background; ffmpeg takes a few seconds)."""
    while True:
        try:
            where = folders()["where"]
            for v in waiting_videos(where):
                path = os.path.join(where, v["name"])
                key = (v["mtime"], v["mb"])
                if v["writing"] or (path in media and media[path]["key"] == key):
                    continue
                dur, db = probe(path)
                media[path] = {"key": key, "dur": dur, "db": db}
        except Exception:
            pass
        time.sleep(5)


def clip_media(where, name):
    m = media.get(os.path.join(where, name)) if where else None
    return (m["dur"], m["db"]) if m else (None, None)


def waiting_videos(where):
    out = []
    if not (where and os.path.isdir(where)):
        return out
    t = time.time()
    for f in os.scandir(where):
        if not (f.is_file() and f.name.lower().endswith(VIDEO_EXTS)):
            continue
        st = f.stat()
        prev = sizes.get(f.path)
        writing = (t - st.st_mtime < 15) or (prev is not None and st.st_size != prev[1])
        sizes[f.path] = (t, st.st_size)
        stem = os.path.splitext(f.name)[0]
        dur, db = clip_media(where, f.name)
        out.append({"name": f.name, "mb": round(st.st_size / 1e6), "dur": dur, "db": db, "time": time.strftime("%H:%M:%S", time.localtime(st.st_mtime)),
                    "writing": writing, "mtime": st.st_mtime, "ignored": f.name.startswith(IGNORE_PREFIXES),
                    "preview": any(n.lower() == f"{stem} - preview.jpg".lower() for n in os.listdir(where))})
    out.sort(key=lambda v: v["mtime"])
    return out


_thumb_cache = {"key": None, "source": None}


def thumbnail_source(where, waiting):
    """Name of the '<video> - Preview.jpg' that thumbnail.jpg is a copy of (None if no preview matches).
    Compared by content, and only re-checked when thumbnail.jpg or the set of preview files changes."""
    thumb = os.path.join(where, "thumbnail.jpg")
    try:
        st = os.stat(thumb)
        previews = [f for f in os.scandir(where) if f.is_file() and f.name.lower().endswith(" - preview.jpg")]
    except OSError:
        return None
    key = (st.st_mtime, st.st_size, tuple(sorted((f.name, f.stat().st_mtime) for f in previews)))
    if _thumb_cache["key"] == key:
        return _thumb_cache["source"]
    # most likely candidate first: the newest video's own preview, then the most recently saved ones
    newest = max((v for v in waiting if not v.get("ignored")), key=lambda v: v["mtime"], default=None)
    first = f"{os.path.splitext(newest['name'])[0]} - preview.jpg".lower() if newest else ""
    previews.sort(key=lambda f: (f.name.lower() != first, -f.stat().st_mtime))
    source = next((f.name for f in previews if f.stat().st_size == st.st_size and filecmp.cmp(f.path, thumb, shallow=False)), None)
    _thumb_cache.update(key=key, source=source)
    return source


def snapshot():
    cfg = folders()
    where = cfg["where"]
    waiting = waiting_videos(where)
    uploaded = 0
    if cfg["sendto"] and os.path.isdir(cfg["sendto"]):
        uploaded = len([f for f in os.listdir(cfg["sendto"]) if f.lower().endswith(VIDEO_EXTS)])
    thumb = os.path.join(where, "thumbnail.jpg") if where else ""
    alerts = []
    with lock:
        recent_errors = list(errors)
        if any("invalid_grant" in e["message"] for e in recent_errors):
            alerts.append("Google sign-in expired or revoked: close the uploader and run sign_in.py, then restart.")
        if any("uploadLimitExceeded" in e["message"] or "quotaExceeded" in e["message"] for e in recent_errors):
            alerts.append("YouTube upload/quota limit reached: uploads are paused or failing.")
        if last_failure:
            lf = last_failure
            after = (f"The video DID reach YouTube first (youtu.be/{lf['video_id']}): check it in Studio before resubmitting."
                     if lf.get("video_id") else "Nothing was uploaded: fix the problem and submit it again.")
            alerts.append(f"Upload FAILED{' for ' + lf['file'] if lf['file'] else ''}: {lf['message'].removeprefix('Upload failed: ')}. "
                          f"{after} (This clears after the next successful upload.)")
        snap = {"current": dict(current) if current else None, "history": list(history[-100:]),
                "console": list(console)[-60:], "errors": recent_errors[-8:]}
    if not os.path.exists(TOKEN_FILE):
        alerts.append("Not signed in to Google (no saved sign-in): run sign_in.py.")
    if online["ok"] is False:
        alerts.append("No internet connection to Google: uploads will fail until it's back (clips stay in the folder).")
    if not where or not os.path.isdir(where):
        alerts.append("Match Files Location is not set or doesn't exist (set it in the uploader's Event Values tab).")
    for v in waiting:
        if not v["preview"] and not v["writing"] and not v["ignored"]:
            alerts.append(f"No preview image for {v['name']} (expected '{os.path.splitext(v['name'])[0]} - Preview.jpg'): "
                          "it will upload without a thumbnail.")
            break
    if not media_tools["ok"]:
        alerts.append("ffmpeg/ffprobe not found on this PC: clip length and sound can't be checked.")
    else:
        silent = [v["name"] for v in waiting if v["db"] is not None and v["db"] < SILENT_DB and not v["ignored"]]
        if silent:
            alerts.append("No sound in: " + ", ".join(silent[:5]) + ("..." if len(silent) > 5 else ""))
    if current and current.get("db") is not None and current["db"] < SILENT_DB:
        alerts.append(f"The clip being uploaded ({current['file']}) has no sound.")
    used = quota_used()
    if used + UPLOAD_COST > DEFAULT_QUOTA:
        alerts.append(f"Estimated YouTube quota used today: {used} of {DEFAULT_QUOTA}. The next upload may fail unless your quota was raised.")
    snap.update({
        "now": now_s(), "uptime_min": round((time.time() - started) / 60), "alerts": alerts, "folders": cfg, "waiting": waiting,
        "uploaded_folder": uploaded, "signed_in": os.path.exists(TOKEN_FILE), "online": online["ok"], "account": dict(account),
        "thumbnail": {"exists": bool(thumb and os.path.exists(thumb)),
                      "time": time.strftime("%H:%M:%S", time.localtime(os.path.getmtime(thumb))) if thumb and os.path.exists(thumb) else None,
                      "mtime": os.path.getmtime(thumb) if thumb and os.path.exists(thumb) else None,
                      "source": thumbnail_source(where, waiting) if thumb and os.path.exists(thumb) else None},
        "quota": {"used": used, "limit": DEFAULT_QUOTA, "per_upload": UPLOAD_COST},
        "disk_free_gb": round(shutil.disk_usage(where).free / 1e9, 1) if where and os.path.isdir(where) else None,
    })
    return snap


def fetch_channel():
    """(title, @handle, channel id) of the signed-in channel. Costs 1 YouTube API quota unit."""
    import httplib2
    from oauth2client.file import Storage
    creds = Storage(TOKEN_FILE).get()
    if creds is None or creds.invalid:
        raise RuntimeError("no valid sign-in")
    http = creds.authorize(httplib2.Http(timeout=20))   # separate from the uploader's own connection
    resp, content = http.request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true")
    if resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status}")
    items = json.loads(content).get("items", [])
    if not items:
        raise RuntimeError("this Google account has no YouTube channel")
    return items[0]["snippet"].get("title"), items[0]["snippet"].get("customUrl"), items[0]["id"]


def account_loop():
    """Look up the channel once per sign-in (not on a timer, to save API quota); retry every minute if it fails."""
    last_key = None
    while True:
        try:
            if os.path.exists(TOKEN_FILE) and online["ok"] is not False:
                from oauth2client.file import Storage
                creds = Storage(TOKEN_FILE).get()
                key = getattr(creds, "refresh_token", None) or getattr(creds, "access_token", None)
                if key and key != last_key:
                    name, handle, cid = fetch_channel()
                    account.update(name=name, handle=handle, id=cid, error=None)
                    last_key = key
            elif not os.path.exists(TOKEN_FILE):
                account.update(name=None, handle=None, id=None, error=None)
                last_key = None
        except Exception as e:
            account["error"] = str(e)[:120]
        time.sleep(60 if account["error"] else 10)


def checker_loop():
    while True:
        try:
            socket.create_connection(("www.googleapis.com", 443), timeout=4).close()
            online["ok"] = True
        except OSError:
            online["ok"] = False
        online["checked"] = time.time()
        time.sleep(15)


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Uploader Dashboard</title><style>
:root{--bg:#f4f5f7;--fg:#16181d;--card:#fff;--line:#dfe2e7;--mute:#6b7280;--ok:#15803d;--bad:#c81e1e;--warn:#b45309;--busy:#2563eb}
@media (prefers-color-scheme:dark){:root{--bg:#0e1014;--fg:#e9ebef;--card:#181b21;--line:#2a2f38;--mute:#9aa2ad;--ok:#4ade80;--bad:#f87171;--warn:#fbbf24;--busy:#93c5fd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,Segoe UI,sans-serif}
main{max-width:1200px;margin:0 auto;padding:16px}header{display:flex;flex-wrap:wrap;gap:12px;align-items:baseline;justify-content:space-between;margin-bottom:12px}
h1{font-size:20px;margin:0}h2{margin:0 0 6px;font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--mute);font-weight:600}
.mute{color:var(--mute)}.small{font-size:12px}.rcw{font-size:10px;font-weight:400;margin-left:8px}.grid{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));margin-bottom:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}.big{font-size:24px;font-weight:700;line-height:1.15}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}.busy{color:var(--busy)}
.alert{border:1px solid var(--bad);color:var(--bad);background:var(--card);border-radius:8px;padding:8px 12px;margin-bottom:8px;font-weight:600;display:flex;gap:12px;align-items:flex-start;justify-content:space-between}
.alert .x{background:none;border:0;color:inherit;font-size:20px;line-height:1;cursor:pointer;padding:0 4px;opacity:.7}.alert .x:hover{opacity:1}
.bar{height:10px;background:var(--line);border-radius:5px;overflow:hidden;margin-top:8px}.bar>i{display:block;height:100%;background:var(--busy);transition:width .5s}
.tbl{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px}table{width:100%;border-collapse:collapse}
th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}th{font-size:12px;color:var(--mute);font-weight:600}
th{position:relative}.rs{table-layout:fixed}.rs th,.rs td{overflow:hidden;text-overflow:ellipsis}
.grip{position:absolute;top:0;right:0;width:8px;height:100%;cursor:col-resize;touch-action:none;user-select:none}.grip:hover{background:var(--line)}
a{color:var(--busy)}pre{margin:0;max-height:260px;overflow:auto;font:12px/1.4 Consolas,monospace;white-space:pre-wrap}
.counts{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;text-align:center}.counts b{display:block;font-size:22px}
</style></head><body><main>
<header><div><h1>FRC YouTube Uploader</h1><div class="small mute" id="sub"></div></div><div class="small mute" id="upd"></div></header>
<div id="alerts"></div>
<div class="grid">
 <div class="card" style="grid-column:span 2"><h2>Uploading now</h2><div id="cur"></div></div>
 <div class="card"><h2>Totals</h2><div class="counts" id="counts"></div></div>
 <div class="card"><h2>Health</h2><div id="thumbbox"></div><div id="health"></div></div>
</div>
<h2>Waiting in the recordings folder <a href="#" id="rcw-wait" class="mute rcw">reset column widths</a></h2>
<div class="tbl"><table><thead><tr><th>Video</th><th>Saved</th><th>Length</th><th>Sound</th><th>Size</th><th>Preview image</th><th>State</th></tr></thead><tbody id="wait"></tbody></table></div>
<h2>Uploaded this event <a href="#" id="rcw-hist" class="mute rcw">reset column widths</a></h2>
<div class="tbl"><table><thead><tr><th>Done</th><th>Video</th><th>Title</th><th>Length</th><th>Sound</th><th>Thumbnail</th><th>Result</th><th>Link</th></tr></thead><tbody id="hist"></tbody></table></div>
<div class="card"><h2>Uploader output</h2><pre id="log"></pre></div>
</main><script>
const $=id=>document.getElementById(id);
let dismissed=new Set(),shownAlerts=[];
try{dismissed=new Set(JSON.parse(localStorage.getItem('dismissedAlerts')||'[]'))}catch(e){}
const saveDismissed=()=>{try{localStorage.setItem('dismissedAlerts',JSON.stringify([...dismissed]))}catch(e){}};
const COLW={wait:[400,120,90,100,100,170,180],hist:[70,150,410,60,70,80,220,150]};  // default column widths in px
function initGrid(table,key){
 const ths=[...table.tHead.rows[0].cells];let saved=null;
 try{saved=JSON.parse(localStorage.getItem('colw:'+key))}catch(e){}
 const w=ths.map((_,i)=>saved&&saved.length===ths.length&&saved[i]>=30?saved[i]:COLW[key][i]);
 const cg=document.createElement('colgroup'),cols=ths.map(()=>cg.appendChild(document.createElement('col')));
 table.insertBefore(cg,table.firstChild);
 const apply=()=>{cols.forEach((c,i)=>c.style.width=w[i]+'px');table.style.width=w.reduce((a,b)=>a+b,0)+'px'};
 const save=()=>{try{localStorage.setItem('colw:'+key,JSON.stringify(w))}catch(e){}};
 ths.forEach((th,i)=>{const g=document.createElement('span');g.className='grip';g.title='Drag to resize, double-click to reset';th.appendChild(g);
  g.addEventListener('pointerdown',e=>{e.preventDefault();g.setPointerCapture(e.pointerId);const x0=e.clientX,w0=w[i];
   const mv=ev=>{w[i]=Math.max(30,Math.round(w0+ev.clientX-x0));apply()};
   const up=()=>{g.removeEventListener('pointermove',mv);g.removeEventListener('pointerup',up);save()};
   g.addEventListener('pointermove',mv);g.addEventListener('pointerup',up)});
  g.addEventListener('dblclick',()=>{w[i]=COLW[key][i];apply();save()})});
 table.classList.add('rs');apply();
 return ()=>{COLW[key].forEach((v,j)=>w[j]=v);apply();save()};
}
const resets=[initGrid($('wait').closest('table'),'wait'),initGrid($('hist').closest('table'),'hist')];
$('rcw-wait').addEventListener('click',e=>{e.preventDefault();resets[0]()});
$('rcw-hist').addEventListener('click',e=>{e.preventDefault();resets[1]()});
// only touch a table body when its content changed (keeps hover tooltips alive), and give every cell its full text as a tooltip
function setHtml(el,html){if(el._h===html)return;el._h=html;el.innerHTML=html;el.querySelectorAll('td').forEach(td=>td.title=td.textContent)}
let showThumb=false;
$('thumbbox').addEventListener('click',e=>{if(e.target.closest('#thumbtoggle')){e.preventDefault();showThumb=!showThumb}
 else if(e.target.closest('#thumbimg'))showThumb=false;else return;tick()});
$('alerts').addEventListener('click',e=>{const b=e.target.closest('.x');if(!b)return;
 const a=shownAlerts[+b.dataset.i];if(a!==undefined){dismissed.add(a);saveDismissed()}
 b.closest('.alert').remove()});
const dur=s=>s==null?'<span class="mute">…</span>':Math.floor(s/60)+':'+String(Math.round(s%60)).padStart(2,'0');
const snd=db=>db==null?'<span class="mute">…</span>':db<-60?'<span class="bad">SILENT</span>':'<span class="ok">'+db.toFixed(0)+' dB</span>';
const acct=a=>!a?'':a.name?' as <b>'+esc(a.name)+'</b>'+(a.handle?' ('+esc(a.handle)+')':''):a.error?' <span class="warn">(channel unknown: '+esc(a.error)+')</span>':' <span class="mute">(checking channel…)</span>';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function tick(){
 let d;try{d=await (await fetch('/api/state')).json()}catch(e){$('upd').innerHTML='<span class="bad">dashboard not responding</span>';return}
 const c=d.current,f=d.folders||{};
 $('upd').textContent='updated '+d.now;
 $('sub').innerHTML=`${esc(f.event||'')} · privacy ${esc(f.privacy||'?')} · TBA ${f.tba?'on':'off'} · Google ${d.signed_in?'<span class="ok">signed in</span>'+acct(d.account):'<span class="bad">not signed in</span>'} · internet ${d.online===null?'…':d.online?'<span class="ok">ok</span>':'<span class="bad">down</span>'}`;
 const cur=d.alerts||[];
 let pruned=false;for(const a of [...dismissed])if(!cur.includes(a)){dismissed.delete(a);pruned=true}  // a cleared problem that comes back shows again
 if(pruned)saveDismissed();
 shownAlerts=cur.filter(a=>!dismissed.has(a));
 $('alerts').innerHTML=shownAlerts.map((a,i)=>`<div class="alert"><span>${esc(a)}</span><button class="x" data-i="${i}" title="Dismiss" aria-label="Dismiss">×</button></div>`).join('');
 $('cur').innerHTML=c?`<div class="big busy">${esc(c.file)}</div><div class="small mute">${esc(c.title||'')}</div><div class="small">length ${dur(c.dur)} · sound ${snd(c.db)}</div>
   <div class="bar"><i style="width:${Math.round(c.progress*100)}%"></i></div><div class="small">${Math.round(c.progress*100)}% · started ${c.started} · ${esc((c.steps||[]).join(' → '))}</div>`:
   `<div class="big mute">idle</div><div class="small mute">${d.waiting.filter(v=>!v.writing).length} video(s) waiting; start an upload in the uploader.</div>`;
 const ok=d.history.filter(h=>h.ok).length,bad=d.history.length-ok;
 $('counts').innerHTML=`<div><b class="ok">${ok}</b><span class="small mute">uploaded</span></div><div><b class="${bad?'bad':''}">${bad}</b><span class="small mute">failed</span></div><div><b>${d.waiting.length}</b><span class="small mute">waiting</span></div>`;
 const q=d.quota,pct=Math.min(100,Math.round(q.used/q.limit*100));
 const t=d.thumbnail;  // thumbnail.jpg line: click the source file name to show the picture, click the picture to hide it
 setHtml($('thumbbox'),`<div>thumbnail.jpg: ${t.exists?'<span class="ok">present</span> <span class="small mute">('+t.time+')</span>':'<span class="warn">none</span>'}</div>`+
  (t.exists?`<div class="small"><a href="#" id="thumbtoggle" title="Click to ${showThumb?'hide':'show'} the picture">${t.source?esc(t.source):'(source file unknown)'}</a></div>`+
   (showThumb?`<img id="thumbimg" src="/thumbnail.jpg?v=${t.mtime}" title="Click to hide" alt="current thumbnail" style="width:100%;margin-top:6px;border-radius:6px;cursor:pointer;display:block">`:''):''));
 $('health').innerHTML=`<div>moved to uploaded folder: ${d.uploaded_folder}</div>
  <div>disk free: ${d.disk_free_gb??'?'} GB</div>
  <div>est. API quota today: ${q.used} / ${q.limit}</div><div class="bar"><i style="width:${pct}%;background:${pct>=80?'var(--bad)':'var(--busy)'}"></i></div>`;
 setHtml($('wait'),d.waiting.map(v=>`<tr><td><b>${esc(v.name)}</b></td><td>${v.time}</td><td>${dur(v.dur)}</td><td>${v.ignored?'<span class="mute">'+(v.db==null?'…':v.db.toFixed(0)+' dB')+'</span>':snd(v.db)}</td><td>${v.mb} MB</td><td>${v.preview?'<span class="ok">yes</span>':v.ignored?'<span class="mute">—</span>':'<span class="warn">missing</span>'}</td><td>${v.writing?'<span class="warn">still recording</span>':'ready'}</td></tr>`).join('')||'<tr><td colspan="7" class="mute">nothing waiting</td></tr>');
 setHtml($('hist'),d.history.slice().reverse().map(h=>`<tr><td>${h.ended||''}</td><td>${esc(h.file)}</td><td>${esc(h.title)}</td><td>${h.dur==null?'':dur(h.dur)}</td><td>${h.db==null?'':snd(h.db)}</td><td>${h.thumb===true?'<span class="ok">yes</span>':h.thumb===false?'<span class="warn">no</span>':''}</td>
  <td class="${h.ok?'ok':'bad'}">${h.ok?'done'+(h.moved?' · moved':''):esc(h.message||'failed')}</td><td>${h.video_id?`<a target="_blank" href="https://youtu.be/${esc(h.video_id)}">youtu.be/${esc(h.video_id)}</a>`:''}</td></tr>`).join('')||'<tr><td colspan="8" class="mute">no uploads yet</td></tr>');
 const lg=$('log'),atEnd=lg.scrollTop+lg.clientHeight>=lg.scrollHeight-20;lg.textContent=(d.console||[]).join('\n');if(atEnd)lg.scrollTop=lg.scrollHeight;
}
tick();setInterval(tick,2000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/":
            return self.send(200, PAGE, "text/html; charset=utf-8")
        if self.path.split("?")[0] == "/api/state":
            return self.send(200, json.dumps(snapshot(), default=str), "application/json")
        if self.path.split("?")[0] == "/thumbnail.jpg":
            # only thumbnail.jpg in the uploader's video folder; the page adds ?v=<mtime> so the browser can cache it
            where = folders()["where"]
            path = os.path.join(where, "thumbnail.jpg") if where else ""
            if path and os.path.isfile(path):
                with open(path, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "max-age=3600")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
        self.send(404, b"not found", "text/plain")


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows, reuse would let us bind a port another program already serves


def lan_addresses():
    """This PC's IPv4 addresses on the network (for showing the address other computers should use)."""
    import socket
    found = []
    try:  # the address the PC would use to reach the network (nothing is sent)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        found.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    out = []
    for ip in found:
        if ip and not ip.startswith(("127.", "169.254.", "0.")) and ip not in out:
            out.append(ip)
    return out


def start():
    """Start in the background on 8765, or the next free port. Returns the port, or None."""
    global PORT, history
    history = load_json(HISTORY_FILE, [])
    for port in range(8765, 8785):
        try:
            server = Server((BIND, port), Handler)
            break
        except OSError:
            continue
    else:
        return None
    PORT = port
    threading.Thread(target=checker_loop, daemon=True).start()
    threading.Thread(target=account_loop, daemon=True).start()
    if media_tools["ok"]:
        threading.Thread(target=media_loop, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return port
