#!/usr/bin/env python3

import os
import re
import json
import time
import shutil
import hashlib
import datetime as dt

import requests
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from . import consts
from .youtube import upload, RETRIABLE_EXCEPTIONS, RETRIABLE_STATUS_CODES

from cachecontrol import CacheControl
from cachecontrol.heuristics import ExpiresAfter

app_id = {"X-TBA-App-Id": ""}
trusted_auth = {"X-TBA-Auth-Id": "", "X-TBA-Auth-Sig": ""}

s = requests.Session()
s = CacheControl(s, heuristic=ExpiresAfter(minutes=1))
s.headers.update(app_id)


"""Utility Functions"""


def convert_bytes(num):
    for x in consts.sizes:
        if num < 1024.0:
            return "%3.1f %s" % (num, x)
        num /= 1024.0


def file_size(path):
    file_info = os.stat(path)
    return convert_bytes(file_info.st_size)


"""YouTube Title Generators"""


def quals_yt_title(options):
    return options.title if not options.replay else f"{options.title} Replay"


def quarters_yt_title(options):
    mnum = options.mnum
    if mnum <= 8:
        return (
            f"{options.ename} - Quarterfinal Match {mnum}"
            if not options.replay
            else f"{options.ename} - Quarterfinal Match {mnum} Replay"
        )
    elif mnum <= 12:
        mnum -= 8
        return (
            f"{options.ename} - Quarterfinal Tiebreaker {mnum}"
            if not options.replay
            else f"{options.ename} - Quarterfinal Tiebreaker {mnum} Replay"
        )
    else:
        raise ValueError("options.mnum must be within 1 and 12")


def semis_yt_title(options):
    mnum = options.mnum
    if mnum <= 4:
        return (
            f"{options.ename} - Semifinal Match {mnum}"
            if not options.replay
            else f"{options.ename} - Semifinal Match {mnum} Replay"
        )
    elif mnum <= 6:
        mnum -= 4
        return (
            f"{options.ename} - Semifinal Tiebreaker {mnum}"
            if not options.replay
            else f"{options.ename} - Semifinal Tiebreaker {mnum} Replay"
        )
    else:
        raise ValueError("options.mnum must be within 1 and 6")


def finals_yt_title(options):
    return (
        f"{options.ename} - Final Match {options.mnum}"
        if not options.replay
        else f"{options.ename} - Final Match {options.mnum} Replay"
    )


def playoffs_yt_title(options):
    """Double-elimination playoffs numbered 1-16 (as in FMS): 1-13 are bracket matches, 14-15 finals, 16 the tiebreaker."""
    mnum = options.mnum
    if 1 <= mnum <= 13:
        title = f"{options.ename} - Playoff Match {mnum}"
    elif mnum in (14, 15):
        title = f"{options.ename} - Final Match {mnum - 13}"
    elif mnum == 16:
        title = f"{options.ename} - Final Tiebreaker"
    else:
        raise ValueError("options.mnum must be within 1 and 16 for playoffs")
    return f"{title} Replay" if options.replay else title


def ceremonies_yt_title(options):
    title = None
    if options.ceremonies is 1:
        if not options.eday:
            title = f"{options.ename} - {options.day} Opening Ceremonies"
        else:
            title = f"{options.ename} - Day {options.eday} Opening Ceremonies"
    elif options.ceremonies is 2:
        title = f"{options.ename} - Alliance Selection"
    elif options.ceremonies is 3:
        if not options.eday:
            title = f"{options.ename} - Closing Ceremonies"
        else:
            title = f"{options.ename} - Day {options.eday} Closing Ceremonies"
    elif options.ceremonies is 4:
        title = f"{options.ename} - Highlight Reel"
    return title


"""File Location Functions"""


