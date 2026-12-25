# XCSE 24.0.1 — Testing Report

**Product:** XCSE - Xbox Cloud Save Editor 24.0.1  
**Publisher:** Dagger Development Team · **Copyright:** © 2026 Dagger Development Team  
**Report date:** 2026-12-25  
**Test environment:** Linux container (Ubuntu 24.04), Python 3.12.3, no Tkinter, no display
server, no Windows, no Wine, no Inno Setup, no Xbox account, no NMSE executable, no real
decoded No Man's Sky save, and no Python shared library (`libpython3.12.so.1.0`) for
PyInstaller.

## 1. Summary of results

| Check | Result |
| --- | --- |
| Bytecode compilation: `python3 -m compileall -q xbox_save_editor tools tests` | **Passed** (all files compiled) |
| Unit and integration tests: `python3 -m unittest discover -s tests -t . -v` | **86 tests run: 84 passed, 0 failed, 2 skipped** |
| Skipped tests | 2 GUI smoke tests in `tests/test_ui_smoke.py` — skipped because Tkinter is not installed in this environment |
| Windows executable (`dist\XCSE\XCSE.exe`) | **Not built** — no Windows toolchain on this VM (PyInstaller cannot cross-compile for Windows) |
| Windows installer (`Output\XCSE_v24.0.1_Setup.exe`) | **Not compiled** — needs Windows and Inno Setup 6 |
| Linux-only PyInstaller spec check | **Not completed** — PyInstaller 6.22.3 stopped at pre-analysis: the VM Python has no shared library (`libpython3.12.so.1.0`). This is an environment limit, not a spec error. The spec, icon, version resource and hidden imports were checked statically by tests. |
| Visual check of the GUI | **Not done** — Tkinter and a display are unavailable here |

All tests used disposable temporary folders and an in-memory fake Xbox storage. No real save,
real Xbox account or real cloud data was touched.

## 2. Test files and coverage

