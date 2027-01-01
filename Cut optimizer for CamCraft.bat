@echo off
rem Opens the cut optimizer's panel for a CamCraft job. Double-click it, or drop a .cc job on it.
where pythonw >nul 2>nul
if errorlevel 1 (
  echo The panel needs Python. Install it from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
where node >nul 2>nul
if errorlevel 1 (
  echo The panel needs Node.js. Install it from nodejs.org.
  pause
  exit /b 1
)
if "%~1"=="" (
  start "" pythonw "%~dp0camcraft\camcraft_panel.py"
) else (
  start "" pythonw "%~dp0camcraft\camcraft_panel.py" "%~1"
)
