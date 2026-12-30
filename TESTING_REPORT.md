# XCSE 24.0.6 — Testing Report

**Product:** XCSE - Xbox Cloud Save Editor 24.0.6  
**Publisher:** Dagger Development Team · **Copyright:** © 2026 Dagger Development Team  
**Report date:** 2026-12-30  
**Test environment:** Linux container (Ubuntu 24.04), Python 3.12.3, no Tkinter, no display
server, no Windows, no Wine, no Inno Setup, no Xbox account, no real decoded No Man's Sky
save, no real Schedule I save loaded in game, and no Python shared library
(`libpython3.12.so.1.0`) for PyInstaller. Schedule I forms were checked against public
Schedule I save files and synthetic fixtures only.

## 1. Summary of results

| Check | Result |
| --- | --- |
| Bytecode compilation: `python3 -m compileall -q xbox_save_editor tools tests run_xcse.py` | **Passed** (all files compiled) |
| Unit and integration tests: `python3 -m unittest discover -s tests -t . -v` | **155 tests run: 153 passed, 0 failed, 2 skipped** |
| Skipped tests | 2 GUI smoke tests in `tests/test_ui_smoke.py` — skipped because Tkinter is not installed in this environment |
| Windows executable (`dist\XCSE\XCSE.exe`) | **Not built** — no Windows toolchain on this VM (PyInstaller cannot cross-compile for Windows) |
| Windows installer (`Output\XCSE_v24.0.6_Setup.exe`) | **Not compiled** — needs Windows and Inno Setup 6 |
| Linux-only PyInstaller spec check | **Not completed** — PyInstaller 6.22.3 stopped at pre-analysis: the VM Python has no shared library (`libpython3.12.so.1.0`). This is an environment limit, not a spec error. The spec, icon, version resource, hidden imports and mapping data were checked statically by tests. |
| Visual check of the GUI (including the graphical Save Editor and NMSE editor view) | **Not done** — Tkinter and a display are unavailable here |
| Built-in save codec on a real No Man's Sky save | **Not done** — no real save was available; tested with synthetic saves and round-trips for every supported format |

All tests used disposable temporary folders and an in-memory fake Xbox storage. No real save,
real Xbox account or real cloud data was touched.

## 2. Test files and coverage