def quals_filename(options):
    file = None
    for f in options.files:
        fl = f.lower()
        if all(
            [
                " " + str(options.mnum) + "." in fl
                and any(k in fl for k in ("qual", "qualification", "qm"))
            ]
        ):
            if options.replay:
                if "replay" in fl:
                    file = f
                    break
            else:
                if "replay" not in fl:
                    file = f
                    break
    return file


def quarters_filename(options):
    file = None
    if 1 <= options.mnum <= 8:
        for f in options.files:
            fl = f.lower()
            if all(
                k in fl for k in ("quarter", "final", " " + str(options.mnum) + ".")
            ):
                if "tiebreak" not in fl:
                    if options.replay:
                        if "replay" in fl:
                            file = f
                            break
                    else:
                        if "replay" not in fl:
                            file = f
                            break
    elif 9 <= options.mnum <= 12:
        mnum = options.mnum - 8
        for f in options.files:
            fl = f.lower()
            if all(
                k in fl for k in ("quarter", "tiebreak", "final", " " + str(mnum) + ".")
            ):
                if options.replay:
                    if "replay" in fl:
                        file = f
                        break
                else:
                    if "replay" not in fl:
                        file = f
                        break
    return file


def semis_filename(options):
    file = None
    if options.mnum <= 4:
        for f in options.files:
            fl = f.lower()
            if all(k in fl for k in ("semi", "final", " " + str(options.mnum) + ".")):
                if "tiebreak" not in fl:
                    if options.replay:
                        if "replay" in fl:
                            file = f
                            break
                    else:
                        if "replay" not in fl:
                            file = f
                            break
    elif options.mnum <= 6:
        mnum = options.mnum - 4
        for f in options.files:
            fl = f.lower()
            if all(
                k in fl for k in ("semi", "tiebreak", "final", " " + str(mnum) + ".")
            ):
                if options.replay:
                    if "replay" in fl:
                        file = f
                        break
                else:
                    if "replay" not in fl:
                        file = f
                        break
    return file


def finals_filename(options):
    file = None
    if options.mnum <= 2:
        for f in options.files:
            fl = f.lower()
            if all(k in fl for k in ("final", " " + str(options.mnum) + ".")):
                if (
                    all(k not in fl for k in ("quarter", "semi"))
                    and "tiebreak" not in fl
                ):
                    if options.replay:
                        if "replay" in fl:
                            file = f
                            break
                    else:
                        if "replay" not in fl:
                            file = f
                            break
    elif options.mnum >= 3:
        for f in options.files:
            fl = f.lower()
            if "final" in fl and any(
                k in fl for k in ("tiebreak", " " + str(options.mnum) + ".")
            ):
                if all(k not in fl for k in ("quarter", "semi")):
                    if options.replay:
                        if "replay" in fl:
                            file = f
                            break
                    else:
                        if "replay" not in fl:
                            file = f
                            break
    return file


def playoffs_filename(options):
    """'Playoff 3.mp4' for playoff match 3 ('Playoff 10.mp4' is not match 1); 'replay' in the name marks a replay."""
    pattern = re.compile(rf"playoff\D{{0,3}}0*{options.mnum}(?!\d)")
    for f in options.files:
        fl = f.lower()
        if pattern.search(fl) and (("replay" in fl) == bool(options.replay)):
            return f
    return None


def ceremonies_filename(options):
    file = None
    if options.ceremonies is 1:
        for f in options.files:
            fl = f.lower()
            if all(k in fl for k in ("opening", "ceremon")):
                if any(k in fl for k in (options.day.lower(), f"day {options.eday}")):
                    file = f
                    break
    elif options.ceremonies is 2:
        for f in options.files:
            fl = f.lower()
            if all(k in fl for k in ("alliance", "selection")):
                file = f
                break
    elif options.ceremonies is 3:
        for f in options.files:
            fl = f.lower()
            if any(k in fl for k in ("closing", "award")) and "ceremon" in fl:
                if any(k in fl for k in (options.day.lower(), f"day {options.eday}")):
                    file = f
                    break
                elif options.eday == 0:
                    file = f
                    break
    elif options.ceremonies is 4:
        for f in options.files:
            fl = f.lower()
            if any(k in fl for k in ("highlight", "wrapup", "recap")):
                file = f
                break
    return file


