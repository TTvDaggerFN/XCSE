@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is required to run XCSE from source.
  echo To use the standalone app, build it with build_exe.bat on Windows.
  pause
  exit /b 1
)
py -m xbox_save_editor
if errorlevel 1 pause