| Test file | Tests | Coverage |
| --- | --- | --- |
| `tests/test_core_saves.py` | 13 | Save discovery with a temporary package tree, search filter, timestamped backups, manifest contents, backup never overwritten, destination guard, verification (valid, missing, tampered, incomplete manifest, unsafe path), status listing, restore with safety backup, restore into a WGS folder, rollback on failure, interrupted-restore recovery, export ZIP; manifest version `24.0.6`. |
| `tests/test_json_editor.py` | 10 | Strict JSON validation (duplicate keys, `NaN`, malformed text, line/column), compact/pretty formatting, atomic save with `.bak` backup and read-back, backup never overwritten, find/replace (case, regex), changed-line detection, unified diff, file comparison, tree rows, path-safe saving. |
| `tests/test_save_codec.py` | 11 | Pure-Python LZ4 literal block and round-trips (empty, small, repetitive, binary data), malformed block rejection; container round-trips for `hgsv2`, `nms_lz4`, `raw_lz4`, Latin-1/UTF-8 `plain` and `json`; HGSAVEV2 header and one-byte trailing NUL frame; NMS LZ4 headers and a 600 KB two-chunk payload; Latin-1 high bytes and NUL; unencodable Unicode rejection; bad input rejection; `.json` detection; `guess_meta` for `data`, `.hg`, `.json`. |
| `tests/test_save_editor.py` | 23 | Exact float text (`RawFloat`) and key order; strict JSON duplicate-key/constant/trailing-data rejection; JSON Pointer escaping and edits; bundled mapping data (> 1000 keys, notices present); active Base/Expedition context; event sections; overview fields; player fields and currency labels; unsigned currency conversion and bounds (4,000,000,000 stored as `-294967296`); all-or-nothing form validation; JSON-safe float editing; record lists, inventories, slot labels and slot fields; summary text; All values tree rows with readable labels; node type-preserving edit; rename/add/delete and refusals; save/read-back round-trips for `hgsv2`, `nms_lz4`, `raw_lz4`, `plain` and `json` with timestamped backup, unchanged no-op, invalid JSON refusal, encoding-error refusal and new-file Save As. |
| `tests/test_settlements.py` | 20 | Player identity discovery from `UsedDiscoveryOwnersV2`; owner status evaluation; scan report and diagnostics (unmatched owner, mixed identifiers, blank owner, missing owner, duplicate settlement `UniqueId`, repeated seed, conflicting ownership, ring-buffer index, orphan history/local data, duplicate IDs across files, invalid JSON); before/after preview; refuses invented fields or missing `Owner`; refuses file changed since inspection; confirmation and overwrite consent required; apply creates verified `SettlementStatesV2` backup, atomic write, whole-document validation, never overwrites an earlier backup; second apply is a no-op; `TS` only changed when requested; rollback when post-validation fails; compare backup/current; restore from backup; invalid identities refused; compact style preserved. |
| `tests/test_nmse.py` | 11 | NMSE editor backend (used by the Save Editor NMSE view): executable validation and detection helpers, layout, export, JSON validation, compare, validated import with backup and rollback. |
| `tests/test_cloud_sync.py` | 15 | Backend status reports experimental download/upload with conflict protection and all active modules present; title metadata and target validation; clear error messages; log redaction; game store validation and persistence (including the built-in Schedule I preset); Schedule I preset activation, `7cf0dd7a` SCID suffix check, Title Hub SCID lookup and missing-SCID refusal; upload workflow with fake storage: plan and preview, tamper refusal, successful upload with lock, independent before-upload backup, read-back verification, after-upload backup, journal and lock release; conflict detected before any write; cloud lock conflict; lock-release failure journaled; restore-originals mode; "no changes" refusal; tampered plan refused. |
| `tests/test_schedule_one.py` | 13 | Schedule I local slot discovery (old and current layouts, slot limit, newest-first ordering, description), manual slot folder choice and file list order; automatic document detection and file kind; Money, Rank and XP, Time, Game and organisation, Metadata, player and other-type sections; non-mutating form apply, float and bool edits, key order preservation, invalid input refusal; player cash in JSON-string and object `CashData` entries; summary lines; save round-trip with timestamped backup, unchanged no-op and refusal of invalid edits. |
| `tests/test_corvette_optimizer.py` | 21 | Tazmd Corvette Optimizer 2.1.1 mapping tables and reverse maps; ship slots and Corvette base matching (`PlayerShipBase`, `UserData`, names, readable-key saves); `.nmscorv`, `.nmsship` and `.so` export layouts and exact float text; backup of an existing export target and no-op for identical data; reading `.nmscorv`/`.json`/`.nmsship`/`.so`/objects/full-base files and rejecting bad ZIP, JSON, objects and missing parts; imports into raw-key and readable-key saves with target base `UserData`, `BaseType`, position and metadata preserved; `Default` name fallback; `.so` ownership-only name preservation; objects-only imports; refusals for non-Corvette and empty slots, bad indices and non-NMS documents. |
| `tests/test_release_metadata.py` | 11 | Version 24.0.6, product name, publisher and copyright across `__init__.py`, `pyproject.toml`, `version_info.txt`, `installer/XCSE.iss` (including UTF-8 BOM and required files), `XCSE.spec` (including `save_codec`, `save_editor`, `json_editor` and mapping data files), `build_exe.bat`, `build_windows_installer.bat`, `run_windows.bat`, `requirements-build.txt`, README, changelog, Windows build guide and this report; GUI version branding strings; icon structure (16/32/48/64/256 PNG images inside ICO) and 256 px logo. |
| `tests/test_ui_smoke.py` | 2 (skipped) | Window construction, page set, version title, editor load and validation label. Runs only when Tkinter and a display exist. |
| `tests/test_ui_static.py` | 6 | Static Tk checks without a display: `pack`/`grid`/`place` keyword options, reviewed option list for every `tk`/`ttk` class used (rejects Tk-only options on ttk widgets), built-in Save Editor wiring and NMSE editor wiring in the Editor tab; frozen launcher uses absolute imports and is the spec entry script, launcher imports the package `run` function, `__main__.py` supports a direct script run. |

