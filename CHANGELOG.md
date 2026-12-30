# Changelog

All notable changes to **XCSE - Xbox Cloud Save Editor** by **Dagger Development Team**.
This project follows a simple version scheme. Copyright © 2026 Dagger Development Team.

## [24.0.7] - 2026-12-30

### Removed

- Removed built-in Schedule I save support and the Schedule I Xbox cloud preset.
  Ordinary JSON files still open in the built-in Save Editor.
- Removed `xbox_save_editor/schedule_one.py`, `tests/test_schedule_one.py`, the Schedule I
  editor forms, Save Tools discovery button, summary lines and cloud preset.

### Changed

- Version bumped to **24.0.7** in metadata, installer, spec, build scripts, source package,
  docs and tests.
- Updated Windows version resource to `24.0.7.0`.
- `XCSE.spec` no longer includes `xbox_save_editor.schedule_one`.
- Source package: `XCSE_v24.0.7_SOURCE.zip`.

### Notes and limits

- The Windows EXE and installer were **not** compiled in the Linux build environment.
- The GUI was not opened in the Linux build environment (no Tkinter/display).

## [24.0.6] - 2026-12-30

### Added

- **Tazmd NMS Corvette Optimizer ship file support** in the built-in Save Editor
  (`xbox_save_editor/corvette_optimizer.py`):
  - **Starships → EXPORT SHIP FILE…** writes `.nmscorv`, `.nmsship` (ZIP with
    `objects.json`, `so.json`, `ccd.json`) or `.so` (ship ownership only), using the
    Optimizer 2.1.1 key maps and readable names. `.nmscorv`/`.nmsship` require a
    matching `PlayerShipBase` Corvette build; `.so` works for any ship slot with a
    ShipOwnership record. An existing export target gets a backup before atomic
    replacement; an identical target is not rewritten.
  - **Starships → IMPORT SHIP FILE…** reads `.nmscorv`, `.nmsship`, `.so`, objects JSON
    arrays and full base JSON. It replaces build objects and ship ownership (ownership
    only for `.so`, objects only for an array), preserves target base `UserData`,
    `BaseType`, position and other base fields, handles `Default` names with the file
    stem, and keeps imports as unsaved editor changes for **UNDO** or **SAVE** with the
    normal backup workflow.
  - Raw and readable save key styles are converted both ways; unknown keys are
    preserved. Adds `tests/test_corvette_optimizer.py`, an `XCSE.spec` hidden import and
    About/README notes.

### Changed

- Version bumped to **24.0.6** in metadata, installer, spec, build scripts, tests and docs.

### Notes and limits

- Checked with synthetic saves and synthetic Optimizer files built from the public
  Optimizer 2.1.1 format. The Windows Optimizer app, a real Corvette ship file and real
  game/cloud saves were not tested here.
- The GUI controls were not opened in the Linux build environment (no Tkinter/display).

## [24.0.5] - 2026-12-28

Built-in **Schedule I** save support.

### Added

- **Schedule I save support** in the built-in Save Editor (`xbox_save_editor/schedule_one.py`):
  - **OPEN SCHEDULE I SAVE…** in Save Tools finds local PC saves in
    `%USERPROFILE%\AppData\LocalLow\TVGS\Schedule I\Saves\<account>\SaveGame_1` to
    `SaveGame_5` (and older layouts with slots directly under `Saves`), shows organisation,
    game version, modified time and JSON file count, and can browse for a `SaveGame_N`
    folder. Choose a file (`Money.json`, `Rank.json`, `Time.json`, `Game.json`,
    `Metadata.json`, `Players/Player_0/Inventory.json`, `Players/Player_0/Player.json` or
    another JSON file).
  - **Graphical forms** for Money (`OnlineBalance`, `Networth`, `LifetimeEarnings`,
    `WeeklyDepositSum`), Rank and XP, Time and play time, Game and organisation
    (`OrganisationName`, `Seed`, `Settings.ConsoleEnabled`), Metadata (dates, versions,
    `PlayTutorial`) and player cash (`CashBalance` of the first `CashData` item, stored as an
    object or as JSON text inside a string). All values and RAW JSON are available for every
    file.
  - Any Schedule I JSON file is detected automatically when opened with **OPEN SAVE**;
    **INSPECT SAVE FILE** adds Schedule I detail lines.
  - Saves use the existing strict JSON validation, timestamped backup, atomic write,
    read-back check and rollback.
