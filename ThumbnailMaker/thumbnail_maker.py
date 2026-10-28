"""Thumbnail maker for FRC YouTube Uploader.

Reads the match schedule exported from FMS (CSV) and writes one 1920x1080 JPEG thumbnail per match, named so the
thumbnail watcher / uploader pick them up:
    Qualification 12 - Preview.jpg      Playoff 7 - Preview.jpg

Qualification vs playoff rows are recognised automatically, so the same window handles both schedule files.
Playoff rows that have no teams yet (the bracket fills in as the event goes) are skipped; run it again later.

Run with no arguments for the window, or from a terminal:
    python ThumbnailMaker\thumbnail_maker.py schedule.csv --out "C:\\path\\to\\folder" --event "Event name" --event "Date"
"""
import argparse
import csv
import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
LOGO = os.path.join(HERE, "images", "FIRSTRobotics_IconVert_RGB.png")
SETTINGS = os.path.join(HERE, "thumbnail_maker_settings.json")
DEFAULT_OUT = os.path.expandvars(r"%USERPROFILE%\OBS\FRC Match Recordings")
MAX_BYTES = 2 * 1024 * 1024           # YouTube's thumbnail size limit
VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".flv")

RED, BLUE = "#ED1C24", "#0066B3"
W, H = 1920, 1080
BOX_W, BOX_H, BOX_GAP_X, BOX_GAP_Y = 370, 150, 60, 40   # team boxes (a little bigger than FRUIT's)