## 3. Built-in save codec: how it was checked

- The LZ4 block compressor and decompressor are pure Python (`save_codec.py`). During
  development, `lz4_compress_block` / `lz4_decompress_block` were cross-checked against the
  installed `lz4` Python package (version 4.4.5) in a temporary environment, including
  decompressing blocks produced by the reference library and the reverse check. The released
  code and tests use only the standard library.
- Container round-trips (`hgsv2`, `nms_lz4`, `raw_lz4`, `plain` Latin-1 with trailing NUL,
  `plain` UTF-8, `json`) were tested with synthetic JSON saves, including a 600 KB payload
  that spans two 512 KiB NMS LZ4 chunks and Latin-1 text with high bytes.
- Editing round-trips through `save_editor.save_text_file` were tested for all five formats:
  decode, edit Units, save with backup, confirm backup bytes equal the original file,
  re-decode, confirm the saved format is unchanged, confirm the subsequent save is an
  unchanged no-op, and confirm invalid JSON or unencodable text leaves the original file
  unchanged.
- **Not verified:** decoding or encoding an actual No Man's Sky save from the game, and
  loading an edited save in the game. Format details were taken from public No Man's Sky
  save documentation and MBINCompiler mapping data. Treat the codec as unverified in game.
- **NMSE editor view:** no NMSE program was available in this environment. The backend in
  `nms_cloud/nmse.py` is covered by the 11 tests in `tests/test_nmse.py`, and the new GUI
  wiring is checked by `tests/test_ui_static.py`. Export, launch, compare and import from
  the GUI were not run.
- **Schedule I support:** field names and the slot layout were checked against public
  Schedule I save files (Money, Rank, Time, Game, Metadata, Player and Inventory with
  `CashData` items stored as JSON strings inside `Items`). Temporary `SaveGame_N` folders and
  synthetic JSON files cover discovery, selection, form edits, embedded cash edits, summary
  lines and save with backup. **Not verified:** opening a real Schedule I save in the GUI,
  loading an edited save in Schedule I, and Xbox cloud download/upload for Schedule I. The
  public SCID is not known, so download reads it from Title Hub and checks the `7cf0dd7a`
  suffix; that lookup was tested only with fake Title Hub entries.
- **Tazmd NMS Corvette Optimizer ship files:** the `.nmscorv`, `.nmsship` and `.so`
  layouts, key names (`Mapper` 57 pairs, `MapperSO` 60 pairs), `Default` name handling and
  target base preservation rules were taken from the public Tazmd NMS Corvette Optimizer
  2.1.1 release (the release binary was decompiled for inspection). No Windows Optimizer
  run and no real Corvette ship file were available. Export/import was tested with
  synthetic saves and synthetic files that follow those layouts; real Optimizer files and
  the GUI ship buttons were not tested. Keep backups and check an exported/imported ship
  in the Optimizer and in game before cloud upload.

## 4. Defects found and fixed while testing

- **Version 24.0.2 (built-in editor):**
  - `flatten_scalars` replaced the custom currency label `Quicksilver (Specials)` with the
    plain mapped name. Fixed so the form shows the currency label.
  - `_parse_float` accepted non-JSON numeric text such as `01`, `.5` or `1.` and returned a
    plain float, which lost exact text. Fixed: numbers are checked against JSON numeric
    syntax; edited floats keep their exact text as `RawFloat`; invalid text is refused.
  - The bundled mapping `mapping.json` was verified to load 1503 forward key mappings and
    was added to the PyInstaller spec and installer documents.
- **Version 24.0.1 (startup fixes reported with screen photos after the first source package):**
  - `ImportError: attempted relative import with no known parent package` in the built EXE.
    Cause: `XCSE.spec` used `xbox_save_editor\__main__.py` as the PyInstaller entry script,
    and PyInstaller runs that script as a top-level module, where `from . import ...` fails.
    Fix: root launcher `run_xcse.py` with absolute imports only; the spec now uses it;
    `__main__.py` also handles a direct script run (`python xbox_save_editor\__main__.py`).
    The rebuilt EXE was **not** run here (no Windows).
  - `TclError: bad option "-relwidth"` when the window was built from source. Cause: the
    header accent bar called `pack(..., relwidth=...)`; `relwidth` is a `place` option.
    Fix: the four colour slices now use `place(relx=..., relwidth=..., relheight=1.0)`.
    The fixed window was **not** viewed here (no Tkinter, no display); the static option
    test in `tests/test_ui_static.py` now rejects this class of error.
