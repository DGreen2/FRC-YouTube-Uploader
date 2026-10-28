@echo off
cd /d "%~dp0"
rem window: pick the FMS schedule CSV, the folder to save into, and the event name/date
rem (uses the uploader's Python environment one folder up)
start "" "..\.venv\Scripts\pythonw.exe" thumbnail_maker.py