def font(bold, size):
    for name in (("arialbd.ttf" if bold else "arial.ttf"), "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


# ---------------- reading the schedule ----------------
def team(value):
    """'369*' (surrogate) -> '369'; '' or anything that isn't a number -> None"""
    value = (value or "").strip().rstrip("*").strip()
    return value if value.isdigit() else None


def parse_schedule(path):
    """Returns (matches, notes). Each match: {'name', 'top', 'number', 'red': [3], 'blue': [3]}."""
    matches, notes = [], []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    for row in rows[1:]:
        if len(row) < 10:
            continue
        label = row[3].strip()
        if m := re.fullmatch(r"Qualification (\d+)", label):
            name, top, number = f"Qualification {m.group(1)}", "QUALS", m.group(1)
            seq = int(number)
        elif m := re.search(r"\(#(\d+)\)\s*$", label):            # "Match 3 (R1) (#3)", "Final 1 (#14)"
            n = seq = int(m.group(1))
            name = f"Playoff {n}"
            if label.startswith("Final"):
                top, number = "FINALS", ("3" if "Tiebreaker" in label else re.search(r"\d+", label).group())
            else:
                top, number = "PLAYOFF", str(n)
        else:
            continue                                             # lunch, breaks, footer text
        blue, red = [team(c) for c in row[4:7]], [team(c) for c in row[7:10]]
        if None in blue + red:
            notes.append(f"skipped {name}: teams not set yet")
            continue
        matches.append({"name": name, "seq": seq, "top": top, "number": number, "red": red, "blue": blue})
    return matches, notes


# ---------------- drawing ----------------
def fit_font(draw, text, bold, size, max_width, min_size=36):
    while size > min_size and draw.textlength(text, font=font(bold, size)) > max_width:
        size -= 4
    return font(bold, size)


def draw_logo(img, cx, cy, width):
    if os.path.exists(LOGO):
        logo = Image.open(LOGO).convert("RGBA")
        logo = logo.resize((width, int(logo.height * width / logo.width)))
        img.alpha_composite(logo, (cx - logo.width // 2, cy - logo.height // 2))


def draw_lines(draw, lines, cy, size, bold, gap, max_width=880, min_size=36):
    """Centered block of text lines (x=480) around height cy; each line shrinks to fit."""
    fonts = [fit_font(draw, l, bold, size, max_width, min_size) for l in lines]
    y = cy - (sum(f.size for f in fonts) + gap * (len(lines) - 1)) // 2
    for l, f in zip(lines, fonts):
        draw.text((480, y), l, font=f, fill="black", anchor="mt")
        y += f.size + gap


def event_block(draw, event_lines, cy=270):
    """Event name / location / date, top left. Smaller type as lines are added."""
    lines = [l for l in event_lines if l.strip()]
    if lines:
        draw_lines(draw, lines, cy, 96 if len(lines) <= 2 else 80 if len(lines) == 3 else 64, False, 14)
    return bool(lines)


def render(match, event_lines):
    img = Image.new("RGBA", (W, H), "white")
    draw = ImageDraw.Draw(img)

    draw_logo(img, 1450, 835, 520)       # FIRST logo, bottom right
    event_block(draw, event_lines)

    # team numbers: red column, blue column
    for color, x0, teams in ((RED, 1040, match["red"]), (BLUE, 1040 + BOX_W + BOX_GAP_X, match["blue"])):
        for i, t in enumerate(teams):
            y0 = 60 + (BOX_H + BOX_GAP_Y) * i
            draw.rounded_rectangle((x0, y0, x0 + BOX_W, y0 + BOX_H), fill=color, radius=18)
            draw.text((x0 + BOX_W // 2, y0 + BOX_H // 2), t, font=fit_font(draw, t, True, 112, BOX_W - 30),
                      fill="white", anchor="mm")

    # match label + big number, bottom left
    draw.text((480, 690), match["top"], font=font(True, 100), fill="black", anchor="md")
    draw.text((480, 690), match["number"], font=fit_font(draw, match["number"], False, 340, 880), fill="black", anchor="mt")
    return img.convert("RGB")


def render_custom(text_lines, event_lines):
    """Ceremony-style thumbnail (opening ceremonies, alliance selection, awards...): event text and your own big text
    on the left, the FIRST logo centered on the right."""
    img = Image.new("RGBA", (W, H), "white")
    draw = ImageDraw.Draw(img)
    draw_logo(img, 1440, 540, 640)
    has_event = event_block(draw, event_lines)
    lines = [l.strip() for l in text_lines if l.strip()]
    size = 170 if len(lines) <= 2 else 130 if len(lines) == 3 else 100
    draw_lines(draw, lines, 760 if has_event else 540, size, True, 10)
    return img.convert("RGB")


def custom_name(text_lines):
    """'Thumbnail - ALLIANCE SELECTION.jpg' (characters Windows doesn't allow in file names are dropped)"""
    text = re.sub(r'[\\/:*?"<>|]+', "", " ".join(l.strip() for l in text_lines if l.strip()))
    text = re.sub(r"\s+", " ", text).strip()
    return f"Thumbnail - {text}.jpg" if text else None


def save_jpeg(img, path):
    for quality in (92, 85, 75, 60):
        img.save(path, "JPEG", quality=quality)
        if os.path.getsize(path) <= MAX_BYTES:
            return


def uploaded_names(out_dir):
    """Lower-case file names in the 'Uploaded' folder inside the output folder (Windows ignores the capital U)."""
    try:
        for entry in os.scandir(out_dir):
            if entry.is_dir() and entry.name.lower() == "uploaded":
                return {f.lower() for f in os.listdir(entry.path)}
    except OSError:
        pass
    return set()


def already_uploaded(name, files):
    """True if the match's video ('Playoff 3.mp4') or its images ('Playoff 3 - Preview.jpg') were moved to Uploaded.
    'Playoff 1' does not match 'Playoff 10'."""
    n = name.lower()
    return any(f.startswith(n + " - ") or (f.startswith(n + ".") and f.endswith(VIDEO_EXTS)) for f in files)


def already_uploaded_file(out_dir, filename):
    return filename.lower() in uploaded_names(out_dir)


def generate(schedule, out_dir, event_lines, replace=False, log=print, start_at=None):
    """A match is skipped if it is already in the Uploaded folder, or if its thumbnail is already sitting in the output
    folder (unless replace=True)."""
    matches, notes = parse_schedule(schedule)
    os.makedirs(out_dir, exist_ok=True)
    done_files = uploaded_names(out_dir)
    made = 0
    already, before, kept = [], [], []
    for m in matches:
        if start_at and m["seq"] < start_at:
            before.append(m["name"])
            continue
        if already_uploaded(m["name"], done_files):
            already.append(m["name"])
            continue
        path = os.path.join(out_dir, f"{m['name']} - Preview.jpg")
        if os.path.exists(path) and not replace:
            kept.append(m["name"])
            continue
        save_jpeg(render(m, event_lines), path)
        made += 1
    if already:
        log(f"already uploaded (found in the Uploaded folder), skipped: {', '.join(already)}")
    if kept:
        log(f"thumbnail already in the recordings folder, left as is: {', '.join(kept)}")
    if before:
        log(f"before start number {start_at}, skipped {len(before)} match(es)")
    for n in notes:
        log(n)
    log(f"done: {made} thumbnail(s) written to {out_dir}")
    return made


def generate_custom(text_lines, out_dir, event_lines, replace=False, log=print):
    name = custom_name(text_lines)
    if not name:
        log("nothing to make: type the text for the thumbnail first")
        return 0
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name)
    if (os.path.exists(path) or already_uploaded_file(out_dir, name)) and not replace:
        log(f"{name} already exists (in the recordings or Uploaded folder), left as is; tick 'Re-make...' to replace it")
        return 0
    save_jpeg(render_custom(text_lines, event_lines), path)
    log(f"done: {name} written to {out_dir}")
    return 1


# ---------------- window ----------------
def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    s = load_settings()
    root = tk.Tk()
    root.title("FRC thumbnail maker")
    root.geometry("720x560")
    pad = {"padx": 8, "pady": 4}

    schedule = tk.StringVar(value=s.get("schedule", ""))
    out = tk.StringVar(value=s.get("out", DEFAULT_OUT))
    overwrite = tk.BooleanVar(value=False)

    def pick_schedule():
        p = filedialog.askopenfilename(title="Schedule CSV from FMS", filetypes=[("CSV", "*.csv"), ("All files", "*.*")],
                                       initialdir=os.path.dirname(schedule.get()) or HERE)
        if p:
            schedule.set(p)

    def pick_out():
        p = filedialog.askdirectory(title="Where to save the thumbnails", initialdir=out.get() or HERE)
        if p:
            out.set(os.path.normpath(p))

    tk.Label(root, text="Schedule CSV (qualification or playoff export from FMS)").grid(row=0, column=0, columnspan=3, sticky="w", **pad)
    tk.Entry(root, textvariable=schedule).grid(row=1, column=0, columnspan=2, sticky="we", **pad)
    tk.Button(root, text="Browse...", command=pick_schedule).grid(row=1, column=2, **pad)
    tk.Label(root, text="Save thumbnails in (your recordings folder)").grid(row=2, column=0, columnspan=3, sticky="w", **pad)
    tk.Entry(root, textvariable=out).grid(row=3, column=0, columnspan=2, sticky="we", **pad)
    tk.Button(root, text="Browse...", command=pick_out).grid(row=3, column=2, **pad)
    tk.Label(root, text="Shown top left, one line per row: event name, location, date").grid(
        row=4, column=0, columnspan=3, sticky="w", **pad)
    event = tk.Text(root, height=4, font=("Segoe UI", 11))
    event.insert("1.0", s.get("event", "Event Name\nLocation\nDate"))
    event.grid(row=5, column=0, columnspan=3, sticky="we", **pad)
    tk.Checkbutton(root, text="Re-make thumbnails that already exist (otherwise ones already in the recordings folder are left as they are)",
                   variable=overwrite).grid(row=6, column=0, columnspan=3, sticky="w", **pad)
    start_row = tk.Frame(root)
    start_row.grid(row=7, column=0, columnspan=3, sticky="w", **pad)
    tk.Label(start_row, text="Only make matches from number").pack(side="left")
    start_at = tk.Entry(start_row, width=5)
    start_at.pack(side="left", padx=4)
    tk.Label(start_row, text="on (blank = all). Matches already moved to the 'Uploaded' folder are always skipped.").pack(side="left")
    log = scrolledtext.ScrolledText(root, height=12, font=("Consolas", 10), state="disabled")
    log.grid(row=9, column=0, columnspan=3, sticky="nsew", **pad)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(9, weight=1)

    def say(text):
        log.configure(state="normal")
        log.insert("end", text + "\n")
        log.see("end")
        log.configure(state="disabled")
        root.update_idletasks()

    def go():
        if not os.path.isfile(schedule.get()):
            messagebox.showerror("FRC thumbnail maker", "Choose the schedule CSV first.")
            return
        lines = event.get("1.0", "end").splitlines()
        first = start_at.get().strip()
        if first and not first.isdigit():
            messagebox.showerror("FRC thumbnail maker", "'Only make matches from number' must be a number (or blank).")
            return
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump({"schedule": schedule.get(), "out": out.get(), "event": "\n".join(lines)}, f)
        except OSError:
            pass
        say(f"--- {os.path.basename(schedule.get())}")
        try:
            generate(schedule.get(), out.get(), lines, overwrite.get(), say, int(first) if first else None)
        except Exception as error:
            say(f"ERROR: {error!r}")
            messagebox.showerror("FRC thumbnail maker", f"Could not make thumbnails:\n{error}")

    def open_out():
        if os.path.isdir(out.get()):
            os.startfile(out.get())

    def clear_console():
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")

    def custom_dialog():
        dlg = tk.Toplevel(root)
        dlg.title("Custom thumbnail")
        dlg.transient(root)
        dlg.grab_set()
        dlg.geometry("520x300")
        tk.Label(dlg, text="Text for the left side, one line per row (e.g. ALLIANCE / SELECTION).\n"
                           "Saved as 'Thumbnail - <your text>.jpg'. The event lines from the main window go above it.",
                 justify="left").pack(anchor="w", padx=10, pady=(10, 4))
        box = tk.Text(dlg, height=5, font=("Segoe UI", 14, "bold"))
        box.pack(fill="x", padx=10, pady=4)
        box.focus_set()

        def create():
            lines = box.get("1.0", "end").splitlines()
            if not custom_name(lines):
                messagebox.showerror("Custom thumbnail", "Type the text for the thumbnail first.", parent=dlg)
                return
            say(f"--- custom: {' / '.join(l.strip() for l in lines if l.strip())}")
            try:
                generate_custom(lines, out.get(), event.get("1.0", "end").splitlines(), overwrite.get(), say)
            except Exception as error:
                say(f"ERROR: {error!r}")
                messagebox.showerror("Custom thumbnail", f"Could not make the thumbnail:\n{error}", parent=dlg)
                return
            dlg.destroy()

        row = tk.Frame(dlg)
        row.pack(anchor="w", padx=10, pady=8)
        tk.Button(row, text="Create thumbnail", command=create, font=("Segoe UI", 11, "bold")).pack(side="left", padx=4)
        tk.Button(row, text="Cancel", command=dlg.destroy).pack(side="left", padx=4)

    buttons = tk.Frame(root)
    buttons.grid(row=8, column=0, columnspan=3, sticky="w", **pad)
    tk.Button(buttons, text="Make thumbnails", command=go, font=("Segoe UI", 11, "bold")).pack(side="left", padx=4)
    tk.Button(buttons, text="Custom thumbnail...", command=custom_dialog).pack(side="left", padx=4)
    tk.Button(buttons, text="Open output folder", command=open_out).pack(side="left", padx=4)
    tk.Button(buttons, text="Clear console", command=clear_console).pack(side="left", padx=4)
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("schedule", nargs="?", help="schedule CSV exported from FMS (omit to open the window)")
    p.add_argument("--out", default=DEFAULT_OUT, help="folder for the thumbnails")
    p.add_argument("--event", action="append", default=[], help="event text line, repeat for more lines")
    p.add_argument("--replace", dest="replace_all", action="store_true",
                   help="re-make thumbnails that already exist in the output folder (default: leave them)")
    p.add_argument("--from", dest="start_at", type=int, help="only make matches numbered from this number on")
    p.add_argument("--custom", action="append", help="make a custom thumbnail instead; one --custom per line of text")
    a = p.parse_args()
    if a.custom:
        generate_custom(a.custom, os.path.expandvars(a.out), a.event, a.replace_all)
    elif not a.schedule:
        run_gui()
    else:
        generate(a.schedule, os.path.expandvars(a.out), a.event, a.replace_all, start_at=a.start_at)


if __name__ == "__main__":
    main()