- `core.restore_backup` crashed with `NameError` on the post-restore verification helper.
  Fixed; restore tests pass.
- Log redaction did not remove bare `token=...` / `key=...` pairs. A rule for `key=value`
  secret pairs was added; the redaction test passes.
- `__main__.py` now uses `APP_NAME` in its fatal-startup message box.
- `XCSE.spec` lists both PowerShell broker scripts explicitly instead of a wildcard.
- Test fixture corrections: a malformed SCID in test data was replaced with a valid UUID;
  the tamper test now keeps the file length so it exercises the SHA-256 mismatch message.

## 5. What was verified about No Man's Sky settlement data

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
  above. Its bundled `mapping.json` supplies the readable save field names used by the Save
  Editor.

XCSE follows the same conservative rules. The exact game-internal cause of
"Settlement Control Unavailable / Management Position Not Vacant" is **not documented by the
game**, so the tool repairs only a verifiable stale, blank, mixed or conflicting `Owner` and
never claims to fix other causes. Settlement repairs were not tested in the game.

## 6. Not tested — limitations you must know

1. **Windows executable and installer were not built here.** PyInstaller cannot cross-compile
   from Linux to Windows, and Inno Setup 6 requires Windows. The release therefore contains
   complete, test-checked build inputs (`XCSE.spec`, `version_info.txt`, `assets\xcse.ico`,
   `installer\XCSE.iss`, `build_exe.bat`, `build_windows_installer.bat`), not compiled
   binaries. Build on Windows 10/11 with `build_windows_installer.bat`; see
   `WINDOWS_BUILD_README.md`. Do not treat this source snapshot as having a compiled
   `XCSE.exe` or `XCSE_v24.0.6_Setup.exe`.
2. **The Tkinter GUI was not launched or viewed here.** Tkinter and a display are absent in
   this environment; the GUI was checked by compilation, import of non-GUI modules, static
   options and static strings. The graphical Save Editor panel, its section list, form
   scrolling, All values tree, raw/graphical/NMSE switching and the NMSE editor panel have
   **not** been seen running. The two GUI smoke tests exist and run automatically on a
   machine with Tkinter and a display. The new **Starships** Corvette Optimizer
   **EXPORT SHIP FILE…** / **IMPORT SHIP FILE…** buttons were not seen or clicked.
   Open the app on Windows to check layout, fonts, hover effects, the animated logo and
   every Save Editor control.
3. **No real No Man's Sky save was decoded or loaded in game.** The built-in codec and
   graphical editor were tested only with synthetic saves. Real saves may contain format
   details or field names that need adjustment. Test on a copied save with a known backup
   before writing to a real save, and check the result in game before uploading to Xbox cloud.
   **Schedule I** forms were also not tested with a save loaded in the game; test on a copy
   of a real `SaveGame_N` folder and check the result in Schedule I before using the save.
4. **No live Xbox service test.** Sign-in through the Xbox app, real download, real upload,
   real cloud lock contention and real title-history lookup were not exercised. Download and
   upload are marked **experimental** in the app. Upload was tested only against a simulated
   server; the earlier project reported that a real-account download worked, but that was not
   re-verified here. A real-account upload is unconfirmed.
5. **NMSE editor hand-off not tested against real NMSE.** The Save Editor NMSE view calls
   `nms_cloud/nmse.py` to detect and launch an installed NMSE copy, export a download,
   compare files and import edits with a backup. The real NMSE program was not available
   here, the GUI was not run, and no Windows launch test was done. NMSE is optional for
   XCSE 24.0.6; the built-in editor does not need it.
6. **Local Windows save discovery not tested on Windows.** Discovery was tested against a
   temporary folder structure, not a real `%LOCALAPPDATA%\Packages\...\SystemAppData\wgs`
   installation.