- **Schedule I Xbox cloud preset** in the built-in game list: Title ID `2096160122`
  (`0x7cf0dd7a`), PFN `TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p`. The public SCID is
  not known, so download reads it from Xbox Title Hub and validates the `7cf0dd7a` suffix.
  Upload uses the SCID recorded by the download target.

### Changed

- Version bumped to **24.0.5** in metadata, installer, spec, build scripts, source package,
  docs and tests.
- `XCSE.spec` includes `xbox_save_editor.schedule_one` as a hidden import.
- Save Tools, Save Editor header, Dashboard, About and Xbox Cloud Sync notes mention
  Schedule I.

### Notes and limits

- Schedule I forms were checked against public Schedule I save files and automated tests
  only. They were not tested with a real save loaded in the game.
- The Schedule I Xbox cloud SCID is read at run time. Real Xbox cloud download/upload for
  Schedule I, and the layout of its cloud containers, were not tested.
- The Tkinter GUI was not opened in the Linux build environment (no Tkinter/display).
- Windows EXE and installer were not compiled in the Linux build environment.

## [24.0.3] - 2026-12-27

NMSE is now available as an optional external editor inside the Save Editor tab, next to
the built-in graphical and raw JSON views.

### Added

- **NMSE editor view** in the **Save Editor** tab (`NMSE` toolbar button): instructions,
  executable detection, manual executable selection, launch, download selection and
  export/compare/import workflow.
  - **DETECT NMSE**, **LOCATE NMSE EXECUTABLE…**, **LAUNCH NMSE**, **GET NMSE**.
  - **CHOOSE DOWNLOAD…**, **OPEN DOWNLOADS**, **OPEN NMSE FOLDER**.
  - **1. EXPORT TO NMSE** copies a download's editable saves to `<download>\nmse`.
  - **2. COMPARE ORIGINAL VS MODIFIED** shows changed, missing and invalid files.
  - **3. IMPORT EDITED SAVES** validates JSON, refuses missing or malformed files, creates
    a timestamped verified backup in `<download>\nmse-backups`, writes changed files
    atomically, reads them back and rolls back on failure.
- Cloud Sync page: **EXPORT TO NMSE**, **IMPORT FROM NMSE** and **OPEN NMSE EDITOR**
  actions next to the built-in Save Editor workflow.
- Dashboard: **NMSE EDITOR** status card and quick action.
- Save Tools page: **OPEN NMSE EDITOR** button and NMSE workflow help.
- `xbox_save_editor/nms_cloud/nmse.py` is again used by the GUI. XCSE still does not bundle
  or redistribute NMSE.

### Changed

- Save Editor header, toolbar and dashboard describe NMSE as an optional editor. The
  built-in graphical editor, raw JSON editor and built-in codec are unchanged.
- Version bumped to **24.0.3** in metadata, installer, spec, build scripts, source package,
  docs and tests.
- `tests/test_ui_static.py` now requires both the built-in editor wiring and the NMSE editor
  wiring; `tests/test_ui_smoke.py` switches to NMSE mode and back when Tkinter and a display
  exist.

### Notes and limits

- XCSE does not include NMSE. The real NMSE program was not available in the build
  environment; the GUI was checked by compilation and static tests only. Test export,
  launch, compare and import with an installed NMSE copy on Windows.
- The Tkinter GUI was not opened in the Linux build environment (no Tkinter/display).
  Verify the NMSE panel layout on Windows.
- Windows EXE and installer were not compiled in the Linux build environment.

## [24.0.2] - 2026-12-25

Full graphical No Man's Sky save editor in the Editor tab, with a built-in save decoder and
encoder. No NMSE or other third-party editor is required.

### Added

- **Built-in save codec** (`xbox_save_editor/nms_cloud/save_codec.py`): pure-Python LZ4 block
  compressor and decompressor; decodes and encodes `HGSAVEV2` frames, NMS LZ4 streams
  (`0xE5A1EDFE` 16-byte headers, 512 KiB chunks), raw LZ4 blocks, plain JSON payloads
  (Latin-1 or UTF-8, optional trailing NUL) and UTF-8 JSON files. No third-party Python
  package is needed.