def create_names(options):
    if options.ceremonies is 0:
        fname = {
            "qm": quals_filename,
            "qf": quarters_filename,
            "sf": semis_filename,
            "f1m": finals_filename,
            "po": playoffs_filename,
        }
        yt = {
            "qm": quals_yt_title,
            "qf": quarters_yt_title,
            "sf": semis_yt_title,
            "f1m": finals_yt_title,
            "po": playoffs_yt_title,
        }
        try:
            if options.newest:
                return yt[options.mtype](options)
            else:
                return fname[options.mtype](options), yt[options.mtype](options)
        except KeyError:
            print(options.mtype)
    else:
        return ceremonies_filename(options), ceremonies_yt_title(options)


"""Match Code Generators"""


def quals_match_code(mtype, mnum):
    match_code = str(mtype) + str(mnum)
    return match_code


def quarters_match_code(mtype, mnum):
    match_set = str(mnum % 4)
    match_set = "4" if match_set == "0" else match_set
    match_code = mtype + match_set
    if mnum <= 4:
        match_code += "m1"
    elif mnum <= 8:
        match_code += "m2"
    elif mnum <= 12:
        match_code += "m3"
    else:
        raise ValueError("Match Number can't be larger than 12")
    return match_code


def semis_match_code(mtype, mnum):
    match_set = str(mnum % 2)
    match_set = "2" if match_set == "0" else match_set
    match_code = mtype + match_set
    if mnum <= 2:
        match_code += "m1"
    elif mnum <= 4:
        match_code += "m2"
    elif mnum <= 6:
        match_code += "m3"
    else:
        raise ValueError("Match Number can't be larger than 6")
    return match_code


def finals_match_code(mtype, mnum):
    match_code = mtype + str(mnum)
    return match_code


def playoffs_match_code(mtype, mnum):
    """TBA keys for double-elimination playoffs: matches 1-13 are sf1m1..sf13m1, finals 14-16 are f1m1..f1m3."""
    if 1 <= mnum <= 13:
        return f"sf{mnum}m1"
    if 14 <= mnum <= 16:
        return f"f1m{mnum - 13}"
    raise ValueError("Playoff match number must be within 1 and 16")


def get_match_code(mtype, mnum, mcode):
    if any(k == mcode for k in ("", "0")):
        switcher = {
            "qm": quals_match_code,
            "qf": quarters_match_code,
            "sf": semis_match_code,
            "f1m": finals_match_code,
            "po": playoffs_match_code,
        }
        return switcher[mtype](mtype, mnum)
    print(f"Uploading as {mcode}")
    return mcode.lower()


"""Data Compliation and Adjustment Functions"""


def fetch_match(event_key, match_key):
    """Match data from TBA. Raises a readable error if TBA answers with anything that is not a match."""
    key = f"{event_key}_{match_key}"
    match_data = consts.tba.match(key)
    if match_data is None:
        raise ValueError(
            f"{event_key} {match_key} does not exist on TBA. Please use a match that exists"
        )
    if not isinstance(match_data, dict) or "alliances" not in match_data:
        raise ValueError(
            f"TBA did not return match data for {key}. TBA said: {match_data}"
        )
    return match_data


def get_match_results(event_key, match_key):
    match_data = fetch_match(event_key, match_key)
    blue_data, red_data = parse_data(match_data)
    while blue_data[0] == -1 or red_data[0] == -1:
        print("Waiting 1 minute for TBA to update scores")
        time.sleep(60)
        match_data = fetch_match(event_key, match_key)
        blue_data, red_data = parse_data(match_data)
    return blue_data, red_data


