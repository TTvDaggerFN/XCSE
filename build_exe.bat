@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   XCSE - Xbox Cloud Save Editor 24.0.1
echo   Portable EXE builder (PyInstaller)
echo ==========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python 3.10+ is required to build XCSE.
  echo Install Python from https://www.python.org/downloads/windows/
  echo During setup, enable "Add python.exe to PATH".
  pause
  exit /b 1
)

py -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo ERROR: Install Python 3.10 or newer.
  pause
  exit /b 1
)

py -c "import tkinter" >nul 2>nul
if errorlevel 1 (
  echo ERROR: Tkinter is missing. Reinstall Python with the "tcl/tk and IDLE" option.
  pause
  exit /b 1
)

echo Installing build requirement...
py -m pip install --upgrade -r requirements-build.txt
if errorlevel 1 goto :err

echo.
echo Building XCSE application...
py -m PyInstaller --noconfirm --clean XCSE.spec
if errorlevel 1 goto :err

if not exist "dist\XCSE\XCSE.exe" (
  echo ERROR: dist\XCSE\XCSE.exe was not produced.
  goto :err
)

echo.
echo BUILD COMPLETE: dist\XCSE\XCSE.exe
echo Keep the whole dist\XCSE folder together when you copy the app.
echo To create the installer, run build_windows_installer.bat.
pause
exit /b 0

:err
echo.
echo BUILD FAILED. Read the error above.
pause
exit /b 1
