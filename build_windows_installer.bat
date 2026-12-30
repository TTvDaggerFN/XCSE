@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   XCSE - Xbox Cloud Save Editor 24.0.6
echo   Windows EXE and Installer Builder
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
echo Building XCSE 24.0.6 application...
py -m PyInstaller --noconfirm --clean XCSE.spec
if errorlevel 1 goto :err
if not exist "dist\XCSE\XCSE.exe" (
  echo ERROR: dist\XCSE\XCSE.exe was not produced.
  goto :err
)

echo.
echo Checking for Inno Setup 6 compiler...
set "ISCC="
where ISCC.exe >nul 2>nul && set "ISCC=ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo.
  echo EXE BUILD COMPLETE: dist\XCSE\XCSE.exe
  echo Installer was NOT compiled because Inno Setup 6 was not found.
  echo Install Inno Setup 6 from https://jrsoftware.org/isinfo.php
  echo Then run this file again to create Output\XCSE_v24.0.6_Setup.exe.
  pause
  exit /b 2
)

echo.
echo Creating XCSE 24.0.6 Setup installer...
"%ISCC%" installer\XCSE.iss
if errorlevel 1 goto :err
if not exist "Output\XCSE_v24.0.6_Setup.exe" (
  echo ERROR: Output\XCSE_v24.0.6_Setup.exe was not produced.
  goto :err
)

rem Keep the shorter name from the release notes as an identical copy.
copy /y "Output\XCSE_v24.0.6_Setup.exe" "Output\XCSE-Setup.exe" >nul
if errorlevel 1 goto :err

echo.
echo BUILD COMPLETE:
echo Application: dist\XCSE\XCSE.exe
echo Installer:   Output\XCSE_v24.0.6_Setup.exe
echo              Output\XCSE-Setup.exe  (same file)
pause
exit /b 0

:err
echo.
echo BUILD FAILED. Read the error above.
pause
exit /b 1
