# XCSE - Xbox Cloud Save Editor

**Version 24.0.1** · Publisher: **Dagger Development Team** · Copyright **© 2026 Dagger Development Team**

Back up, inspect, edit and transfer Xbox saves from a Windows PC, with a focus on
*No Man's Sky*. XCSE keeps a SHA-256 verified backup before it changes or restores a save.

![XCSE logo](assets/xcse_logo.png)

> **Cloud status:** Xbox cloud download and upload are **experimental**. Both were tested
> against a simulated Xbox server. The earlier project reported that a real-account
> **download** worked; a real-account **upload** is not confirmed. Use a test account and
> keep independent backups. See [Tested and not tested](#tested-and-not-tested).

---

## Contents

1. [Requirements](#requirements)
2. [Install and start](#install-and-start)
3. [Dashboard](#dashboard)
4. [Save Library](#save-library)
5. [Built-in JSON Editor](#built-in-json-editor)
6. [Xbox Cloud Sync (experimental)](#xbox-cloud-sync-experimental)
7. [No Man's Sky Toolkit (NMSE)](#no-mans-sky-toolkit-nmse)
8. [Settlement Repair & Recovery](#settlement-repair--recovery)
9. [Security, logging and privacy](#security-logging-and-privacy)
10. [Windows EXE and installer](#windows-exe-and-installer)
11. [Tested and not tested](#tested-and-not-tested)
12. [Project layout](#project-layout)
13. [Credits and license](#credits-and-license)
14. [Version 24.0.1](#version-2401)

---

## Requirements

| Use | Requirements |
| --- | --- |
| Run from source | Windows 10/11 x64, Python 3.10 or newer with Tkinter. Linux/macOS can open the GUI and use the Save Library, JSON Editor, NMSE file tools and Settlement Recovery, but local Xbox package discovery is Windows-only. |
| Run the built app | Windows 10/11 x64. No separate Python install is needed; Python and Tkinter are bundled by PyInstaller. |
| Xbox cloud features | Windows 10/11 x64, the **Xbox app** installed and signed in to the account that owns the save, and an internet connection. |
| NMSE editing | [NMSE](https://github.com/vectorcmdr/NMSE) installed separately (AGPL-3.0). XCSE does not bundle NMSE. |

## Install and start

### Option A - Installer (after you build it on Windows)

1. Run `Output\XCSE_v24.0.1_Setup.exe` (an identical copy is also written as `Output\XCSE-Setup.exe`).
2. Choose the install folder. The installer offers a **desktop shortcut** (optional) and adds
   **Start menu → XCSE** entries for the app, the user guide and the uninstaller.
3. Start **XCSE - Xbox Cloud Save Editor** from the Start menu or desktop.

Uninstall with **Settings → Apps** or the Start menu uninstaller. User data (backups,
settings, logs) is kept outside the install folder and is not removed.

### Option B - Portable build (after you build it on Windows)

Run `dist\XCSE\XCSE.exe`. Keep the whole `dist\XCSE` folder together when you copy it.

### Option C - Run from source

Double-click `run_windows.bat`, or run:

```bat
py -m xbox_save_editor
```

No third-party Python packages are needed to run XCSE. Tests use only the standard library.

> **About this source snapshot:** the Windows EXE and installer were **not** compiled in the
> Linux environment used to prepare this release. The build scripts, spec, icon and version
> metadata are complete and tested for consistency; run `build_windows_installer.bat` on
> Windows 10/11 to produce the real `dist\XCSE\XCSE.exe` and
> `Output\XCSE_v24.0.1_Setup.exe`. See [Windows EXE and installer](#windows-exe-and-installer)
> and [TESTING_REPORT.md](TESTING_REPORT.md).

## Dashboard

The window header shows the custom glitch emblem with a short animated glitch effect, the
version badge **VERSION 24.0.1**, the cloud status badge and the publisher/copyright line.
The left sidebar has six pages with custom icons and hover states:

**Dashboard · Save Library · Built-in Editor · Xbox Cloud Sync · NMS Toolkit · Settlement Recovery**

The Dashboard shows five live status cards (local saves, verified backups, cloud backend,
NMSE, settlement records), quick actions and an **activity log**. Messages written to the
log have account tokens, signatures and identifiers removed first. The footer shows the
current task status, a progress bar during background work, and **About / Open backup
folder** buttons.

## Save Library

The **Save Library** page works with local Windows Xbox (WGS) save packages.

- **Detect packages:** scans `%LOCALAPPDATA%\Packages\*\SystemAppData\wgs` and lists
  packages with game name, file count, size and modification date. **Rescan** refreshes the
  list. Type in **Search** to filter by package or game name.
- **Open save location** opens the selected package folder in File Explorer.
- **Create verified backup** copies the package into the backup folder (default
  `Documents\XboxSaveBackups`, change it with **Set backup folder**) as a timestamped folder
  with a manifest (SHA-256 and size of every file). An existing backup is never overwritten;
  a number is added to the folder name if needed. A backup whose destination lies inside the
  source, or the reverse, is refused.
- **Verify selected** checks the manifest, every listed file, missing files, extra files
  and unsafe paths. The backup tree shows each backup as `VERIFIED`, `INCOMPLETE` or
  `CORRUPT` with the reason (for example "SHA-256 mismatch", "size changed" or "missing").
- **Restore selected** asks for confirmation, verifies the backup first, makes a safety
  backup of the current live save under `<backup folder>\pre-restore\`, writes the restored
  files to a staging folder, verifies them, swaps them in and rolls back on error. A journal
  is kept in `<backup folder>\journals\`. If an earlier restore was interrupted, XCSE reports
  it at startup and can recover from the journal. A restore destination is accepted only if
  it looks like a WGS package folder (`SystemAppData\wgs` or a timestamp folder inside a
  `wgs` folder).
- **Export ZIP** writes the selected backup to a `.zip` file inside `<backup folder>\exports\`.

## Built-in JSON Editor

The **Built-in Editor** page opens UTF-8 JSON files such as NMSE-decoded saves. It has no
save decoder of its own; use NMSE for No Man's Sky binary saves.

- **OPEN JSON** loads a file. The raw JSON view has line numbers, syntax-aware tags, a
  monospace font, and highlights lines that differ from the loaded baseline (changed
  lines), search matches and the current match.
- **Tree view** shows the parsed document as a key/index/value/type table (limited to
  4000 rows; expand nodes as needed).
- **VALIDATE** checks strict JSON: duplicate keys and `NaN`/`Infinity` are rejected, with
  line and column. The status bar shows valid/invalid state while you type.
- **FORMAT** pretty-prints with 2-space indentation. **COMPACT** removes whitespace.
- **Find / Replace** supports **Regex** and **Match case**; **FIND NEXT** and **REPLACE ALL**
  are available. `Ctrl+F` focuses the Find box and `Ctrl+S` saves.
- **UNDO / REDO** use the text widget history (`Ctrl+Z` / `Ctrl+Y`).
- **COMPARE WITH FILE…** shows a unified text diff between the editor content and another
  file.
- **SAVE VALIDATED** validates first, refuses invalid JSON, writes a timestamped `.bak`
  copy of the existing file (never overwriting an earlier `.bak`), saves atomically
  (temporary file + replace), reads the file back to verify, and keeps every unknown field
  because it never rebuilds the document from a fixed schema.

## Xbox Cloud Sync (experimental)

The **Xbox Cloud Sync** page uses the Xbox app's own signed-in account through a native
broker (`nms_cloud/windows/*.ps1`). XCSE never asks for a password and never bypasses Xbox
authentication, the cloud lock or conflict protection.

> **Read this first:** download and upload are **experimental**. Tested against a simulating
> server only in this release. A real-account upload is not confirmed. Close No Man's Sky
> and let it finish syncing before any cloud action.

### Workflow

1. **Pick a game.** *No Man's Sky* is built in (Title ID `964706972`, SCID
   `29070100-b936-489a-bce8-b9af3980429c`). **ADD GAME…** lists games from your Xbox title
   history; IDs are validated (decimal Title ID, UUID SCID, package family name `Name_PublisherId`).
   The package family name (PFN) for No Man's Sky is read from Title Hub or the installed
   package at run time.
2. **1. DOWNLOAD** shows the signed-in gamertag and asks for confirmation. It downloads all
   cloud containers into `<backup folder>\xbox-cloud\downloads\<date and time>\` with:
   - `backup_manifest.json` + raw container files (immutable, SHA-256 recorded),
   - `editable/` (the files you may edit),
   - `nmse/` (created by **Export to NMSE**).
3. **2. EXPORT TO NMSE** / **3. IMPORT FROM NMSE** decode and re-import No Man's Sky saves
   (see [No Man's Sky Toolkit](#no-mans-sky-toolkit-nmse)). For other games, edit files in
   the download's `editable` folder directly.
4. **4. UPLOAD** previews every changed file (name, size, SHA-256), then asks for explicit
   confirmation. Before writing it:
   - takes the Xbox cloud lock (a lock held by another device stops the upload),
   - re-reads cloud metadata and **stops if the cloud save changed since the download**
     (Xbox ETag conflict), and
   - makes and verifies an **independent before-upload backup** under
     `<backup folder>\xbox-cloud\uploads\<date and time>\before-upload\`.
   It then uploads the changed containers, reads the cloud data back and compares SHA-256
   with the intended files, and stores an `after-upload` backup plus `journal.json` with the
   outcome (`verified`, `not-written`, or the failed stage). If validation fails after
   writing, XCSE tries to put the original containers back. **There is no guaranteed
   automatic rollback** for every failure: read `journal.json`, keep the `before-upload`
   folder, and use **RESTORE ORIGINALS** with an earlier download if needed.
5. **RESTORE ORIGINALS** uploads the untouched original files from a chosen download through
   the same guarded path.

Errors are shown as short messages with an error code (for example a conflict asks you to
download a fresh copy; a lock problem explains that another device holds the cloud lock).
Xbox account tokens and XUIDs are never written to the log.

## No Man's Sky Toolkit (NMSE)

The **NMS Toolkit** page connects XCSE to an installed copy of **NMSE** (No Man's Sky Save
Editor, a separate AGPL-3.0 project). XCSE does not bundle, modify or redistribute NMSE.

- **DETECT NMSE** searches common install folders and the saved setting.
  **LOCATE NMSE EXECUTABLE…** lets you pick the `.exe` yourself. **LAUNCH NMSE** starts it,
  and **GET NMSE** opens the official releases page.
- **EXPORT DECODED SAVES** takes a *downloaded cloud workspace* (from Xbox Cloud Sync),
  checks its backup manifest, and writes each container's decoded save files (for example
  `Slot0/data`) into `<download>\nmse\<container>\`. It refuses to overwrite an existing
  `nmse` folder, refuses non-No Man's Sky targets, and writes a manifest.
- In NMSE, open `<download>\nmse`, edit, and save.
- **COMPARE ORIGINAL VS MODIFIED** lists changed, missing, new (extra) and invalid-JSON
  files between the export and the edited files, with hashes. It changes nothing.
- **IMPORT EDITED SAVES** validates everything first: a missing or malformed file (invalid
  UTF-8, invalid JSON, duplicate JSON keys for files that look like JSON) stops the whole
  import **before any file is written**. It then creates a timestamped backup in
  `<download>\nmse-backups\<stamp>\` with a manifest, writes only changed files atomically,
  verifies the manifest and rolls back on error. Unmodified files are never rewritten, so
  unknown and unmodified data is preserved.
- **VALIDATE JSON** checks one JSON file; **SCAN DECODED SAVE FOLDER** runs a read-only
  diagnostic scan (strict JSON problems, duplicate keys, file hashes, counts of likely save
  data areas such as settlements, bases, ships, inventory, technology, missions, economy,
  discoveries, companions and multiplayer-related keys). **SAVE DIAGNOSTICS REPORT** exports
  the last scan.

After importing, upload with **Xbox Cloud Sync → 4. UPLOAD** only after you have tested the
result in game. XCSE does not invent save structures or game fields.

## Settlement Repair & Recovery

The **Settlement Recovery** page targets this in-game problem:

> **SETTLEMENT CONTROL UNAVAILABLE — MANAGEMENT POSITION NOT VACANT**

### What is verified

The save structure used here was checked against the NMSE source code
(`SettlementLogic.cs`, `SaveSlotManager.cs`, `MainStatsPanel.cs`) and MBINCompiler type
definitions (`GcSettlementState.cs`, `GcDiscoveryOwner.cs`):

- `PlayerStateData.SettlementStatesV2` is an array of settlement records
  (`GcSettlementState`). Each record has an `Owner` object.
- `Owner` is a `GcDiscoveryOwner` with fields `LID`, `UID`, `USN`, `PTK`, `TS`.
- `CommonStateData.UsedDiscoveryOwnersV2` lists the save owner's own discovery identities
  (`LID`, `UID`, `USN`, `PTK`).
- NMSE treats a settlement as the player's when a non-empty `Owner.LID`, `Owner.UID` or
  `Owner.USN` matches an identity in `UsedDiscoveryOwnersV2` (case-sensitive). NMSE's own
  ownership rewrite changes only fields that already exist and never adds missing keys.

**What is not claimed:** the game does not document the exact internal cause of
"Management Position Not Vacant". A stale or mismatched settlement `Owner` is a legitimate,
inspectable cause of lost settlement control, so XCSE can repair that condition. XCSE cannot
promise that every occurrence of the message has this cause, and it does not touch
Hello Games server-side records.

### Diagnostics (read-only)

**INSPECT DECODED SAVE FOLDER** scans decoded JSON files and reports:

- player identities from `CommonStateData.UsedDiscoveryOwnersV2`;
- every `SettlementStatesV2` record with name, seed, and `Owner` status
  (`matches_player`, `owner_not_matched`, `mixed_owner_identifiers`, `blank_owner`,
  `no_owner_object`, `unverified_no_player_identity`);
- diagnostics: owner not in player identities, mixed owner identifiers, blank owner,
  settlement without owner, duplicate settlement `UniqueId`, repeated settlement seed,
  conflicting ownership for the same settlement ID, settlement ring-buffer index out of
  range, settlement history or local data without a matching settlement, and duplicate IDs
  across files;
- the repair policy (`preview-and-apply-existing-owner-only`). The scan changes nothing.

**SAVE RECOVERY REPORT** writes the scan as JSON (with SHA-256 of each file) or text.

### Repair (guarded)

**REPAIR SELECTED SETTLEMENT OWNER…** changes **only an existing `Owner` object of one
selected `SettlementStatesV2` record**:

1. Pick the decoded JSON file, then the settlement record. Records without an existing
   `Owner` object are refused (XCSE does not create undocumented fields).
2. Choose the correct player identity found in `UsedDiscoveryOwnersV2` (or enter values
   manually; the preview then says that only structural checks are possible).
3. XCSE shows a **before/after preview**: changed fields, unchanged fields, warnings, the
   whole-document effect (only the target `Owner` may differ), an optional timestamp note,
   and the file SHA-256. The preview also refuses if the file changed since inspection.
4. You confirm twice (preview, then an explicit "overwrite existing owner data?" warning if
   the owner already has data).
5. XCSE writes a timestamped backup next to the file
   (`<name>.xcse-settlement-backup-YYYYmmdd_HHMMSS`), verifies it by SHA-256, writes the file
   atomically (temporary file + replace), reads it back and compares the whole document with
   the original: **only** the selected `Owner` object may differ; the array length, record
   order, settlement ID and every other value must be identical. If that validation fails,
   the original file is restored and the repair is reported as failed.

Rules: existing `Owner` fields are only updated with non-empty values; empty values are
never written (so nothing is cleared); fields that do not exist in the `Owner` are never
created; `TS` is left unchanged by the UI; records are never deleted or reordered; stats,
buildings, inventory, missions, discoveries and progression are never modified. If the
repair cannot be verified, XCSE explains why and leaves the save unchanged.

**COMPARE BACKUP WITH CURRENT…** shows a field-level difference between a settlement backup
and the current file. **RESTORE FROM SETTLEMENT BACKUP…** restores a backup after
confirmation (with a new timestamped backup of the current file first; it refuses to
overwrite an existing backup file).

After a repair: run **NMS Toolkit → IMPORT EDITED SAVES**, load the save in game and check
the settlement before uploading anything to Xbox cloud. Always test on a copy first.

## Security, logging and privacy

- **No credential logging.** `app_logging.py` removes `Authorization`/`Bearer` values,
  signatures, cookies, lock tokens, `token=`/`key=` values, JWT-like strings, long opaque
  strings and `xuid(...)` identifiers before writing. Log file:
  `%LOCALAPPDATA%\XboxSaveEditor\logs\xcse.log` (rotating, 3 files x 1 MB).
- **Atomic writes** (temporary file in the same folder + `os.replace`) for settings,
  backups, JSON editor saves, NMSE import and settlement repair.
- **Path traversal protection:** relative paths are resolved and must stay inside their
  allowed folder; backup manifests are checked for dangerous paths (absolute, `..`, drive
  letters, null bytes) before a restore reads anything.
- **Backup verification:** SHA-256 and size of every listed file, missing/extra files, and
  manifest structure. Incomplete or corrupt backups are shown with a reason and refused for
  restore.
- **Interrupted operations:** restore and upload keep journals; the Save Library recovers
  interrupted restores at startup.
- **Confirmations:** restore, cloud download/upload, NMSE import, settlement repair and
  settlement backup restore all ask first. No destructive action runs silently.
- **Xbox authentication** stays inside the Xbox app and the native broker. XCSE never
  handles your Microsoft password. Do not share download, upload or backup folders: they
  contain your XUID and container IDs.

### Where XCSE keeps files

| Data | Location |
| --- | --- |
| Settings | `%LOCALAPPDATA%\XboxSaveEditor\settings.json` |
| Log | `%LOCALAPPDATA%\XboxSaveEditor\logs\xcse.log` |
| Save Library backups (default) | `Documents\XboxSaveBackups\<package>_<date>_<time>\` |
| Restore safety backups / journals | `<backup folder>\pre-restore\`, `<backup folder>\journals\` |
| Cloud downloads | `<backup folder>\xbox-cloud\downloads\<date and time>\` |
| Cloud uploads | `<backup folder>\xbox-cloud\uploads\<date and time>\` (`plan.json`, `before-upload\`, `after-upload\`, `journal.json`) |
| NMSE export | `<download>\nmse\<container>\` |
| NMSE import backup | `<download>\nmse-backups\<date and time>\` |
| Settlement repair backup | next to the edited JSON: `<file>.xcse-settlement-backup-<date>_<time>` |

## Windows EXE and installer

Build on **Windows 10/11 x64** with Python 3.10+ (with Tcl/Tk) and
[Inno Setup 6](https://jrsoftware.org/isinfo.php). Detailed steps: [WINDOWS_BUILD_README.md](WINDOWS_BUILD_README.md).

```bat
build_exe.bat                 :: PyInstaller → dist\XCSE\XCSE.exe (one-folder app)
build_windows_installer.bat   :: PyInstaller + Inno Setup → Output\XCSE_v24.0.1_Setup.exe
```

- Entry point: `run_xcse.py` (absolute imports; the frozen app starts here). Do not use
  `xbox_save_editor\__main__.py` as the PyInstaller entry script: package-relative imports
  fail in the frozen app.
- Spec: `XCSE.spec` (hidden imports for all `xbox_save_editor.nms_cloud` modules, data files
  for the PowerShell broker scripts, license, icon, logo and title metadata; windowed mode;
  `assets\xcse.ico`; `version_info.txt`).
- Installer: `installer\XCSE.iss` (x64, Windows 10+, license page, desktop shortcut task,
  Start menu shortcuts, uninstaller with display icon; bundles `dist\XCSE\*` plus
  `README.md`, `CHANGELOG.md`, `TESTING_REPORT.md` and the GPL-3.0 license text in `docs\`).
- Outputs: `dist\XCSE\XCSE.exe` and `Output\XCSE_v24.0.1_Setup.exe` (the batch also copies
  it to `Output\XCSE-Setup.exe`).
- The built app carries Python, Tkinter and the standard library; end users need no Python
  install. The Xbox app and a signed-in account are still needed for cloud features.

The build scripts fail with a clear message if Python, Tkinter, PyInstaller output or Inno
Setup 6 is missing.

## Tested and not tested

Full results and limitations: [TESTING_REPORT.md](TESTING_REPORT.md).

| Area | Status in this release |
| --- | --- |
| Save Library: discovery, backups, SHA-256 verify, restore, rollback, recovery | Automated tests passed on Linux with disposable folders; real `%LOCALAPPDATA%\Packages` scanning not exercised on Windows. |
| JSON Editor: strict validation, duplicate keys, formatting, save with backup, find/replace, diff, tree | Automated tests passed. The Tkinter window itself was **not** opened in this environment (Tkinter and a display were not available); it was checked by compilation, imports and a skip-safe smoke test. |
| Cloud download / upload | Tested only against a simulated in-memory server (conflict, lock, before/after backup, read-back, restore). **Not tested against live Xbox services.** |
| NMSE export / import | Automated tests passed with synthetic files. Real NMSE executable, real launch and real decoded saves were **not** tested here. |
| Settlement diagnostics and repair | Automated tests passed with synthetic saves that follow the NMSE / MBINCompiler structure. **No actual decoded save from a game was available.** The in-game cause of the message is not documented. |
| Windows `XCSE.exe` and `XCSE_v24.0.1_Setup.exe` | **Not built in this environment** (Linux, no Windows toolchain, no Wine or Inno Setup). Build them on Windows with the scripts above. |
| Visual appearance of the GUI | Not viewed (no display/Tkinter here). The interface code passes compilation and import checks; review the look on Windows. |

## Project layout

```
xbox_save_editor/            application (GUI, core, JSON editor, cloud status, logging)
  nms_cloud/                 Xbox cloud backend (adapted from Save Garage) + NMSE + settlements
    settlements.py           settlement inspection, preview, guarded repair, backup compare/restore
    nmse.py                  NMSE detection, export, compare, validated import
  windows/ -> nms_cloud/windows/   PowerShell brokers for the Xbox app
tests/                       unittest suite with disposable fixtures (no real account needed)
tools/make_icon.py           regenerates assets/xcse.ico and assets/xcse_logo.png
assets/                      application icon and logo
installer/XCSE.iss           Inno Setup 6 installer script
XCSE.spec, version_info.txt  PyInstaller spec and Windows version metadata
run_xcse.py                  entry script for the frozen EXE (absolute imports)
build_exe.bat, build_windows_installer.bat, run_windows.bat
cloud_backend_reference/, reference_sources/   original reference files (historical, not imported)
README.md, CHANGELOG.md, TESTING_REPORT.md, WINDOWS_BUILD_README.md
```

Run the tests from the project folder:

```bat
py -m unittest discover -s tests -t . -v
```

## Credits and license

- **XCSE** — © 2026 Dagger Development Team. Distributed under the **GNU GPL v3.0**
  (`xbox_save_editor/nms_cloud/LICENSE`) because `nms_cloud` includes GPL-3.0 code.
- **`nms_cloud`** is adapted from [Save Garage](https://github.com/NotHGM/save-garage) by its
  contributors, including LotteWS's Xbox cloud work, under GPL-3.0. Keep that license and
  credit if you share the project.
- **NMSE** (No Man's Sky Save Editor) by vectorcmdr and contributors is a separate project
  under AGPL-3.0. It is not bundled or redistributed by XCSE. Settlement and ownership rules
  were checked against its source code (see `TESTING_REPORT.md`).
- **MBINCompiler** type definitions were used as a reference for No Man's Sky save field
  names. No game binaries or save files are included.
- The XCSE emblem (`assets/xcse.ico`, `assets/xcse_logo.png`, and the Tkinter canvas logo) is
  an original glitch-style design. It is not the Microsoft Xbox logo and implies no
  endorsement by Microsoft or Hello Games. "Xbox", "Xbox Cloud Save Editor" usage and
  "No Man's Sky" are used descriptively; all trademarks belong to their owners.

## Version 24.0.1

Version, product name, publisher and copyright are the same in the window title, header
badge, About dialog, `xbox_save_editor/__init__.py`, `pyproject.toml`, `version_info.txt`,
`installer/XCSE.iss`, `XCSE.spec`, the build scripts, `README.md`, `CHANGELOG.md` and
`TESTING_REPORT.md` — checked by `tests/test_release_metadata.py`.

See [CHANGELOG.md](CHANGELOG.md) for the full 24.0.1 change list.