def parse_data(match_data):
    blue = match_data["alliances"]["blue"]["team_keys"]
    red = match_data["alliances"]["red"]["team_keys"]
    blue_data = [match_data["alliances"]["blue"]["score"]]
    red_data = [match_data["alliances"]["red"]["score"]]
    for team in blue:
        blue_data.append(team[3:])
    for team in red:
        red_data.append(team[3:])
    return blue_data, red_data


def tba_results(options):
    mcode = get_match_code(options.mtype, options.mnum, options.mcode)
    blue_data, red_data = get_match_results(options.ecode, mcode)
    return blue_data, red_data, mcode


TBA_ONLY_FIELDS = ("red1", "red2", "red3", "redscore", "blue1", "blue2", "blue3", "bluescore")
SOCIAL_FIELDS = ("twit", "fb")


def create_description(
    options, blueScore, blue1, blue2, blue3, redScore, red1, red2, red3
):
    """Fill in the description from the GUI's Video Description box.

    Without TBA match data (all values -1) lines that need match data ({red1}, {bluescore}, ...) are left out.
    A line whose only placeholders are empty social fields ({twit}, {fb}) is left out too."""
    no_tba = all(
        x == -1 for x in (red1, red2, red3, redScore, blue1, blue2, blue3, blueScore)
    )
    values = dict(
        ename=options.ename,
        team=options.prodteam,
        red1=red1,
        red2=red2,
        red3=red3,
        redscore=redScore,
        blue1=blue1,
        blue2=blue2,
        blue3=blue3,
        bluescore=blueScore,
        ecode=options.ecode,
        twit=options.twit,
        fb=options.fb,
        weblink=options.weblink,
    )
    kept = []
    for line in options.description.split("\n"):
        names = re.findall(r"\{(\w+)\}", line)
        if no_tba and any(n in TBA_ONLY_FIELDS for n in names):
            continue
        socials = [n for n in names if n in SOCIAL_FIELDS]
        if socials and all(not str(values[n]).strip() for n in socials):
            continue
        kept.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept))
    try:
        return text.format(**values)
    except (TypeError, KeyError, IndexError, ValueError) as e:
        print(f"Could not fill in the description ({type(e).__name__}: {e}); check the curly braces. Using it as written.")
        return options.description


def tiebreak_mnum(mnum, mtype):
    switcher = {
        "qm": mnum,
        "qf": mnum + 8,
        "sf": mnum + 4,
        "f1m": 3,
        "po": mnum,  # playoffs are numbered 1-16 with the tiebreaker as 16, so the checkbox changes nothing
    }
    return switcher[mtype]


"""Additional YouTube Functions"""


def update_thumbnail(video_id, thumbnail):
    # send the MIME type explicitly instead of letting it be guessed from the file name
    media = MediaFileUpload(thumbnail, mimetype="image/jpeg")
    consts.youtube.thumbnails().set(videoId=video_id, media_body=media).execute()
    print(f"Thumbnail added to video {video_id}")


def add_to_playlist(videoID, playlistID):
    if type(videoID) is list:  # Recursively add videos if videoID is list
        for vid in videoID:
            add_to_playlist(vid, playlistID)
    else:
        consts.youtube.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlistID,
                    "resourceId": {"kind": "youtube#video", "videoId": videoID},
                }
            },
        ).execute()
        print("Added to playlist")