| Test file | Tests | Coverage |
| --- | --- | --- |
| `tests/test_core_saves.py` | 13 | Save discovery with a temporary package tree, search filter, timestamped backups, manifest contents, backup never overwritten, destination guard, verification (valid, missing, tampered, incomplete manifest, unsafe path), status listing, restore with safety backup, restore into a WGS folder, rollback on failure, interrupted-restore recovery, export ZIP. |
| `tests/test_json_editor.py` | 10 | Strict JSON validation (duplicate keys, `NaN`, malformed text, line/column), compact/pretty formatting, atomic save with `.bak` backup and read-back, backup never overwritten, find/replace (case, regex), changed-line detection, unified diff, file comparison, tree rows, path-safe saving. |
| `tests/test_settlements.py` | 20 | Player identity discovery from `UsedDiscoveryOwnersV2`; owner status evaluation; scan report and diagnostics (unmatched owner, mixed identifiers, blank owner, missing owner, duplicate settlement `UniqueId`, repeated seed, conflicting ownership, ring-buffer index, orphan history/local data, duplicate IDs across files, invalid JSON); before/after preview; refuses invented fields or missing `Owner`; refuses file changed since inspection; confirmation and overwrite consent required; apply creates verified `SettlementStatesV2` backup, atomic write, whole-document validation, never overwrites an earlier backup; second apply is a no-op; `TS` only changed when requested; rollback when post-validation fails; compare backup/current; restore from backup; invalid identities refused; compact style preserved. |
| `tests/test_nmse.py` | 11 | NMSE executable validation and detection helpers, layout, export (staged files, refuses overwrite, refuses non-No Man's Sky target, requires `data`), JSON validation, compare original vs modified (changed, missing, extra, invalid JSON), import refuses missing/invalid/duplicate-key files before any write, import makes a timestamped backup with manifest and preserves unmodified files and unknown fields, no-op import, rollback on write failure. |
| `tests/test_cloud_sync.py` | 14 | Backend status reports experimental download/upload with conflict protection; title metadata and target validation; clear error messages (conflict, lock, Windows-only); log redaction of Bearer/Authorization/signature/token/JWT/XUID; game store validation and persistence; upload workflow with fake storage: plan and preview, tamper refusal, successful upload with lock, independent before-upload backup, read-back verification, after-upload backup, journal and lock release; conflict detected before any write (no upload, lock released, outcome `not-written`); cloud lock conflict reported; lock-release failure journaled; restore-originals mode; "no changes" refusal; tampered plan refused. |
| `tests/test_release_metadata.py` | 11 | Version 24.0.1, product name, publisher and copyright across `__init__.py`, `pyproject.toml`, `version_info.txt`, `installer/XCSE.iss` (including UTF-8 BOM and required files), `XCSE.spec`, `build_exe.bat`, `build_windows_installer.bat`, `run_windows.bat`, `requirements-build.txt`, README, changelog, Windows build guide and this report; GUI version branding strings; icon structure (16/32/48/64/256 PNG images inside ICO) and 256 px logo. |
| `tests/test_ui_smoke.py` | 2 (skipped) | Window construction, page set, version title, editor load and validation label. Runs only when Tkinter and a display exist. |
| `tests/test_ui_static.py` | 5 | Static Tk checks without a display: `pack`/`grid`/`place` keyword options, reviewed option list for every `tk`/`ttk` class used (rejects Tk-only options on ttk widgets), frozen launcher uses absolute imports and is the spec entry script, launcher imports the package `run` function, `__main__.py` supports a direct script run. |

## 3. Defects found and fixed while testing

- **First Windows run (reported with screen photos after the first source package):**
  - `ImportError: attempted relative import with no known parent package` in the built EXE.
    Cause: `XCSE.spec` used `xbox_save_editor\__main__.py` as the PyInstaller entry script,
    and PyInstaller runs that script as a top-level module, where `from . import ...` fails.
    Fix: new root launcher `run_xcse.py` with absolute imports only; the spec now uses it;
    `__main__.py` also handles a direct script run (`python xbox_save_editor\__main__.py`).
    The rebuilt EXE was **not** run here (no Windows).
  - `TclError: bad option "-relwidth"` when the window was built from source. Cause: the
    header accent bar called `pack(..., relwidth=...)`; `relwidth` is a `place` option.
    Fix: the four colour slices now use `place(relx=..., relwidth=..., relheight=1.0)`.
    The fixed window was **not** viewed here (no Tkinter, no display); the static option
    test in `tests/test_ui_static.py` now rejects this class of error.
- `core.restore_backup` crashed with `NameError` on the post-restore verification helper
  (`verify_tree_against_manifest` instead of `_verify_tree_against_manifest`). Fixed; restore
  tests pass.
- Log redaction did not remove bare `token=...` / `key=...` pairs (only query-string forms).
  A rule for `key=value` secret pairs was added; the redaction test passes.
- `__main__.py` now uses `APP_NAME` in its fatal-startup message box.
- `XCSE.spec` lists both PowerShell broker scripts explicitly instead of a wildcard.
- Test fixture corrections: a malformed SCID in test data was replaced with a valid UUID;
  the tamper test now keeps the file length so it exercises the SHA-256 mismatch message.
- Earlier code fixes verified by these tests: `download.local_pfn` now derives
  `Name_PublisherId` from installed package folders; old build scripts produced
  `XboxSaveEditor.exe` while the installer expected `XCSE.exe` (both now target `XCSE`).

## 4. What was verified about No Man's Sky settlement data

No real decoded save was available, so the settlement rules were checked against source code
of the tools that read and write these saves, and tests use synthetic JSON that follows that
structure:

- **NMSE** (<https://github.com/vectorcmdr/NMSE>), `SettlementLogic.FilterSettlements`,
  `SaveSlotManager.RewriteOwnership`, `MainStatsPanel`:
  - `PlayerStateData.SettlementStatesV2` is an array of 100 `GcSettlementState` records;
    related fields are `SettlementStateRingBufferIndexV2`, `SettlementHistory` and
    `SettlementLocalSaveData`.
  - `Owner` is a `GcDiscoveryOwner` with `LID`, `UID`, `USN`, `PTK`, `TS`.
  - `CommonStateData.UsedDiscoveryOwnersV2` holds the save owner's own identities.
  - A settlement counts as the player's when a non-empty `Owner.LID`, `UID` or `USN` matches
    an identity from `UsedDiscoveryOwnersV2` (case-sensitive).
  - NMSE's ownership rewrite changes only fields that already exist: `UID` and `PTK` when
    given, `LID` only when the original `LID` is non-empty, `USN` only when the original
    `USN` is non-empty; `TS` is left alone; missing keys are never added.
- **MBINCompiler** (<https://github.com/monkeyman192/MBINCompiler>, `development` branch):
  type definitions for `GcSettlementState` and `GcDiscoveryOwner` confirm the field names
  above.

XCSE follows the same conservative rules. The exact game-internal cause of
"Settlement Control Unavailable / Management Position Not Vacant" is **not documented by the
game**, so the tool repairs only a verifiable stale, blank, mixed or conflicting `Owner` and
never claims to fix other causes. Settlement repairs were not tested in the game.

## 5. Not tested — limitations you must know

1. **Windows executable and installer were not built here.** PyInstaller cannot cross-compile
   from Linux to Windows, and Inno Setup 6 requires Windows. The release therefore contains
   complete, test-checked build inputs (`XCSE.spec`, `version_info.txt`, `assets\xcse.ico`,
   `installer\XCSE.iss`, `build_exe.bat`, `build_windows_installer.bat`), not compiled
   binaries. Build on Windows 10/11 with `build_windows_installer.bat`; see
   `WINDOWS_BUILD_README.md`. Do not treat this source snapshot as having a compiled
   `XCSE.exe` or `XCSE_v24.0.1_Setup.exe`.
2. **The Tkinter GUI was not launched or viewed here.** Tkinter and a display are absent in this
   environment; the GUI was checked by compilation, import of non-GUI modules, static
   options and static strings. The first real Windows run reported two startup errors
   (relative-import entry in the EXE, invalid `pack` option in the window); both are fixed
   and covered by `tests/test_ui_static.py`, but the fixed window has still not been seen
   running. The two GUI smoke tests exist and run automatically on a machine with Tkinter
   and a display. Open the app on Windows to check layout, fonts, hover effects and the
   animated logo.
3. **No live Xbox service test.** Sign-in through the Xbox app, real download, real upload,
   real cloud lock contention and real title-history lookup were not exercised. Download and
   upload are marked **experimental** in the app. Upload was tested only against a simulated
   server; the earlier project reported that a real-account download worked, but that was not
   re-verified here. A real-account upload is unconfirmed.
4. **No real NMSE executable.** Detection, executable selection and launch were not run
   against the real NMSE program (not installed, and this VM is not Windows). Export,
   compare, validate and import were tested with synthetic files only.
5. **No real decoded No Man's Sky save.** Local Xbox package discovery (`%LOCALAPPDATA%\
   Packages\...\SystemAppData\wgs`) was tested against a temporary folder structure, not a
   real Windows installation. Settlement repair and NMSE import were not validated by loading
   a save in the game.
6. **PyInstaller build not exercised here.** The Linux PyInstaller attempt stopped because
   this VM's Python has no `libpython3.12.so.1.0`, so even the collection step could not run.
   Hidden imports and data files were verified by reading the spec and by existence tests.

## 6. How to reproduce and finish verification on Windows

```bat
:: from the extracted source folder, Windows 10/11 x64 with Python 3.10+ (Tkinter) and Inno Setup 6
py -m unittest discover -s tests -t . -v
run_windows.bat              :: runs the app from source (py -m xbox_save_editor)
build_windows_installer.bat  :: rebuilds the EXE and installer with the fixed entry point
```

Then check:

0. `run_windows.bat` opens the main window (header, accent bar, all six pages) without errors.

1. `dist\XCSE\XCSE.exe` starts on a PC without Python and shows `XCSE - Xbox Cloud Save Editor 24.0.1`
   with the `VERSION 24.0.1` badge.
2. File properties of `XCSE.exe`: ProductName `XCSE - Xbox Cloud Save Editor`, FileVersion
   `24.0.1.0`, CompanyName `Dagger Development Team`, LegalCopyright `© 2026 Dagger Development Team`.
3. `Output\XCSE_v24.0.1_Setup.exe` installs, creates the Start menu entries and optional
   desktop shortcut, launches the app, and uninstalls cleanly.
4. `tests/test_ui_smoke.py` runs (not skipped) when Tkinter and a display exist.
5. With a **disposable save or test account**: Save Library backup/verify/restore, cloud
   download, NMSE export/import, settlement preview and repair, then load the save in game
   before any upload.

---

© 2026 Dagger Development Team · XCSE - Xbox Cloud Save Editor · Version 24.0.1
