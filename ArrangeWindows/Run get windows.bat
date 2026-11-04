@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File Get-WindowLayout.ps1 -All

echo.

set /p "answer=Do you want to edit the values in Place-Windows.ps1? (yes/y): "

if /i "%answer%"=="yes" goto edit
if /i "%answer%"=="y" goto edit
exit

:edit
start "" "C:\Program Files\Notepad++\notepad++.exe" Place-Windows.ps1
pause