- **Save Editor model** (`xbox_save_editor/save_editor.py`): strict JSON parsing that keeps
  exact float text (`RawFloat`), duplicate-key rejection, JSON Pointer tree operations,
  active-save detection, readable key map, graphical field specs and sections, node
  edit/rename/add/delete, and save with timestamped backup, atomic write, read-back
  validation and rollback.
- **Graphical Save Editor** in the Editor tab (now **Save Editor**):
  - left list with Save overview, Player, Starships, Multi-tools, Settlements, Frigates,
    Exocraft, Companions, Inventories and All values (only sections present in the save
    are shown);
  - form fields with APPLY CHANGES, record and inventory/slot selectors, currency fields
    shown as unsigned values (Units, Nanites, Quicksilver) and stored as the game stores them;
  - **All values**: full JSON tree with readable field names, search, value editor, key
    rename, add child, delete and open-in-raw-JSON, plus graphical UNDO/REDO;
  - **RAW JSON** fallback with format/compact, JSON tree view, validate, find/replace,
    changed-line highlighting and comparison;
  - **OPEN SAVE**, **SAVE**, **SAVE AS…**, **RELOAD**, **VALIDATE**, **COMPARE…**.
- Bundled **MBINCompiler `mapping.json`** (7.15.2-pre1) as
  `xbox_save_editor/data/nms_mapping.json` under LGPL-3.0, with `NOTICE.txt` and
  `LICENSE-LGPL-3.0.txt`, to show readable field names. Keys are never renamed
  automatically. Included in `XCSE.spec` and the installer docs.
- **Save Tools** page replaces the NMS Toolkit page: OPEN SAVE IN EDITOR, OPEN DOWNLOAD IN
  EDITOR, INSPECT SAVE FILE, OPEN DOWNLOADS, VALIDATE JSON, SCAN DECODED SAVE FOLDER,
  OPEN SCAN FOLDER and SAVE DIAGNOSTICS REPORT.
- Tests: `tests/test_save_codec.py` and `tests/test_save_editor.py`; static GUI wiring test
  in `tests/test_ui_static.py`.

### Changed

- Xbox Cloud Sync workflow is now **1. DOWNLOAD**, **2. OPEN IN SAVE EDITOR**,
  **3. UPLOAD**, **RESTORE ORIGINALS**. The second button opens a downloaded editable save
  directly in the built-in Save Editor; it no longer exports to NMSE.
- Dashboard: the NMSE card is replaced by **BUILT-IN SAVE EDITOR** (READY / FILE OPEN);
  quick action **SAVE EDITOR**; hero text describes the built-in editor.
- Sidebar: **Save Editor** (graphical and raw) and **Save Tools** (inspect and diagnostics).
- Settlement Recovery text now explains how to use decoded JSON with the built-in Save
  Editor and Save As instead of NMSE export/import.
- Version bumped to **24.0.2** in metadata, installer, spec, build scripts, source package,
  docs and tests; `XCSE.spec` includes `save_codec`, `save_editor`, `json_editor` and the
  mapping data files; `cloud_sync.ACTIVE_MODULES` includes `save_codec.py`.
- `save_editor._parse_float` keeps exact numeric text as `RawFloat` and rejects non-JSON
  numeric forms such as `01`, `.5` or `1.`.

### Removed from the GUI

- NMSE detection, locate, launch and export/import controls. The legacy
  `xbox_save_editor/nms_cloud/nmse.py` helper and its tests remain for backward
  compatibility, but the GUI does not call it.

### Notes and limits

- The built-in codec and editor were tested with synthetic saves for all five formats and
  round-trips; no real No Man's Sky save was available in the build environment. Test on a
  disposable save before uploading to Xbox cloud.
- Windows EXE and installer were not compiled in the Linux build environment.
- The Tkinter GUI was not opened in the Linux environment (no Tkinter/display); verify the
  layout on Windows.

## [24.0.1] - 2026-12-25