def post_video(token, secret, match_video, event_key, loc="match_videos"):
    trusted_auth = {"X-TBA-Auth-Id": "", "X-TBA-Auth-Sig": ""}
    trusted_auth["X-TBA-Auth-Id"] = token
    request_path = f"/api/trusted/v1/event/{event_key}/{loc}/add"
    concat = secret + request_path + str(match_video)
    md5 = hashlib.md5(concat.encode("utf-8")).hexdigest()
    trusted_auth["X-TBA-Auth-Sig"] = str(md5)
    url_str = (
        f"https://www.thebluealliance.com/api/trusted/v1/event/{event_key}/{loc}/add"
    )
    if consts.DEBUG:
        url_str = f"http://localhost:8080/api/trusted/v1/event/{event_key}/{loc}/add"
    if trusted_auth["X-TBA-Auth-Id"] == "" or trusted_auth["X-TBA-Auth-Sig"] == "":
        print("TBA ID and/or TBA secret missing. Please set them in the UI")
        return
    r = s.post(url_str, data=match_video, headers=trusted_auth)
    while 405 == r.status_code:
        print("Failed to POST to TBA")
        print("Attempting to POST to TBA again")
        r = s.post(url_str, data=match_video, headers=trusted_auth)
    if r.status_code > 299:
        print(r.text)
    elif "Success" in r.text or r.status_code == 200:
        print("Successfully added to TBA")
    else:
        print(r.text)
        print("Something went wrong")


def upload_multiple_videos(options):
    for mnum in range(options.mnum, options.end + 1):
        options.mnum = mnum
        options.file, options.yttitle = create_names(options)
        try:
            print(pre_upload(options))
        except HttpError as e:
            print(f"An HTTP error {e.resp.status} occurred:\n{e.content}")


def init(options):
    """Run one upload job. Any error is reported and the job dropped, so the upload queue keeps working."""
    try:
        _init(options)
    except Exception as e:
        print(f"Upload failed: {type(e).__name__}: {e}")


def _init(options):
    """The program starts here, options is a Namespace() object"""
    options.day = dt.datetime.now().strftime("%A")  # weekday in english ex: "Monday"
    options.files = list(
        reversed(
            [
                f
                for f in os.listdir(options.where)
                if os.path.isfile(os.path.join(options.where, f))
                and not f.startswith(".")
                and f.lower().endswith(consts.rec_formats)
            ]
        )
    )
    try:
        options.tags = consts.DEFAULT_TAGS.format(
            options.ecode, game=consts.GAMES[options.ecode[:4]]
        )  # add the ecode and game to default tags
    except KeyError as e:
        options.tags = consts.DEFAULT_TAGS.format(
            options.ecode, game=""
        )  # new year so just use empty string for game
        print(
            "This must be a new year and frcuploader doesn't know the game name, please message Nikki or whoever runs this repo at that point"
        )
    # default category is science & technology
    options.category = 28
    options.title = (
        options.ename + f" - Qualification Match {options.mnum}"
    )  # default title
    if any(
        k == options.description
        for k in ("Add alternate description here.", "", consts.DEFAULT_DESCRIPTION)
    ):
        options.description = consts.DEFAULT_DESCRIPTION + consts.CREDITS
    else:
        options.description += consts.CREDITS

    # fix types except options.end
    options.ceremonies = int(options.ceremonies)
    options.mnum = int(options.mnum)
    options.eday = int(options.eday)

    # seperate case to push to TBA
    if options.ceremonies != 0:
        if options.tba:
            options.post = True
        else:
            options.post = False
        options.tba = False  # stupid hack to avoid grabbing match data
    if options.tiebreak:
        options.mnum = tiebreak_mnum(options.mnum, options.mtype)
    if options.newest:
        options.yttitle = create_names(options)
    else:
        options.file, options.yttitle = create_names(options)

    if options.file is not None:
        print(f"Found {options.file} to upload")
        if options.end > options.mnum:
            upload_multiple_videos(options)
        else:
            try:
                print(pre_upload(options))
            except HttpError as e:
                print(f"An HTTP error {e.resp.status} occurred:\n{e.content}")
    else:
        print("No file found")
        return


