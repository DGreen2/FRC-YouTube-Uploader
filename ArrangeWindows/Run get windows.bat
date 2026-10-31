@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%UserProfile%\Coding projects\FRC-YouTube-Uploader\ArrangeWindows\Get-WindowLayout.ps1"

echo.

set /p "answer=Do you want to edit the values in Place-Windows.ps1? (yes/y): "

if /i "%answer%"=="yes" goto edit
if /i "%answer%"=="y" goto edit
goto end

:edit
start "" "C:\Program Files\Notepad++\notepad++.exe" "%UserProfile%\Coding projects\FRC-YouTube-Uploader\ArrangeWindows\Place-Windows.ps1"
echo.
echo Notepad++ opened. Press any key here when you're done with the layout values...
pause >nul

:end
exit