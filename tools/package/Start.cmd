@echo off
rem Starts the overlay. The first time it shows a window; after that its icon sits by the clock.
if exist "%~dp0runtime\pythonw.exe" if exist "%~dp0start.py" goto start
echo.
echo   Please unpack the whole zip first: right-click it, choose "Extract All",
echo   then open the new folder and start Start.cmd there.
echo.
pause
exit /b 1
:start
start "" /d "%~dp0" "%~dp0runtime\pythonw.exe" start.py
