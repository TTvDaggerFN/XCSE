"""Save library, backup, verification and restore services for XCSE."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any

from . import APP_VERSION

PKG_ROOT = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "XboxSaveEditor"
SETTINGS = APPDATA / "settings.json"
BACKUP_MANIFEST = "backup_manifest.json"
RAW_DIR = "raw_wgs"
BACKUP_SCHEMA = 2
SUPPORTED_BACKUP_SCHEMAS = (1, 2)
DEFAULT_SETTINGS = {"backup_dir": str(Path.home() / "XboxSaveBackups")}

# Backup-root entries that are not local save backups.
_RESERVED_ROOT_NAMES = {"xbox-cloud", "pre-restore", "journals", "logs"}


class BackupError(ValueError):
    """A backup is missing, incomplete, corrupted or unsafe to use."""


# --------------------------------------------------------------------------- #
# Settings and small helpers
# --------------------------------------------------------------------------- #

def now_local() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


def now_iso() -> str:
    return now_local().isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def folder_size(path: Path) -> int:
    total = 0
    for base, _, names in os.walk(path):
        for name in names:
            try:
                total += (Path(base) / name).stat().st_size
            except OSError:
                pass
    return total


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def safe_child(root: Path, relative: str | Path) -> Path:
    """Resolve *relative* under *root*; refuse absolute paths and traversal."""
    root = Path(root).resolve()
    if not isinstance(relative, (str, Path)):
        raise ValueError("A relative path is required.")
    rel = Path(relative)
    if rel.is_absolute() or str(relative).startswith(("\\", "/")) or "\x00" in str(relative):
        raise ValueError("Absolute paths are not allowed here.")
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root) or candidate == root:
        raise ValueError("Path escapes the allowed folder.")
    return candidate


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write *data* to *path* atomically using a temporary file in the same folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def load_settings() -> dict:
    """Load settings and fill missing or invalid values with safe defaults."""
    data: Any = None
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(key, str):
                settings[key] = value
    backup_dir = settings.get("backup_dir")
    if not isinstance(backup_dir, str) or not backup_dir.strip():
        settings["backup_dir"] = DEFAULT_SETTINGS["backup_dir"]
    return settings


def save_settings(data: dict) -> None:
    if not isinstance(data, dict):
        raise ValueError("Settings must be a JSON object.")
    APPDATA.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    atomic_write_text(SETTINGS, payload)


# --------------------------------------------------------------------------- #
# Local Xbox save discovery
# --------------------------------------------------------------------------- #

def scan_local_saves(search: str | None = None) -> list[dict]:
    """Find local Windows Xbox (WGS) save packages. Read-only.

    *search* limits results to packages whose name or game name contains the
    text (case-insensitive).
    """
    entries: list[dict] = []
    if not PKG_ROOT.is_dir():
        return entries
    try:
        packages = list(PKG_ROOT.iterdir())
    except OSError:
        return entries
    for package in packages:
        try:
            wgs = package / "SystemAppData" / "wgs"
            if not wgs.is_dir():
                continue
            latest = 0
            files = 0
            for base, _, names in os.walk(wgs):
                for name in names:
                    try:
                        latest = max(latest, (Path(base) / name).stat().st_mtime)
                        files += 1
                    except OSError:
                        pass
            if latest:
                entries.append({
                    "package": package.name,
                    "display": package.name.split("_")[0],
                    "wgs": wgs,
                    "size": folder_size(wgs),
                    "modified": datetime.datetime.fromtimestamp(latest),
                    "files": files,
                })
        except OSError:
            continue
    if search and search.strip():
        needle = search.strip().casefold()
        entries = [e for e in entries if needle in e["package"].casefold() or needle in e["display"].casefold()]
    return sorted(entries, key=lambda e: e["modified"], reverse=True)


# --------------------------------------------------------------------------- #
# Backups
# --------------------------------------------------------------------------- #

def _unique_path(root: Path, base: str) -> Path:
    """Return a new folder path under *root*; never return an existing path."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    candidate = root / base
    counter = 2
    while candidate.exists():
        candidate = root / f"{base}_{counter}"
        counter += 1
    return candidate


