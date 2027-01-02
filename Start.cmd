@echo off
rem Starts the overlay from a copy of its source, without a console window. build.cmd makes the program; the package has it already.
set "program=%LOCALAPPDATA%\poe2-overlay-blood\program\Blood Exile 2.exe"
if exist "%program%" goto start
echo.
echo   This is the source code of Blood Exile 2. The program has to be built from it first: build.cmd
echo.
echo   To just use it, download Blood-Exile-2.zip here instead:
echo   https://github.com/waleedBashmmakh/Blood-Exile-2/releases/latest
echo.
pause
exit /b 1
:start
start "" /d "%~dp0" "%program%" "%~dp0data"