Release finalization: completed the desktop application, added the guarded Settlement Repair
module, hardened file handling, and set version 24.0.1 everywhere.

### Added

- **Settlement Repair & Recovery** (`nms_cloud/settlements.py` + GUI page):
  - `SettlementStatesV2` / `Owner` inspection using the structure verified against NMSE and
    MBINCompiler (`LID`, `UID`, `USN`, `PTK`, `TS`; player identities from
    `CommonStateData.UsedDiscoveryOwnersV2`).
  - Diagnostics: owner not in player identities, mixed owner identifiers, blank owner,
    settlement without owner, duplicate settlement `UniqueId`, repeated seed, conflicting
    ownership, ring-buffer index out of range, history/local data without settlement,
    duplicate IDs across files; per-file SHA-256; JSON/text reports.
  - Guarded repair of an **existing** `Owner` object only: before/after preview, two explicit
    confirmations, timestamped `.xcse-settlement-backup-*`, backup SHA-256 verification,
    atomic write, whole-document post-validation (only the target `Owner` may differ),
    rollback on validation failure, compare backup with current, restore from backup.
  - Never deletes settlement records, never reorders the array, never creates missing fields,
    never clears values, leaves `TS` unchanged, preserves compact/pretty JSON style and all
    unknown fields.
- **Release engineering:** `assets/xcse.ico` (16–256 px) and `assets/xcse_logo.png`
  generated by `tools/make_icon.py`; `version_info.txt` (Windows version resource);
  `pyproject.toml` (package metadata 24.0.1); updated `XCSE.spec` (hidden imports for all
  backend modules, data files, icon, version resource, no UPX) and `installer/XCSE.iss`
  (Inno Setup 6: 24.0.1, publisher/copyright, x64 + Windows 10+, license page, desktop and
  Start menu shortcuts, uninstaller, `Output\XCSE_v24.0.1_Setup.exe`).
- **Documents:** this changelog, rewritten `README.md`, updated `WINDOWS_BUILD_README.md`,
  and `TESTING_REPORT.md`.
- **Tests:** `tests/` unittest suite (save library, JSON editor, settlements, NMSE, cloud
  workflow with an in-memory simulated server, release metadata, skip-safe GUI smoke test).

### Changed

- **Branding and version:** product name `XCSE - Xbox Cloud Save Editor`, version `24.0.1`,
  publisher `Dagger Development Team`, copyright `© 2026 Dagger Development Team` in the
  window, header, About dialog and all release files. Executable and installer name is now
  `XCSE` (was `XboxSaveEditor` in the old shortcut-free builder).
- **GUI redesign** (`gui.py`): dark graphite theme with Xbox-style green, red action accents
  and gold highlights; header with a custom animated glitch emblem and prominent version
  badge; sidebar navigation with custom canvas icons and hover/active states; dashboard with
  live status cards, quick actions and redacted activity log; responsive layout; footer
  status, progress bar and About dialog; background tasks with status notifications.
