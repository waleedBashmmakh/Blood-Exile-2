@echo off
rem Starts the overlay from its source, without a console window. The package has a Start.cmd of its own.
python -c "import importlib.util as u, sys; sys.exit(not all(map(u.find_spec, ('PySide6', 'numpy', 'PIL', 'requests', 'winrt'))))" >nul 2>nul
if errorlevel 1 (
  echo.
  echo   This is the source code of Blood Exile 2. It needs Python and some libraries.
  echo.
  echo   To just use the app, download Blood-Exile-2.zip here instead:
  echo   https://github.com/waleedBashmmakh/Blood-Exile-2/releases/latest
  echo.
  pause
  exit /b 1
)
start "" /d "%~dp0" pythonw overlay.py