7. **PyInstaller build not exercised here.** The Linux PyInstaller attempt stopped because
   this VM's Python has no `libpython3.12.so.1.0`, so even the collection step could not run.
   Hidden imports, package data and the bundled mapping files were verified by reading the
   spec and by existence tests.
8. **Schedule I Xbox cloud preset not tested against live Xbox.** The preset carries the
   public Title ID `2096160122` and PFN `TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p`, but
   the SCID is read from Xbox Title Hub at download time. Real Title Hub output, cloud
   container layout and upload for Schedule I were not tested.
9. **Tazmd Corvette Optimizer interop not tested against the real app or a real Corvette.**
   The file format and key maps come from the public Optimizer 2.1.1 release, and tests use
   synthetic saves and files. Open a real Corvette save, export each format, load it in the
   Windows Optimizer (or import a file exported by the Optimizer), and check the result in
   game on a disposable save before uploading to Xbox cloud. The Optimizer is a separate
   project and is not bundled or launched by XCSE.

## 7. How to reproduce and finish verification on Windows

```bat
:: from the extracted source folder, Windows 10/11 x64 with Python 3.10+ (Tkinter) and Inno Setup 6
py -m unittest discover -s tests -t . -v
run_windows.bat              :: runs the app from source (py -m xbox_save_editor)
build_windows_installer.bat  :: rebuilds the EXE and installer
```

Then check:

0. `run_windows.bat` opens the main window (header, accent bar, all six pages) without errors.
1. `dist\XCSE\XCSE.exe` starts on a PC without Python and shows `XCSE - Xbox Cloud Save Editor 24.0.6`
   with the `VERSION 24.0.6` badge.
2. File properties of `XCSE.exe`: ProductName `XCSE - Xbox Cloud Save Editor`, FileVersion
   `24.0.6.0`, CompanyName `Dagger Development Team`, LegalCopyright `© 2026 Dagger Development Team`.
3. `Output\XCSE_v24.0.6_Setup.exe` installs, creates the Start menu entries and optional
   desktop shortcut, launches the app, and uninstalls cleanly.
4. `tests/test_ui_smoke.py` runs (not skipped) when Tkinter and a display exist.
5. With a **disposable save or test account**: Save Library backup/verify/restore; Save Editor
   open, GRAPHICAL sections, All values, RAW JSON, SAVE with backup, Save As `.json`;
   Save Tools inspect/validate/scan; cloud download; upload only after checking the save in
   game.
6. With a **copied real save from your PC**: open it in Save Editor, confirm Save overview,
   Player, Starships, Multi-tools, Inventories and All values show readable fields, make a
   small reversible edit, save, reload the file, and check it in game before uploading.
7. With an **installed NMSE copy and a disposable download**: open **Save Editor → NMSE**,
   detect or locate `NMSE.exe`, choose the download, export, open the `nmse` folder in NMSE,
   save a small edit, compare, import, confirm the `nmse-backups` backup, and check that the
   built-in Save Editor still opens the edited file.
8. With a **copied Schedule I save folder**: open **Save Tools → OPEN SCHEDULE I SAVE…**,
   choose a slot and `Money.json`, edit `OnlineBalance`, apply and save, reload and confirm
   the backup and new value. Check the Rank, Time, Game, Metadata and player cash forms.
   Then load the save in Schedule I on a disposable save and confirm the values in game.
   For Xbox cloud, confirm that the Schedule I preset download obtains a SCID ending in
   `7cf0dd7a` before any upload test.
9. With a **copied real Corvette save**: in **Save Editor → Starships**, select the
   Corvette, use **EXPORT SHIP FILE…** for `.nmscorv`, `.nmsship` and `.so`, and open each
   file in the Windows Tazmd NMS Corvette Optimizer. Then export a ship from the Optimizer
   and use **IMPORT SHIP FILE…** in XCSE; confirm the build objects, ownership and name,
   confirm the target base `UserData`, `BaseType` and position did not change, click
   **SAVE**, check the backup, reload the save and test it in game. Also test **UNDO** after
   an import and a `.so` import on a non-Corvette ship slot.

---

© 2026 Dagger Development Team · XCSE - Xbox Cloud Save Editor · Version 24.0.6
