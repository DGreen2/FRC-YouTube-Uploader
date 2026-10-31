@echo off
cd /d "%~dp0"
set FRC_DASHBOARD_LAN=1
rem thumbnail watcher in its own window, then the uploader (SSL fix launcher) in this one
title FRC YouTubeUploader backend
rem hidden helper that puts the windows at the positions in ArrangeWindows\Place-Windows.ps1 as they appear (stops by itself)
start "" /b powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ArrangeWindows\Place-Windows.ps1
start "Thumbnail watcher" ".venv\Scripts\python.exe" -u thumbnail_watcher.py
".venv\Scripts\python.exe" -W ignore run_with_truststore.py
echo.
echo uploader stopped
pause