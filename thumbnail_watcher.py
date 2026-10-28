"""Keeps thumbnail.jpg in sync for FRC YouTube Uploader.

The uploader only uses a file named thumbnail.jpg (a real JPEG). This watches the recordings folder and, for the newest
video (the one "Get Newest File" will upload), copies "<video name> - Preview.jpg" to thumbnail.jpg.
e.g. Qualification 5.mp4  ->  Qualification 5 - Preview.jpg  ->  thumbnail.jpg

Run it next to the uploader and leave it running:
    python thumbnail_watcher.py [folder] [--suffix Preview]
Standard library only.
"""
import argparse
import filecmp
import os
import shutil
import time

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".flv")
MAX_THUMB_BYTES = 2 * 1024 * 1024  # YouTube's thumbnail size limit

parser = argparse.ArgumentParser()
parser.add_argument("folder", nargs="?", default=r"%USERPROFILE%\OBS\FRC Match Recordings")
parser.add_argument("--suffix", default="Preview", help='use "<video name> - <suffix>.jpg" as the thumbnail (default: Preview)')
parser.add_argument("--interval", type=float, default=2.0, help="seconds between checks")
args = parser.parse_args()
args.folder = os.path.expandvars(args.folder)  # expands %USERPROFILE% etc.

target = os.path.join(args.folder, "thumbnail.jpg")
suffix = args.suffix.lower()
managed = False  # True once thumbnail.jpg was written by this script (so we never delete a hand-made one)
last_msg = None


def say(msg):
    global last_msg
    if msg != last_msg:  # don't repeat the same line every poll
        print(time.strftime("%H:%M:%S"), msg, flush=True)
        last_msg = msg


def newest_video():
    vids = [f for f in os.scandir(args.folder) if f.is_file() and f.name.lower().endswith(VIDEO_EXTS)]
    return max(vids, key=lambda f: f.stat().st_mtime, default=None)


def find_preview(stem):
    want = f"{stem} - {suffix}.jpg".lower()
    for f in os.scandir(args.folder):
        if f.is_file() and f.name.lower() == want:
            return f.path
    return None


print(f"Watching {args.folder} (Ctrl+C to stop)")
while True:
    try:
        video = newest_video()
        if video is None:
            say("no video in folder yet")
        else:
            stem = os.path.splitext(video.name)[0]
            src = find_preview(stem)
            if src is None:
                say(f"{video.name}: no '{stem} - {args.suffix}.jpg' found")
                if managed and os.path.exists(target):
                    os.remove(target)  # don't let the previous match's thumbnail go on this video
                    managed = False
            elif os.path.getsize(src) > MAX_THUMB_BYTES:
                say(f"{os.path.basename(src)} is over 2 MB; YouTube will reject it as a thumbnail")
            elif not os.path.exists(target) or not filecmp.cmp(src, target, shallow=False):
                shutil.copyfile(src, target)
                managed = True
                say(f"thumbnail.jpg <- {os.path.basename(src)}")
    except OSError as e:  # file still being written / briefly locked
        say(f"waiting: {e}")
    time.sleep(args.interval)
