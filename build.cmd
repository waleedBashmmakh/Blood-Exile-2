@echo off
rem Builds the overlay from this copy of its source, for Start.cmd. It goes to %LOCALAPPDATA%\poe2-overlay-blood\program.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\build.ps1" -Here
if errorlevel 1 echo It was not built; the reason stands above.
pause
