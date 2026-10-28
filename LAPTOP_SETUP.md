# Setting up the uploader on another PC (e.g. the event laptop)

Do this at home on good internet, **before** the event. Allow about 20 minutes.

## 1. Copy the folder
- Copy the whole `FRC-YouTube-Uploader` folder to the laptop (e.g. into `Documents`).
- **Leave out the `.venv` folder** (it only works on the PC it was made on). The setup script rebuilds it.
- Make sure these files came across: `client_secrets.json`, `setup_uploader.bat`, `requirements_laptop.txt`,
  `make_ca_bundle.py`, `sign_in.py`, `run_with_truststore.py`, `uploader_dashboard.py`, `thumbnail_watcher.py`, `Start Uploader.bat`, and for the thumbnail maker
  the whole `ThumbnailMaker` folder (`thumbnail_maker.py`, `Make Thumbnails.bat`, and its `images` folder with the FIRST logo).
- `client_secrets.json` identifies your Google app. Treat it as private (don't email or post it).

## 1b. Getting the Google client file (`client_secrets.json`) when cloning from GitHub
It's deliberately **not** in the repo (it's git-ignored; `client_secrets.example.json`, next to it in the main folder, shows its shape).
Keep your real copy in the main folder as `client_secrets.json`: `setup_uploader.bat` copies it to
`%USERPROFILE%\.frcuploader\client_secrets.json`, which is the copy the uploader actually reads.
- Easiest: copy your real `client_secrets.json` into the cloned folder from another of your PCs (USB / password manager).
- Or download it again: https://console.cloud.google.com -> your project -> APIs & Services -> Credentials ->
  your **Desktop app** OAuth client -> download JSON, and save it as `client_secrets.json` here.
