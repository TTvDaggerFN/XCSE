# XCSE - Xbox Cloud Save Editor

**Version 24.0.6** · Publisher: **Dagger Development Team** · Copyright **© 2026 Dagger Development Team**

Back up, inspect, edit and transfer Xbox saves from a Windows PC, with a focus on
*No Man's Sky* and built-in support for **Schedule I**. XCSE 24.0.6 includes a full
graphical No Man's Sky save editor in the **Save Editor** tab with its own save decoder and
encoder, built-in Schedule I JSON save forms, Tazmd Corvette Optimizer ship file
export/import, and an optional **NMSE** editor view for an installed NMSE copy. No NMSE or
other third-party editor is needed for the built-in editor. XCSE keeps a SHA-256 verified
backup before it changes or restores a save.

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
5. [Built-in Save Editor](#built-in-save-editor)
6. [Xbox Cloud Sync (experimental)](#xbox-cloud-sync-experimental)
7. [Save Tools](#save-tools)
8. [Settlement Repair & Recovery](#settlement-repair--recovery)
9. [Security, logging and privacy](#security-logging-and-privacy)
10. [Windows EXE and installer](#windows-exe-and-installer)
11. [Tested and not tested](#tested-and-not-tested)
12. [Project layout](#project-layout)
13. [Credits and license](#credits-and-license)
14. [Version 24.0.6](#version-2406)

---

## Requirements

| Use | Requirements |
| --- | --- |
| Run from source | Windows 10/11 x64, Python 3.10 or newer with Tkinter. Linux/macOS can open the GUI and use the Save Library, Save Editor, Save Tools and Settlement Recovery, but local Xbox package discovery is Windows-only. |
| Run the built app | Windows 10/11 x64. No separate Python install is needed; Python and Tkinter are bundled by PyInstaller. |
| Xbox cloud features | Windows 10/11 x64, the **Xbox app** installed and signed in to the account that owns the save, and an internet connection. |
| No Man's Sky save editing | **Built in** to the Save Editor tab. Optional **NMSE** editor view can detect, launch and exchange saves with an installed NMSE copy. No NMSE, MBINCompiler install or other third-party editor is needed for the built-in editor. |
| Schedule I save editing | **Built in** to the Save Editor tab for local PC saves (`SaveGame_1` to `SaveGame_5`) and any Schedule I JSON file. No third-party editor is needed. |
| Corvette ship files | **Built in** to the Save Editor **Starships** section for `.nmscorv`, `.nmsship`, `.so` and Objects JSON files. The Tazmd Corvette Optimizer app is not bundled. |

## Install and start

### Option A - Installer (after you build it on Windows)

1. Run `Output\XCSE_v24.0.6_Setup.exe` (an identical copy is also written as `Output\XCSE-Setup.exe`).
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
> `Output\XCSE_v24.0.6_Setup.exe`. See [Windows EXE and installer](#windows-exe-and-installer)
> and [TESTING_REPORT.md](TESTING_REPORT.md).

## Dashboard

The window header shows the custom glitch emblem with a short animated glitch effect, the
version badge **VERSION 24.0.6**, the cloud status badge and the publisher/copyright line.
The left sidebar has six pages with custom icons and hover states:

**Dashboard · Save Library · Save Editor · Xbox Cloud Sync · Save Tools · Settlement Recovery**

The Dashboard shows five live status cards (local saves, verified backups, cloud backend,
built-in save editor, settlement records), quick actions and an **activity log**. Messages written to the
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

## Built-in Save Editor

The **Save Editor** page is a full graphical No Man's Sky save editor with a raw JSON
fallback. It opens Xbox cloud data files, `.hg` saves and JSON files directly. The save
decoder and encoder are built in: **no NMSE or other third-party editor is required**.
An optional **NMSE** editor view is described below.

### Supported input and output formats

- Xbox `HGSAVEV2` frames (LZ4 compressed), including the trailing NUL frame.
- No Man's Sky LZ4 streams (`0xE5A1EDFE` 16-byte block headers, 512 KiB chunks).
- Raw LZ4 blocks and plain JSON save payloads (Latin-1 or UTF-8, optional trailing NUL).
- Ordinary UTF-8 JSON files.

**SAVE** writes the edited save back in the same format and encoding. **SAVE AS…** uses the
file name to choose the format: a name such as `data`, `*-data` (downloaded editable save
files), `*.hg`, `*.dat` or `*.sav` writes an NMS LZ4 stream; `*.json` writes readable JSON.
When **SAVE AS…** replaces an existing file, XCSE keeps that file's detected container
format. The built-in key map (`data/nms_mapping.json`,
from MBINCompiler mapping data, LGPL-3.0) resolves obfuscated three-character game keys to
readable names such as `Units` and `PlayerStateData`. Unknown fields are always kept.

### Graphical view

Click **GRAPHICAL** to work with forms instead of raw text:

- **Save sections** in the left list: Save overview, Player, Starships, Multi-tools,
  Settlements, Frigates, Exocraft, Companions, Inventories and All values. Only sections
  found in the open save are shown.
- **Save overview** edits readable save details such as version, save name, play time and
  game mode.
- **Player** edits currencies and player values. Units, Nanites and Quicksilver are shown
  as unsigned values (0 to 4,294,967,295) and stored the way the game stores them.
- **Starships, Multi-tools, Settlements, Frigates, Exocraft, Companions** show a record
  selector and the fields of the selected record.
- **Inventories** show an inventory selector, a slot selector with item names and amounts,
  and the fields of the inventory and selected slot.
- **All values** is a full tree of every field in the save. Type in **SEARCH ALL VALUES**
  to find fields by readable name, game key, value or JSON Pointer. Select a field to edit
  its value, rename an object key, add a child to an object or array, delete a field, or
  open it in raw JSON. Object and array contents can be edited in raw JSON.
- **APPLY CHANGES** applies the form edits to the editor workspace. It does not write the
  file. The field types are checked first; invalid values are refused. **UNDO** and **REDO**
  step through graphical changes. Click **SAVE** to write the file.

### Tazmd NMS Corvette Optimizer ship files

The **Starships** graphical section includes **EXPORT SHIP FILE…** and **IMPORT SHIP
FILE…** for the files used by TAZmd's public **Tazmd NMS Corvette Optimizer** (version
2.1.1). XCSE handles these formats natively in Python; it does not bundle, redistribute or
start the Windows Optimizer app.

- Select a ship slot in **Starships**, then click **EXPORT SHIP FILE…**.
  - `.nmscorv` writes one JSON file with `Ship`, `Base` (the Corvette build `Objects`),
    `CharacterCustomisationData` and `UsesLegacyColours`.
  - `.nmsship` writes a ZIP package with `objects.json`, `so.json` and `ccd.json`.
  - `.so` writes ship ownership only.
  - `.nmscorv` and `.nmsship` need a matching `PlayerShipBase` Corvette build (`UserData`
    equals the ship slot index) and refuse other ships. `.so` works for any ship slot with
    a ShipOwnership record.
  - Export uses the Optimizer readable field names (`ObjectID`, `Position`, `Resource`,
    `Inventory`, `FA8` and so on). An existing target is backed up next to the export
    file before it is replaced atomically. An export with the same data as the existing
    target is not rewritten.
- Click **IMPORT SHIP FILE…** to read a `.nmscorv`, `.nmsship`, `.so` or Objects JSON file
  (`.json`/`.txt` with an objects array or a full base) into the selected ship slot.
  - `.nmscorv` and `.nmsship` replace the Corvette build `Objects` and the ShipOwnership
    record; `.so` replaces ship ownership only and keeps the current ship name; an
    objects array replaces the build objects only.
  - The import preserves the target base `UserData`, `BaseType`, position and other base
    fields, and keeps the selected slot index. A name of `Default` uses the file name stem.
  - Imports stay in the editor as unsaved changes: review them, use **UNDO** to cancel,
    or click **SAVE** to write the save file with the normal timestamped backup.
- Both key styles are handled: raw game keys and readable MBINCompiler keys in the open
  save are converted to Optimizer names on export and back again on import. Unknown
  fields are kept. Ship files are limited to 256 MB; malformed JSON, missing ZIP entries,
  non-object array items and missing Corvette bases are refused with a clear error.

> **Not validated with the Windows Optimizer or in game:** the file layout and key maps
> were taken from the public Optimizer 2.1.1 release and checked with synthetic saves and
> files. Real Optimizer files and a real Corvette save were not available to test in this
> environment. Keep backups and test on a disposable save first.

### Raw JSON view

Click **RAW JSON** for the full document text with line numbers, syntax highlighting,
changed-line highlighting, search matches and the current match.

- **OPEN SAVE** loads a save or JSON file; **RELOAD** reloads it from disk.
- **VALIDATE** checks strict JSON: duplicate keys and `NaN`/`Infinity` are rejected, with
  line and column. The status bar shows valid/invalid state while you type.
- **FORMAT** pretty-prints with 2-space indentation. **COMPACT** removes whitespace.
- **Tree view** shows the parsed document as a key/index/value/type table (limited to
  4000 rows).
- **Find / Replace** supports **Regex** and **Match case**; **FIND NEXT** and **REPLACE ALL**
  are available. `Ctrl+F` focuses the Find box and `Ctrl+S` saves.
- **UNDO / REDO** use the text widget history in raw view (`Ctrl+Z` / `Ctrl+Y`).
- **COMPARE…** shows a unified text diff between the editor content and another JSON file.

### Saving, validation and safety

- **SAVE** validates first and refuses invalid JSON. It makes a timestamped `.bak` copy of
  the existing file under `<backup folder>\editor-backups\` (never overwriting an earlier
  backup), writes atomically (temporary file in the same folder + replace), reads the file
  back, decodes it again and compares the JSON with the editor content. If anything fails,
  the original file is restored.
- Exact float text (for example `0.30000000000000004`) and key order are preserved.
- An unchanged file is not rewritten. The status bar shows whether the file has unsaved
  changes.
- **SAVE AS…** can write a new save, or a readable `.json` copy for use with **Save Tools**
  and **Settlement Recovery**.

> **Not yet validated in game:** the built-in codec was checked against synthetic saves and
> the LZ4 format, not against a real No Man's Sky save loaded in the game. Keep a backup and
> test on a disposable save before uploading to Xbox cloud.

### Schedule I save support

Schedule I saves are plain UTF-8 JSON files. On Windows the game keeps up to five slots per
account in `%USERPROFILE%\AppData\LocalLow\TVGS\Schedule I\Saves\<account>\SaveGame_1` to
`SaveGame_5` (older saves can place the `SaveGame_N` folder directly under `Saves`).

- Click **OPEN SCHEDULE I SAVE…** in the **Save Tools** tab (or **OPEN SAVE** in the Save
  Editor and choose any Schedule I JSON file). XCSE finds local slots, shows the organisation
  name, game version, modified time and JSON file count for each slot, and lets you choose a
  `SaveGame_N` folder manually with **BROWSE FOR FOLDER…**.
- Choose a file to edit: `Money.json`, `Rank.json`, `Time.json`, `Game.json`,
  `Players/Player_0/Inventory.json`, `Players/Player_0/Player.json`, `Metadata.json` or any
  other JSON file in the slot.
- **Graphical forms** cover:
  - **Money**: `OnlineBalance` (bank balance), `Networth`, `LifetimeEarnings`,
    `WeeklyDepositSum`;
  - **Rank and XP**: `Rank`, `Tier`, `XP`, `TotalXP` and optional `CurrentRank`;
  - **Time and play time**: `TimeOfDay` (HHMM), `ElapsedDays`, `Playtime` (seconds);
  - **Game and organisation**: `OrganisationName`, `Seed`, `Settings.ConsoleEnabled`;
  - **Save metadata**: `CreationDate`, `LastPlayedDate`, `CreationVersion`,
    `LastSaveVersion`, `PlayTutorial`;
  - **Player cash**: `CashBalance` of the first `CashData` item in
    `Players/Player_0/Inventory.json`. The item can be an object or JSON text inside a string;
    XCSE edits it in place and keeps item order and other fields;
  - **All values** and **RAW JSON** are available for every Schedule I file, including
    arrays and other data types.
- A Schedule I file is detected automatically when opened with **OPEN SAVE**. Unknown fields
  stay in the file. **SAVE** uses the same strict JSON validation, timestamped backup, atomic
  write, read-back check and rollback as other JSON saves.

**Xbox cloud preset:** Schedule I is built into the game list of **Xbox Cloud Sync** with
Title ID `2096160122` (`0x7cf0dd7a`) and package family name
`TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p` (Steam app ID `3164500`). The public SCID is
not known, so XCSE reads it from Xbox Title Hub at download time and checks that it ends in
`7cf0dd7a`. If Title Hub does not return a SCID, download stops with a clear message. Cloud
save containers are not the same layout as local `SaveGame_N` folders; cloud download and
upload for Schedule I are **unverified** and use the same experimental guarded path.

> **Not yet validated in game:** Schedule I forms were checked against public Schedule I
> save files and automated tests only. They were not tested with a save loaded in Schedule I
> on Xbox or PC. Keep a backup and test on a disposable save before writing to a real save.

### NMSE editor view (optional)

Click **NMSE** in the Save Editor toolbar (or **NMSE EDITOR** on the Dashboard or **OPEN NMSE
EDITOR** in Save Tools) to use NMSE, an external No Man's Sky save editor, next to the
built-in editor. XCSE does not bundle NMSE.

- **DETECT NMSE** searches common Windows folders for an NMSE executable. **LOCATE NMSE
  EXECUTABLE…** lets you choose it manually. **LAUNCH NMSE** starts the configured copy.
  **GET NMSE** opens the official releases page.
- **CHOOSE DOWNLOAD…** selects an Xbox cloud download folder. **1. EXPORT TO NMSE** copies
  every editable save file to `<download>\nmse` and opens that folder. Open it in NMSE, edit
  the save and save it there.
- **2. COMPARE ORIGINAL VS MODIFIED** shows changed, missing and invalid files. **3. IMPORT
  EDITED SAVES** refuses missing files or malformed JSON, makes a timestamped backup in
  `<download>\nmse-backups`, writes changed files atomically, reads them back and rolls back
  on failure. Unmodified files are not rewritten.
- **Xbox Cloud Sync** has **EXPORT TO NMSE** and **IMPORT FROM NMSE** buttons for the same
  workflow.
- NMSE is a separate AGPL-3.0 project by vectorcmdr and contributors. XCSE only detects,
  configures and launches an installed copy and exchanges files with it. The real NMSE
  program was not available in the build environment; verify this workflow on Windows.

> **Not yet validated with real NMSE:** the NMSE editor view was checked by compilation and
> static tests only. Test export, launch, compare and import with an installed NMSE copy
> before uploading to Xbox cloud.

## Xbox Cloud Sync (experimental)

The **Xbox Cloud Sync** page uses the Xbox app's own signed-in account through a native
broker (`nms_cloud/windows/*.ps1`). XCSE never asks for a password and never bypasses Xbox
authentication, the cloud lock or conflict protection.

> **Read this first:** download and upload are **experimental**. Tested against a simulating
> server only in this release. A real-account upload is not confirmed. Close No Man's Sky
> and let it finish syncing before any cloud action.

### Workflow

1. **Pick a game.** *No Man's Sky* is built in (Title ID `964706972`, SCID
   `29070100-b936-489a-bce8-b9af3980429c`). **Schedule I** is also built in (Title ID
   `2096160122`, PFN `TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p`); its SCID is read from
   Xbox Title Hub at download. **ADD GAME…** lists games from your Xbox title history; IDs
   are validated (decimal Title ID, UUID SCID, package family name `Name_PublisherId`).
   The package family name (PFN) for No Man's Sky is read from Title Hub or the installed
   package at run time.
2. **1. DOWNLOAD** shows the signed-in gamertag and asks for confirmation. It downloads all
   cloud containers into `<backup folder>\xbox-cloud\downloads\<date and time>\` with:
   - `backup_manifest.json` + raw container files (immutable, SHA-256 recorded),
   - `editable/` (the files you may edit).
3. **2. OPEN IN SAVE EDITOR** lists the editable save files in a download that the built-in
   decoder can read. Choose one to open it in the **Save Editor** tab with its graphical
   sections and raw JSON view. Edit it and click **SAVE**; the edited file is written back
   to `editable/` with a backup. For other games, edit files in the download's `editable`
   folder directly.
   To use **NMSE** as the editor instead, click **EXPORT TO NMSE** below the workflow (or open
   **Save Editor → NMSE**). XCSE copies the download to `<download>\nmse`; edit and save in
   NMSE, then use **IMPORT FROM NMSE**. Import validates JSON and makes a verified backup
   first.
4. **3. UPLOAD** previews every changed file (name, size, SHA-256), then asks for explicit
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

## Save Tools

The **Save Tools** page contains the built-in save utilities. No separate editor is
needed for the built-in mode.

- **OPEN SAVE IN EDITOR** and **OPEN DOWNLOAD IN EDITOR** open a save file, or one editable
  save from a cloud download, in the Save Editor tab.
- **OPEN SCHEDULE I SAVE…** finds local Schedule I PC saves (`SaveGame_1` to `SaveGame_5`)
  or lets you browse for a `SaveGame_N` folder, then opens a chosen JSON file in the Save
  Editor tab.
- **OPEN NMSE EDITOR** opens the optional NMSE editor view in the Save Editor tab.
- **INSPECT SAVE FILE** decodes a save file read-only and shows its container format,
  encoding, file size, SHA-256, active player state, currencies, record and inventory
  counts. It changes nothing.
- **OPEN DOWNLOADS** opens the cloud downloads folder.
- **VALIDATE JSON** checks every `.json` file in a chosen folder for strict JSON problems
  (invalid syntax, duplicate keys). It changes nothing.
- **SCAN DECODED SAVE FOLDER** runs a read-only diagnostic scan (strict JSON problems,
  duplicate keys, file hashes, counts of likely save data areas such as settlements, bases,
  ships, inventory, technology, missions, economy, discoveries, companions and
  multiplayer-related keys). **SAVE DIAGNOSTICS REPORT** exports the last scan.

After editing a save, test the result in game before you upload with **Xbox Cloud Sync →
3. UPLOAD**. XCSE does not invent save structures or game fields.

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

The Settlement Recovery page works on **decoded JSON files**. To make one, open your
downloaded save in **Save Editor** and use **SAVE AS…** with a `.json` name. After a repair,
open the repaired JSON in **Save Editor**, use **SAVE AS…** to write it back to your
downloaded save file (use the same file name as the downloaded file), then load the save in
game and check the settlement before uploading anything to Xbox cloud. Always test on a copy
first.

## Security, logging and privacy

- **No credential logging.** `app_logging.py` removes `Authorization`/`Bearer` values,
  signatures, cookies, lock tokens, `token=`/`key=` values, JWT-like strings, long opaque
  strings and `xuid(...)` identifiers before writing. Log file:
  `%LOCALAPPDATA%\XboxSaveEditor\logs\xcse.log` (rotating, 3 files x 1 MB).
- **Atomic writes** (temporary file in the same folder + `os.replace`) for settings,
  backups, Save Editor saves and settlement repair.
- **Path traversal protection:** relative paths are resolved and must stay inside their
  allowed folder; backup manifests are checked for dangerous paths (absolute, `..`, drive
  letters, null bytes) before a restore reads anything.
- **Backup verification:** SHA-256 and size of every listed file, missing/extra files, and
  manifest structure. Incomplete or corrupt backups are shown with a reason and refused for
  restore.
- **Interrupted operations:** restore and upload keep journals; the Save Library recovers
  interrupted restores at startup.
- **Confirmations:** restore, cloud download/upload, settlement repair and settlement
  backup restore all ask first. No destructive action runs silently. The Save Editor makes
  a timestamped backup before every write and refuses invalid JSON.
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
| Save Editor backup | `<backup folder>\editor-backups\<file name>.<date>_<time>.bak` |
| Settlement repair backup | next to the edited JSON: `<file>.xcse-settlement-backup-<date>_<time>` |

## Windows EXE and installer

Build on **Windows 10/11 x64** with Python 3.10+ (with Tcl/Tk) and
[Inno Setup 6](https://jrsoftware.org/isinfo.php). Detailed steps: [WINDOWS_BUILD_README.md](WINDOWS_BUILD_README.md).

```bat
build_exe.bat                 :: PyInstaller → dist\XCSE\XCSE.exe (one-folder app)
build_windows_installer.bat   :: PyInstaller + Inno Setup → Output\XCSE_v24.0.6_Setup.exe
```

- Entry point: `run_xcse.py` (absolute imports; the frozen app starts here). Do not use
  `xbox_save_editor\__main__.py` as the PyInstaller entry script: package-relative imports
  fail in the frozen app.
- Spec: `XCSE.spec` (hidden imports for all `xbox_save_editor.nms_cloud` modules plus
  `save_editor` and `json_editor`, data files for the PowerShell broker scripts, GPL license,
  `data\nms_mapping.json`, `data\NOTICE.txt`, `data\LICENSE-LGPL-3.0.txt`, icon, logo and
  title metadata; windowed mode; `assets\xcse.ico`; `version_info.txt`).
- Installer: `installer\XCSE.iss` (x64, Windows 10+, license page, desktop shortcut task,
  Start menu shortcuts, uninstaller with display icon; bundles `dist\XCSE\*` plus
  `README.md`, `CHANGELOG.md`, `TESTING_REPORT.md`, the GPL-3.0 license text and the
  MBINCompiler mapping notices in `docs\`).
- Outputs: `dist\XCSE\XCSE.exe` and `Output\XCSE_v24.0.6_Setup.exe` (the batch also copies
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
| Built-in save decoder/encoder: LZ4 blocks, HGSAVEV2, NMS LZ4 stream, raw LZ4, plain/JSON | Automated tests passed with synthetic saves and round-trips for every format, including a 600 KB multi-chunk payload and Latin-1 text. LZ4 was cross-checked against the `lz4` Python package during development; the released code uses only its own pure-Python LZ4 implementation. **No real game save was available to decode here.** |
| Schedule I local discovery and JSON forms | Automated tests passed with temporary `SaveGame_N` folders and synthetic Schedule I JSON files (Money, Rank, Time, Game, Metadata, player inventory cash in string and object form, other data types, save with backup). Layout and field names were checked against public Schedule I save files. **Not tested with a real save in game and not tested with Xbox cloud Schedule I containers.** |
| Tazmd Corvette Optimizer ship files | Automated tests passed with synthetic saves and Optimizer files built from the public 2.1.1 format. The Windows Optimizer app, a real Corvette ship file and the GUI ship buttons were **not** tested here. |
| Save Editor: graphical sections, currency handling, All values tree, raw JSON, strict validation, duplicate keys, formatting, find/replace, diff, save with backup and rollback | Automated tests passed for the editor model, node operations, section discovery, currency conversion and save/read-back for all five formats. The Tkinter window itself was **not** opened in this environment (Tkinter and a display were not available); it was checked by compilation, imports and static option tests. |
| Cloud download / upload | Tested only against a simulated in-memory server (conflict, lock, before/after backup, read-back, restore). **Not tested against live Xbox services.** |
| Save Tools: inspect save, validate JSON, diagnostics scan | Automated tests passed with synthetic files. |
| Settlement diagnostics and repair | Automated tests passed with synthetic saves that follow the MBINCompiler structure. **No actual decoded save from a game was available.** The in-game cause of the message is not documented. |
| Windows `XCSE.exe` and `XCSE_v24.0.6_Setup.exe` | **Not built in this environment** (Linux, no Windows toolchain, no Wine or Inno Setup). Build them on Windows with the scripts above. |
| Visual appearance of the GUI | Not viewed (no display/Tkinter here). The interface code passes compilation and import checks; review the look on Windows. |

## Project layout

```
xbox_save_editor/            application (GUI, core, Save Editor model, JSON editor, cloud status, logging)
  save_editor.py             graphical save model: sections, fields, tree operations, backup save
  schedule_one.py            Schedule I save support: local slot discovery, detection, forms, summary
  corvette_optimizer.py      Tazmd Corvette Optimizer ship file export/import (.nmscorv, .nmsship, .so)
  nms_cloud/                 Xbox cloud backend (adapted from Save Garage), codec, diagnostics, settlements
    save_codec.py            pure-Python LZ4, HGSAVEV2 / NMS LZ4 / raw LZ4 / plain / JSON decoder and encoder
    settlements.py           settlement inspection, preview, guarded repair, backup compare/restore
    nmse.py                  NMSE editor integration: executable detection, export, compare, validated import
  data/                      nms_mapping.json (MBINCompiler mapping data) + NOTICE + LGPL-3.0 license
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
- **MBINCompiler** mapping data (`mapping.json`, version 7.15.2-pre1) is bundled as
  `xbox_save_editor/data/nms_mapping.json` under **LGPL-3.0** to show readable No Man's Sky
  field names. See `xbox_save_editor/data/NOTICE.txt` and `LICENSE-LGPL-3.0.txt`. MBINCompiler
  type definitions were also used as a reference for settlement field names. No game
  binaries or save files are included.
- **Tazmd NMS Corvette Optimizer** by TAZmd is a separate project. XCSE reads and writes
  its `.nmscorv`, `.nmsship` and `.so` ship files natively and does not bundle,
  redistribute or launch the Optimizer app. Key maps and file layout follow the public
  2.1.1 release.
- **NMSE** (No Man's Sky Save Editor) by vectorcmdr and contributors is a separate AGPL-3.0
  project. It is **optional and not bundled or redistributed** by XCSE. The built-in Save
  Editor uses XCSE's own decoder, encoder and interface. The optional NMSE editor view can
  detect, configure and launch an installed NMSE copy and exchange saves with it. Earlier
  settlement and ownership notes were checked against NMSE source code (see
  `TESTING_REPORT.md`).
- The XCSE emblem (`assets/xcse.ico`, `assets/xcse_logo.png`, and the Tkinter canvas logo) is
  an original glitch-style design. It is not the Microsoft Xbox logo and implies no
  endorsement by Microsoft or Hello Games. "Xbox", "Xbox Cloud Save Editor" usage and
  "No Man's Sky" are used descriptively; all trademarks belong to their owners.

## Version 24.0.6

This release adds **Tazmd NMS Corvette Optimizer** ship file export and import to the
built-in Save Editor. In **Starships**, **EXPORT SHIP FILE…** writes `.nmscorv`, `.nmsship`
and `.so` files and **IMPORT SHIP FILE…** reads those files plus Objects JSON. Imports
preserve the target base `UserData`, `BaseType`, position and other base fields, and stay
in the editor as unsaved changes until **SAVE**. XCSE does not bundle or launch the
Optimizer app.

Version 24.0.5 added built-in **Schedule I** support to the Save Editor (local
`SaveGame_1` to `SaveGame_5` discovery, Money, Rank, Time, Game, Metadata and player-cash
forms, All values and RAW JSON) and a built-in Schedule I preset for Xbox Cloud Sync whose
SCID is read from Xbox Title Hub at download.

Version 24.0.3 added **NMSE** as an optional external editor inside the Save Editor tab.
The built-in graphical editor, raw JSON view and save codec from 24.0.2 are unchanged, and
XCSE still does not bundle or redistribute NMSE.

Version, product name, publisher and copyright are the same in the window title, header
badge, About dialog, `xbox_save_editor/__init__.py`, `pyproject.toml`, `version_info.txt`,
`installer/XCSE.iss`, `XCSE.spec`, the build scripts, `README.md`, `CHANGELOG.md` and
`TESTING_REPORT.md` — checked by `tests/test_release_metadata.py`.

See [CHANGELOG.md](CHANGELOG.md) for the full 24.0.6 change list.

---

© 2026 Dagger Development Team · XCSE - Xbox Cloud Save Editor · Version 24.0.6