- **Save Library** (`core.py`): backup manifest schema 2 (version, timestamps, SHA-256 and
  size per file); backups never overwrite an earlier backup; refuses destination inside the
  source (or the reverse); verifies manifests and files and reports incomplete/corrupt
  backups with a reason; restore now verifies first, ignores unsafe manifest paths, creates
  a safety backup in `pre-restore\`, writes via staging, swaps with rollback, and keeps
  journals (`journals\`) with startup recovery for interrupted restores; export backup ZIP;
  search/filter and package file counts.
- **JSON Editor** (`json_editor.py` + GUI page): strict JSON validation (duplicate keys and
  `NaN`/`Infinity` rejected, line/column messages), syntax-aware raw view with line numbers,
  tree view, undo/redo, find/replace with regex and case options, changed-line highlighting
  against the loaded baseline, unified diff against another file, validated atomic save
  with a never-overwritten `.bak` backup and read-back check.
- **Xbox Cloud Sync** (`cloud_sync.py` + GUI page): reports the active `nms_cloud` backend
  with explicit **experimental** status for download and upload; short user messages for
  conflict, lock and Windows-only errors; full workflow in the GUI (game picker, Add game
  from Xbox title history, SCID/Title ID/PFN validation, download, NMSE export/import,
  upload, restore originals, checklist). Before-upload verification already in the backend
  is surfaced: cloud lock, ETag conflict stop, independent before-upload backup, read-back
  hash verification, after-upload backup and journal.
- **NMSE Toolkit** (`nmse.py` + GUI page): detection and executable validation, staged
  export to `<download>\nmse\<container>\` (refuses overwrite and non-No Man's Sky targets),
  original-vs-modified comparison (changed/missing/extra/invalid), whole-import validation
  before any write (missing/malformed/duplicate-key files refuse the import), timestamped
  backup with manifest, atomic write with read-back and rollback, read-only scan and report.
- **Logging** (`app_logging.py`): rotating log file with redaction of Bearer/Authorization
  values, signatures, cookies, lock tokens, `token=`/`key=` pairs, JWT-like strings, long
  opaque strings and `xuid(...)` identifiers.

### Fixed

- **Startup errors found on the first Windows test (fixed after the first source package):**
  - The frozen app stopped with `ImportError: attempted relative import with no known parent
    package`. PyInstaller ran `xbox_save_editor\__main__.py` as a top-level script, where its
    relative import fails. `XCSE.spec` now starts from `run_xcse.py`, which uses absolute
    imports only; `__main__.py` also accepts a direct script run.
  - The main window stopped with `TclError: bad option "-relwidth"`. The header accent bar
    passed `relwidth` to Tk `pack`, which has no such option. The four colour slices now use
    `place` with relative widths.
- `tests/test_ui_static.py` checks Tk geometry and widget options by reading the GUI source,
  so these option errors fail the tests without a display.
- `nms_cloud/download.py`: `local_pfn` derived the package family name incorrectly from the
  installed package folder; it now converts `Name_Version_Arch__PublisherId` to
  `Name_PublisherId`.
- Restore and backup code no longer allows a backup destination inside the source folder or
  a manifest path to escape its folder.
- Old builder produced `dist\XboxSaveEditor\XboxSaveEditor.exe` while the installer expected
  `dist\XCSE\XCSE.exe`; both scripts now target `XCSE`.

### Notes and limitations

- The Windows executable and installer were **not compiled** in the Linux environment used
  for this release. Build them on Windows 10/11 with `build_windows_installer.bat`.
- Cloud download/upload were tested against a simulated server only (the earlier project
  reported a real-account download worked; a real upload is still unconfirmed).
- Settlement repair addresses stale or conflicting ownership metadata. The game does not
  document the exact cause of "Management Position Not Vacant"; repairs are refused when no
  existing `Owner` object or no verifiable identity is available.
- No actual decoded save from a game and no real NMSE executable were available for testing.

## Earlier history (pre-24.0.1, from the project files)

### 3.0.0 and NMS integration

- Added No Man's Sky cloud backend (`xbox_save_editor/nms_cloud/`) adapted from Save Garage:
  Xbox app broker, discovery, download, editable workspace, uploads with conflict checks.
- Added No Man's Sky Toolkit tab: NMSE release-page shortcut, executable selection, saved
  path setting, launch action, NMSE export/import bridge, read-only decoded JSON
  diagnostics (duplicate keys, invalid JSON, file hashes, structural counts, likely save
  domains) and JSON/text report export.
- Added Settlement Repair & Recovery tab (diagnostic): decoded-save settlement, overseer,
  management and ownership inspection, candidate ID duplication checks, SHA-256 reporting,
  report export. Diagnostic only at that time.
- NMSE is separately licensed under AGPL-3.0 and is not bundled.

### GUI visual refresh (pre-release build)

- Reworked the header with a custom Xbox-inspired glitch emblem drawn in Tkinter.
- Applied a dark graphite, Xbox-green, red and gold visual system to buttons, trees,
  comboboxes, status/footer and hover states.
- Increased default and minimum window sizes.

### Initial cloud reference status (v5, 3.0.0 era)

- Readiness checks for the supplied Xbox Connected Storage backend modules.
- No Man's Sky metadata validation gate.
- Direct cloud writes disabled at that time.

---

© 2026 Dagger Development Team · XCSE - Xbox Cloud Save Editor · Version 24.0.7