- Sign-in tokens (`%USERPROFILE%\.frcuploader\`) are also never in the repo; run `sign_in.py` on each PC.
- Never commit `client_secrets.json`, anything with `oauth2` in its name, or the `.frcuploader` folder.

## 2. Install Python 3.12
- https://www.python.org/downloads/ (tick "Add python.exe to PATH" if offered). Check: `py -3.12 --version`.

## 2b. Install ffmpeg (for the dashboard's clip length and sound check)
- `winget install Gyan.FFmpeg`, then open a new terminal and check `ffmpeg -version`. Without it the uploader
  still works; the dashboard just can't show length/sound and says so.

## 3. Run the setup script
- Double-click `setup_uploader.bat`. It creates `.venv`, installs the packages and puts the Google client file in
  `%USERPROFILE%\.frcuploader\`.
- If it says the package install failed: try another network (a phone hotspot works) and run it again.

## 4. Sign in to Google (once per PC)
- Open a terminal in the folder and run:
  `.venv\Scripts\python.exe sign_in.py`
- Close any old Google sign-in tabs first. Pick the YouTube channel's account.
  "Google hasn't verified this app" -> Advanced -> continue. Your Google account must be listed under
  Test users (Google Cloud Console -> OAuth consent screen / Audience).
- The sign-in expires after about 7 days while the app is in "Testing", so **redo this step the day before the event**.

## 5. Start it and set the folders
- Double-click `Start Uploader.bat` (opens the uploader plus the thumbnail watcher window).
- In the uploader, set the folders for this PC:
  - Folder with videos: `%USERPROFILE%\Documents\OBS\Recordings` (type the real path, the GUI may not expand it)
  - Move Files To: `...\OBS\Recordings\uploaded`
  - Untick "Use TBA" if the event isn't on The Blue Alliance.
  - Privacy: unlisted for the first test.
- The thumbnail watcher defaults to `%USERPROFILE%\Documents\OBS\Recordings`. If OBS records elsewhere, edit the
  `start "Thumbnail watcher"` line in `Start Uploader.bat` and add the folder path after `thumbnail_watcher.py`.

## 6. Test before the event
- [ ] Put a short test clip in the recordings folder, e.g. `Practice 1.mp4`, plus `Practice 1 - Preview.jpg`. The preview must be a real JPEG, not a renamed PNG.
- [ ] The watcher window prints `thumbnail.jpg <- Practice 1 - Preview.jpg`.
- [ ] Upload it as unlisted. Check title, thumbnail and privacy in YouTube Studio, and that the video and its `Practice 1 - ...` images moved to `uploaded`.
- [ ] Delete the test video in YouTube Studio.
- [ ] Check YouTube API quota / audit status (see the quota notes: default ~10,000 units/day is only ~5 uploads;
      API-uploaded videos may be forced to private until Google approves the API audit/quota request).

## 7. Start the event with a clean dashboard (after your last test)
The dashboard's "Uploaded this event" table and the uploaded/failed counters are not tied to an event. They come from a
plain file, `%USERPROFILE%\.frcuploader\dashboard_history.json`, that keeps the last 200 uploads (successes and failures)
and is never cleared automatically, so your test uploads stay in it until you delete it.

To start clean:
1. Close the uploader and watcher windows first. If the file is deleted while the uploader is running, the table does not
   clear (the list is held in memory and the file is rewritten after the next upload).
2. Delete the history file. In Command Prompt:
   `del "%USERPROFILE%\.frcuploader\dashboard_history.json"`
3. Move or delete the test clips in the recordings folder and in the `uploaded` folder, and delete `thumbnail.jpg` if it
   is left over. The "Waiting" count and the Health card's "moved to uploaded folder" count are live counts of the video
   files in those folders, so leftover test clips would be counted.
4. Delete the test videos in YouTube Studio, then start again with `Start Uploader.bat`.

Things this does not touch (leave them alone):
- The estimated API quota on the dashboard lives in a separate file (`dashboard_quota.json`). It estimates today's usage
  from today's uploads and starts fresh on a new day. Testing really did use quota, so don't reset it by hand.
- The uploader's saved settings (event name, folders, description) are in `frc_form_values.json`.
- The "Uploader output" box on the dashboard starts empty on every restart.

## Event-day notes
- Uploads need internet. If the venue has none, leave clips in the folder and upload later.
- Name files exactly like `Qualification 12.mp4` and `Qualification 12 - Preview.jpg` (plus, optionally, `Qualification 12 - Score.jpg`) (the watcher matches the
  names; typos mean no thumbnail).
- Use the same Windows user on the same PC for sign-in and uploading (the token lives in
  `%USERPROFILE%\.frcuploader`).
- If uploads fail with SSL errors, always start via `Start Uploader.bat` (not the plain `frcuploader` command).

## Window layout (ArrangeWindows folder: Place-Windows.ps1 / Get-WindowLayout.ps1)
`Start Uploader.bat` starts a hidden helper, `ArrangeWindows\Place-Windows.ps1`, that puts the backend console, thumbnail watcher,
uploader window and dashboard at fixed pixel positions (each once, as it appears, so you can still move them afterwards;
it stops by itself after 10 minutes). The numbers are for one screen, so on a different PC or monitor:
1. Start `Start Uploader.bat` and drag the windows where you want them.
2. Run `powershell -ExecutionPolicy Bypass -File ArrangeWindows\Get-WindowLayout.ps1` (add `-All` if a window isn't listed).
3. Copy the X / Y / width / height values into the `$layout` list at the top of `ArrangeWindows\Place-Windows.ps1`.
Screen size and Windows display scaling change the result, so redo this on each PC. If windows land off-screen, delete the
`start "" /b powershell ... ArrangeWindows\Place-Windows.ps1` line from `Start Uploader.bat`.

## Viewing the dashboard from another computer (optional)
- By default the dashboard only opens on the stream laptop (`http://localhost:8765`). To open it from another
  computer on the same network, add this line to `Start Uploader.bat`, above the line that runs
  `run_with_truststore.py`: `set FRC_DASHBOARD_LAN=1`. The uploader window then prints the address to use,
  e.g. `http://192.168.8.2:8765`.
- The first time, Windows Firewall may ask whether to let Python on the network: allow it for private networks.
  If the network is marked "Public" Windows blocks it silently; in an admin terminal run:
  `netsh advfirewall firewall add rule name="FRC uploader dashboard" dir=in action=allow protocol=TCP localport=8765-8784 remoteip=localsubnet`
- The dashboard is read-only but has no password: anyone on that network can see it. Only turn this on at a
  network you trust (your own router, not the venue's shared Wi-Fi). Some Wi-Fi networks block devices from
  talking to each other ("client isolation"); a wired connection to your own router avoids that.

## Making the thumbnails from the FMS schedule (thumbnail maker)
1. Export the schedule from FMS as CSV (the qualification export, and later the playoff export).
2. Double-click `ThumbnailMaker\Make Thumbnails.bat`. Choose the CSV, the recordings folder (where the videos are saved) and type the event
   name / date (it is remembered for next time). Click "Make thumbnails".
3. It writes `Qualification 12 - Preview.jpg` / `Playoff 7 - Preview.jpg` etc. for each match; qualification vs playoff
   is detected from the file. Playoff matches whose teams aren't set yet are skipped: export the playoff schedule again
   as the bracket fills in and run it again.
4. A match is skipped if its thumbnail is already in the recordings folder (not yet uploaded) or the match is in the
   `Uploaded` folder, so re-running never rewrites existing files. Tick "Re-make thumbnails that already exist" only to
   replace them (e.g. after a schedule correction). Make Bitfocus/OBS save its screenshots under a
   different name so they don't collide.
5. **Custom thumbnail...** makes a ceremony-style image (opening ceremonies, alliance selection, awards, practice...): type the
   text for the left side (one line per row) and click Create. It is saved as `Thumbnail - <your text>.jpg` in the same
   folder, with the event lines on top and the FIRST logo centered on the right. Note the uploader/watcher only picks up
   `<video name> - Preview.jpg`, so rename it (or name the video to match) when you want it used for a specific video.
   **Clear console** empties the message box.
6. The event lines at the top are event name, location, date (one per row).
   **Matches already moved to the `Uploaded` folder (inside the recordings folder) are skipped automatically**, whether the
   video or its images were moved, so re-exporting the playoff schedule only makes thumbnails for matches not uploaded yet.
   The optional "Only make matches from number" box skips earlier matches too (blank = all).
7. From a terminal instead of the window: `.venv\Scripts\python.exe ThumbnailMaker\thumbnail_maker.py schedule.csv --out "<folder>" --event "Name" --event "Date"`.
