@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%UserProfile%\Coding projects\FRC-YouTube-Uploader\ArrangeWindows\Get-WindowLayout.ps1" -All

echo.

set /p "answer=Do you want to edit the values in Place-Windows.ps1? (yes/y): "

if /i "%answer%"=="yes" goto edit
if /i "%answer%"=="y" goto edit
exit

:edit
start "" "C:\Program Files\Notepad++\notepad++.exe" "%UserProfile%\Coding projects\FRC-YouTube-Uploader\ArrangeWindows\Place-Windows.ps1"
pause