def pre_upload(options):
    mcode = None
    tags = None
    if not options.ceremonies:
        print(f"Initializing upload for {options.mtype} match {options.mnum}")
    else:
        print(f"Initializing upload for: {ceremonies_yt_title(options)}")
    print(f"YouTube title is {options.yttitle}")
    if len(options.yttitle) > 100:
        print(f"Title Length: {len(options.yttitle)} characters")
        return "Title cannot exceed 100 characters, please adjust your settings to reduce the title length"
    if options.tba:
        blue_data, red_data, mcode = tba_results(options)
        tags = options.tags.split(",")
        for team in blue_data[1:] + red_data[1:]:
            tags.append(f"frc{team}")
        tags.extend(options.ename.split(" "))
        tags.append("frc" + re.search("\D+", options.ecode).group())

        body = dict(
            snippet=dict(
                title=options.yttitle,
                description=create_description(options, *blue_data, *red_data),
                tags=tags,
                categoryId=options.category,
            ),
            status=dict(privacyStatus=options.privacy),
        )
    else:
        mcode = get_match_code(options.mtype, options.mnum, options.mcode)

        tags = options.tags.split(",")
        tags.append("frc" + re.search(r"\D+", options.ecode).group())

        body = dict(
            snippet=dict(
                title=options.yttitle,
                description=create_description(options, -1, -1, -1, -1, -1, -1, -1, -1),
                tags=tags,
                categoryId=options.category,
            ),
            status=dict(privacyStatus=options.privacy),
        )
    if options.newest:
        ret, options.vid = upload(consts.youtube, body, options.file)
    else:
        ret, options.vid = upload(
            consts.youtube, body, os.path.join(options.where, options.file)
        )
    return post_upload(options, mcode) if ret else "Failed to Upload\n"


IMAGE_EXTS = (".jpg", ".jpeg", ".png")


def move_companions(options, video_name):
    """Move the images that belong to a video along with it: "<video name> - <anything>.jpg",
    e.g. "Qualification 1 - Preview.jpg" and "Qualification 1 - Score.jpg" (but never "Qualification 10 - ...")."""
    prefix = os.path.splitext(video_name)[0].lower() + " - "
    for f in os.listdir(options.where):
        src = os.path.join(options.where, f)
        if f.lower().startswith(prefix) and f.lower().endswith(IMAGE_EXTS) and os.path.isfile(src):
            try:
                shutil.move(src, os.path.join(options.sendto, f))
                print(f"Moved {f}")
            except Exception as e:
                print(f"Could not move {f}: {e}")


def post_upload(options, mcode):
    try:
        thumb_path = os.path.join(options.where, "thumbnail.jpg")
        if os.path.isfile(thumb_path):
            update_thumbnail(options.vid, thumb_path)
        else:
            print("thumbnail.jpg does not exist")
    except HttpError as e:
        print(f"Thumbnail failed: HTTP {e.resp.status}: {e.content}")
    except Exception as e:
        print(f"Thumbnail failed: {e}")

    try:
        add_to_playlist(options.vid, options.pID)
    except Exception as e:
        print(e)
        print("Failed to post to playlist")

    if options.tba:
        request_body = json.dumps({mcode: options.vid})
        post_video(options.tbaID, options.tbaSecret, request_body, options.ecode)
    elif options.ceremonies and options.post:
        request_body = json.dumps([options.vid])
        post_video(
            options.tbaID, options.tbaSecret, request_body, options.ecode, "media"
        )

    if options.sendto:
        if options.newest:
            try:
                print("Moving file")
                shutil.move(
                    os.path.join(options.where, options.filebasename),
                    os.path.join(options.sendto, options.filebasename),
                )
                move_companions(options, options.filebasename)
            except Exception as e:
                print(f"Could not copy to {options.sendto}")
                print(e)
        else:
            try:
                print("Moving file")
                shutil.move(
                    os.path.join(options.where, options.file),
                    os.path.join(options.sendto, options.file),
                )
                move_companions(options, options.file)
            except Exception as e:
                print(f"Could not copy to {options.sendto}")
                print(e)
    return f"DONE UPLOADING {options.file}\n"