def _manifest_files(raw: Path) -> list[dict]:
    items = []
    for p in sorted(raw.rglob("*")):
        if p.is_file() and not p.is_symlink():
            items.append({
                "path": p.relative_to(raw).as_posix(),
                "size": p.stat().st_size,
                "sha256": sha256(p),
            })
    return items


def backup_store(source: Path, destination_root: Path, *, note: str = "") -> Path:
    """Create a timestamped, SHA-256 verified backup of a WGS folder.

    A backup is written into a hidden staging folder first and renamed into place
    only after its manifest is written and verified. An existing backup is never
    overwritten: a second backup made in the same second gets a numeric suffix.
    """
    source = Path(source).resolve()
    if not source.is_dir():
        raise BackupError("Selected WGS save folder no longer exists.")
    destination_root = Path(destination_root)
    resolved_root = destination_root.resolve()
    if resolved_root == source or resolved_root.is_relative_to(source) or source.is_relative_to(resolved_root):
        raise BackupError("The backup folder must not be inside the save folder, and must not contain it.")
    destination_root.mkdir(parents=True, exist_ok=True)
    package = source.parent.parent.parent.name or "save"
    target = _unique_path(destination_root, f"{package}_{_stamp()}")
    staging = destination_root / f".xcse-backup-staging-{uuid.uuid4().hex}"
    try:
        staging.mkdir(parents=True, exist_ok=False)
        raw = staging / RAW_DIR
        shutil.copytree(source, raw)
        manifest = {
            "schema": BACKUP_SCHEMA,
            "app_version": APP_VERSION,
            "created": now_iso(),
            "source": str(source),
            "package": package,
            "note": note,
            "files": _manifest_files(raw),
        }
        (staging / BACKUP_MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
        verify_backup(staging)
        os.replace(staging, target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    verify_backup(target)
    return target


def verify_backup(folder: Path) -> int:
    """Verify a backup folder. Returns the verified file count; raises BackupError."""
    folder = Path(folder).resolve()
    manifest_path = folder / BACKUP_MANIFEST
    if not manifest_path.is_file():
        raise BackupError("Backup is incomplete: backup_manifest.json is missing.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"Backup manifest cannot be read: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BackupError("Backup manifest is not a JSON object.")
    if manifest.get("schema") not in SUPPORTED_BACKUP_SCHEMAS:
        raise BackupError("Backup uses an unsupported schema version.")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise BackupError("Backup is incomplete: its manifest lists no files.")
    raw = folder / RAW_DIR
    if not raw.is_dir():
        raise BackupError("Backup is incomplete: the raw_wgs folder is missing.")
    raw_resolved = raw.resolve()
    listed: set[str] = set()
    for item in files:
        if not isinstance(item, dict):
            raise BackupError("Backup manifest contains an invalid entry.")
        rel = item.get("path")
        if not isinstance(rel, str) or not rel:
            raise BackupError("Backup manifest contains an entry with no path.")
        try:
            candidate = safe_child(raw_resolved, rel)
        except ValueError as exc:
            raise BackupError("Backup manifest contains an unsafe path.") from exc
        if candidate in listed:
            raise BackupError("Backup manifest lists the same file twice.")
        listed.add(candidate)
        if not candidate.is_file() or candidate.is_symlink():
            raise BackupError(f"Backup is incomplete: missing file {rel}")
        if candidate.stat().st_size != item.get("size"):
            raise BackupError(f"Backup verification failed (size changed): {rel}")
        if sha256(candidate) != item.get("sha256"):
            raise BackupError(f"Backup verification failed (SHA-256 mismatch): {rel}")
    # Flag unlisted files: a backup must contain exactly what its manifest lists.
    for p in raw_resolved.rglob("*"):
        if p.is_file() and p not in listed:
            raise BackupError(f"Backup contains an unlisted file: {p.relative_to(raw_resolved).as_posix()}")
    return len(files)


def backup_status(folder: Path) -> dict:
    """Return a status record for one backup folder; never raises for bad backups."""
    folder = Path(folder)
    status: dict[str, Any] = {
        "folder": folder,
        "name": folder.name,
        "valid": False,
        "error": "",
        "files": 0,
        "created": "",
        "source": "",
        "size": 0,
    }
    try:
        status["size"] = folder_size(folder)
    except OSError:
        pass
    manifest_path = folder / BACKUP_MANIFEST
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(manifest, dict):
            status["files"] = len(manifest.get("files") or []) if isinstance(manifest.get("files"), list) else 0
            status["created"] = str(manifest.get("created") or "")
            status["source"] = str(manifest.get("source") or "")
    except (OSError, ValueError, UnicodeError):
        pass
    try:
        status["files"] = verify_backup(folder)
        status["valid"] = True
    except BackupError as exc:
        status["error"] = str(exc)
    return status


def list_backups(root: Path) -> list[dict]:
    """List local save backups under *root*, newest first, with verification status."""
    root = Path(root)
    if not root.is_dir():
        return []
    result = []
    try:
        children = list(root.iterdir())
    except OSError:
        return []
    for child in children:
        try:
            if not child.is_dir() or child.is_symlink():
                continue
            if child.name.casefold() in _RESERVED_ROOT_NAMES or child.name.startswith("."):
                continue
            if not ((child / BACKUP_MANIFEST).is_file() or (child / RAW_DIR).is_dir()):
                continue
            record = backup_status(child)
            try:
                record["mtime"] = child.stat().st_mtime
            except OSError:
                record["mtime"] = 0.0
            result.append(record)
        except OSError:
            continue
    result.sort(key=lambda r: (r.get("mtime", 0.0), r["name"]), reverse=True)
    return result


# --------------------------------------------------------------------------- #
# Restore
# --------------------------------------------------------------------------- #

def _is_wgs_destination(path: Path) -> bool:
    parts = [p.casefold() for p in path.parts]
    # Accept .../SystemAppData/wgs (the Xbox PC save layout) on any platform.
    for i in range(len(parts) - 2, -1, -1):
        if parts[i] == "systemappdata" and i + 1 < len(parts) and parts[i + 1] == "wgs":
            return True
    return False


def _verify_tree_against_manifest(folder: Path, files: list[dict]) -> None:
    listed = set()
    for item in files:
        candidate = safe_child(folder, item["path"])
        listed.add(candidate)
        if not candidate.is_file() or candidate.stat().st_size != item["size"] or sha256(candidate) != item["sha256"]:
            raise BackupError(f"Restore staging verification failed: {item['path']}")
    for p in folder.rglob("*"):
        if p.is_file() and p not in listed:
            raise BackupError(f"Restore staging has an unexpected file: {p.name}")


def restore_backup(folder: Path, destination: Path | None = None, *, backup_root: Path | None = None,
                   log=None) -> dict:
    """Restore a verified backup into a WGS save folder.

    Safety rules:
    - the backup is verified before anything is written;
    - the destination must be a ``SystemAppData/wgs`` folder (or the manifest's
      original source, which is checked the same way);
    - the current destination is backed up first (never overwriting a backup);
    - files are staged and verified, then swapped in; the old folder is only
      removed after the swap succeeds;
    - a journal lets a later start recover from an interrupted restore.
    """
    folder = Path(folder).resolve()
    verify_backup(folder)
    manifest = json.loads((folder / BACKUP_MANIFEST).read_text(encoding="utf-8"))
    if destination is None:
        source = manifest.get("source")
        if not isinstance(source, str) or not source:
            raise BackupError("This backup has no recorded source folder. Choose a destination.")
        destination = Path(source)
    destination = Path(destination).resolve()
    if not _is_wgs_destination(destination):
        raise BackupError("Restore destination must be an Xbox SystemAppData\\wgs save folder.")
    if destination == folder or destination.is_relative_to(folder):
        raise BackupError("Restore destination cannot be inside the backup folder.")
    if backup_root is None:
        backup_root = destination.parent.parent.parent.parent
        # Default to the folder that holds the local backup library instead.
        backup_root = folder.parent

    backup_root = Path(backup_root)
    journals = backup_root / "journals"
    journals.mkdir(parents=True, exist_ok=True)

    safety_backup: Path | None = None
    if destination.is_dir() and any(destination.iterdir()):
        safety_backup = backup_store(destination, backup_root / "pre-restore",
                                     note="Automatic safety backup before restore")
        if log:
            log(f"Safety backup of the current save: {safety_backup}")

    staging = destination.parent / f".xcse-restore-staging-{uuid.uuid4().hex}"
    journal_path = journals / f"restore-{_stamp()}-{uuid.uuid4().hex[:8]}.json"
    journal = {
        "schema": 1,
        "created": now_iso(),
        "status": "prepared",
        "backup": str(folder),
        "destination": str(destination),
        "staging": str(staging),
        "old": "",
        "safety_backup": str(safety_backup) if safety_backup else "",
    }

    def write_journal(status: str, **extra) -> None:
        journal["status"] = status
        journal.update(extra)
        try:
            atomic_write_text(journal_path, json.dumps(journal, indent=2) + "\n")
        except OSError:
            pass

    write_journal("prepared")
    try:
        staging.mkdir(parents=True, exist_ok=False)
        shutil.copytree(folder / RAW_DIR, staging / RAW_DIR)
        _verify_tree_against_manifest(staging / RAW_DIR, manifest["files"])
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        try:
            journal_path.unlink()
        except OSError:
            pass
        raise

    old = destination.with_name(destination.name + f".xcse-old-{uuid.uuid4().hex[:8]}")
    moved_old = False
    try:
        write_journal("swapping")
        if destination.exists():
            os.replace(destination, old)
            moved_old = True
            journal["old"] = str(old)
            write_journal("swapping")
        os.replace(staging / RAW_DIR, destination)
        write_journal("restored")
    except Exception as exc:
        # Roll back: put the previous save back if it was moved away.
        try:
            if not destination.exists() and moved_old and old.exists():
                os.replace(old, destination)
            elif destination.exists() and moved_old and old.exists():
                # The new tree arrived but the journal update failed; keep both until checked.
                pass
        except OSError:
            pass
        shutil.rmtree(staging, ignore_errors=True)
        write_journal("failed", error=str(exc))
        raise BackupError(f"Restore failed and the previous save was kept: {exc}") from exc
    else:
        shutil.rmtree(staging, ignore_errors=True)
        if moved_old:
            shutil.rmtree(old, ignore_errors=True)
        try:
            journal_path.unlink()
        except OSError:
            pass
    _verify_tree_against_manifest(destination, manifest["files"])
    return {
        "restored_to": str(destination),
        "backup": str(folder),
        "files": len(manifest["files"]),
        "safety_backup": str(safety_backup) if safety_backup else "",
    }


def recover_interrupted_operations(backup_root: Path) -> list[str]:
    """Roll back or tidy restores that were interrupted. Returns messages."""
    backup_root = Path(backup_root)
    journals = backup_root / "journals"
    messages: list[str] = []
    if not journals.is_dir():
        return messages
    for journal_path in sorted(journals.glob("restore-*.json")):
        try:
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(journal, dict):
            continue
        destination = Path(str(journal.get("destination") or ""))
        old = Path(str(journal.get("old") or ""))
        staging = Path(str(journal.get("staging") or ""))
        status = str(journal.get("status") or "")
        try:
            if status in ("prepared", "swapping"):
                if not destination.exists() and old.is_file() is False and old.exists():
                    os.replace(old, destination)
                    messages.append(f"Restored the previous save after an interrupted restore: {destination}")
                elif destination.exists() and old.exists():
                    # The swap completed; remove the leftover old copy.
                    shutil.rmtree(old, ignore_errors=True)
                    messages.append(f"Removed a leftover folder from a completed restore: {old.name}")
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
            elif status in ("restored", "failed"):
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
            journal_path.unlink()
        except OSError as exc:
            messages.append(f"Could not tidy restore journal {journal_path.name}: {exc}")
    return messages


def export_store_zip(backup_folder: Path, output: Path) -> Path:
    """Export one backup folder to a zip archive."""
    backup_folder = Path(backup_folder).resolve()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(backup_folder.rglob("*")):
            if p.is_file():
                z.write(p, Path(backup_folder.name) / p.relative_to(backup_folder))
    return output
