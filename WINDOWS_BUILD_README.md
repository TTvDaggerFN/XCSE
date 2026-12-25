# XCSE 24.0.1 — Windows EXE and Installer build guide

This guide builds the Windows application folder (`dist\XCSE\XCSE.exe`) and the Windows
installer (`Output\XCSE_v24.0.1_Setup.exe`) for **XCSE - Xbox Cloud Save Editor 24.0.1** by
**Dagger Development Team** (© 2026 Dagger Development Team).

## Requirements on the Windows build computer

- Windows 10 or Windows 11, 64-bit
- Python 3.10 or newer from <https://www.python.org/downloads/windows/> with **Tcl/Tk** and
  **pip** (both are in the default installer; enable "Add python.exe to PATH")
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) to compile the installer
- Internet access on the first build so pip can install PyInstaller (see `requirements-build.txt`)

The end user does **not** need Python. PyInstaller bundles the Python runtime, Tkinter and
all backend modules into `dist\XCSE`.

## Build the EXE and installer

1. Extract the release source ZIP to a normal writable folder (not inside `Program Files`).
2. Double-click `build_windows_installer.bat`, or run it from a command prompt.
3. The script:
   - checks Python 3.10+ and Tkinter;
   - installs `requirements-build.txt` (PyInstaller 6.x);
   - runs `py -m PyInstaller --noconfirm --clean XCSE.spec`;
   - checks that `dist\XCSE\XCSE.exe` exists;
   - finds `ISCC.exe` (PATH, `Program Files (x86)\Inno Setup 6`, `Program Files\Inno Setup 6`
     or `%LOCALAPPDATA%\Programs\Inno Setup 6`);
   - compiles `installer\XCSE.iss` and checks the output.
4. Outputs:
   - `dist\XCSE\XCSE.exe` — portable app. Keep the whole `dist\XCSE` folder together.
   - `Output\XCSE_v24.0.1_Setup.exe` — installer.
   - `Output\XCSE-Setup.exe` — identical copy of the same installer.

To build only the application folder, run `build_exe.bat`.

If Inno Setup 6 is not installed, `build_windows_installer.bat` still builds
`dist\XCSE\XCSE.exe`, explains that the installer was not compiled, and exits with code 2.
Install Inno Setup 6 and run it again.

## What the installer does

`installer\XCSE.iss` (Inno Setup 6) sets:

- Name `XCSE - Xbox Cloud Save Editor`, version `24.0.1`, publisher `Dagger Development Team`,
  copyright `© 2026 Dagger Development Team` (also in the setup file version resource
  `24.0.1.0`);
- install folder `{autopf}\XCSE`; x64 mode; minimum Windows 10; admin install;
- GPL-3.0 license page;
- Start menu group **XCSE** with the app, the user guide and an uninstall shortcut;
- optional **desktop shortcut** (unchecked by default in the setup task list);
- uninstaller with `XCSE.exe` as its display icon (also listed in Settings → Apps);
- files: everything in `dist\XCSE\*`, plus `README.md`, `CHANGELOG.md`, `TESTING_REPORT.md`
  and `LICENSE-GPL-3.0.txt` in `{app}\docs`;
- a "Launch XCSE" option at the end of setup.

User data is stored in `%LOCALAPPDATA%\XboxSaveEditor` and in the backup folder chosen by the
user; it is not removed by the uninstaller.

## What is in the build

- `run_xcse.py` — small launcher used as the PyInstaller entry script. It uses absolute
  imports only, because PyInstaller runs its entry script as a top-level module (a relative
  import there stops the app with "attempted relative import with no known parent package").
- `XCSE.spec` — one-folder windowed application named `XCSE`; hidden imports for every
  `xbox_save_editor.nms_cloud` module (`settlements`, `nmse`, `games`, `download`, `upload`,
  `uploads`, `storage`, `transport`, `errors`, `native_bridge`, `discovery`, `backup`,
  `workspaces`, `common`, `repair`); data files: PowerShell broker scripts, GPL license,
  `assets\xcse.ico`, `assets\xcse_logo.png`, `title_metadata.json` and template; icon
  `assets\xcse.ico`; version resource `version_info.txt`; UPX off.
- `version_info.txt` — Windows file properties: CompanyName `Dagger Development Team`,
  ProductName `XCSE - Xbox Cloud Save Editor`, FileVersion `24.0.1.0`, ProductVersion
  `24.0.1`, LegalCopyright `© 2026 Dagger Development Team`, OriginalFilename `XCSE.exe`.
- `assets\xcse.ico` — custom glitch emblem with 16, 32, 48, 64 and 256 px images
  (regenerate with `py tools\make_icon.py`).

## Check the build on Windows

1. Start `dist\XCSE\XCSE.exe` from a PC **without** Python installed (or from a folder where
   `py` is not on PATH). The window must open and show `XCSE - Xbox Cloud Save Editor 24.0.1`
   with the `VERSION 24.0.1` badge.
2. Open **ABOUT** and check version 24.0.1, publisher and copyright.
3. Right-click `XCSE.exe` → Properties → Details: check product name, file version
   `24.0.1.0`, copyright.
4. Run `Output\XCSE_v24.0.1_Setup.exe`; install with the default options; check the Start
   menu entries, the optional desktop shortcut, the uninstaller, and that the app starts from
   the Start menu.
5. Run `py -m unittest discover -s tests -t . -v` (the GUI smoke tests run when Tkinter and a
   display exist).

## Current release limitation

The source snapshot for 24.0.1 was prepared and tested on Linux. **`XCSE.exe` and
`XCSE_v24.0.1_Setup.exe` were not compiled there** (PyInstaller cannot cross-compile for
Windows, and Inno Setup needs Windows). The files above are the complete build inputs; run
this guide on Windows to produce the binaries. See `TESTING_REPORT.md`.

## Notes and limits

- Cloud download and upload are experimental. The Xbox app and a signed-in Xbox account are
  still needed on the user's PC; the installer does not add Xbox credentials or services.
- NMSE is not bundled. Users install NMSE separately (AGPL-3.0).
- Test with a disposable save or a test account. Keep independent backups.

---

XCSE - Xbox Cloud Save Editor · Version 24.0.1 · © 2026 Dagger Development Team
