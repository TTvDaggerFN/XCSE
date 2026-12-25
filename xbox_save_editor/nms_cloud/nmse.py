"""NMSE hand-off: lay a download out as NMSE reads it, compare edits, and bring them back safely.

NMSE (No Man's Sky Save Editor) is a separate project. XCSE launches an installed
copy and exchanges files through the download's ``nmse`` folder. It does not
bundle or redistribute NMSE.

Import rules:
- every edited file is validated when it looks like JSON; malformed JSON refuses
  the whole import before any file is written;
- a timestamped backup of every changed editable file is created first and
  verified;
- changed files are written atomically (temp file + fsync + replace) and read
  back;
- unmodified files are never rewritten.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from . import workspaces
from .common import ToolError, safe_file

NMS_TITLE_ID = "964706972"
MAX_JSON_BYTES = 128 * 1024 * 1024
EXE_NAMES = ("NMSE.exe", "NMSE.Desktop.exe", "NoMansSkySaveEditor.exe", "NMS Save Editor.exe")


# --------------------------------------------------------------------------- #
# NMSE executable detection
# --------------------------------------------------------------------------- #

def candidate_directories() -> list[Path]:
    """Common install and download folders that may hold NMSE on Windows."""
    home = Path.home()
    env = os.environ
    roots = []
    for raw in (
        env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LOCALAPPDATA"),
        env.get("APPDATA"), str(home / "Desktop"), str(home / "Downloads"),
    ):
        if raw:
            roots.append(Path(raw))
    local = env.get("LOCALAPPDATA")
    if local:
        base = Path(local)
        for name in ("Programs", "Programs/NMSE", "NMSE", "Programs/No Man's Sky Save Editor"):
            roots.append(base / name)
    seen: set[Path] = set()
    result = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved not in seen and root.is_dir():
            seen.add(resolved)
            result.append(root)
    return result


def detect_nmse(extra: list[str] | None = None, *, max_depth: int = 3) -> list[Path]:
    """Find likely NMSE executables in common folders. Read-only; returns unique paths."""
    found: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        try:
            key = str(path.resolve()).casefold()
        except OSError:
            return
        if key not in seen and path.is_file() and path.stat().st_size > 0:
            seen.add(key)
            found.append(path)

    for raw in extra or []:
        if raw:
            add(Path(raw))
    for root in candidate_directories():
        for name in EXE_NAMES:
            add(root / name)
        try:
            for base, dirs, files in os.walk(root):
                depth = len(Path(base).relative_to(root).parts)
                if depth >= max_depth:
                    dirs[:] = []
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in {
                    "node_modules", "__pycache__", "windowsapps", "packages", "microsoft", "temp", "tmp"}]
                for filename in files:
                    if filename.lower().startswith("nmse") and filename.lower().endswith(".exe"):
                        add(Path(base) / filename)
        except OSError:
            continue
    return found


def validate_executable(path: str | Path) -> tuple[bool, str]:
    """Check that a chosen NMSE path looks usable. Returns ``(ok, message)``."""
    p = Path(path)
    if not str(path).strip():
        return False, "No NMSE executable was selected."
    if not p.exists():
        return False, "The selected NMSE executable does not exist."
    if not p.is_file():
        return False, "The selected path is not a file."
    if p.suffix.lower() != ".exe" and os.name == "nt":
        return False, "Choose the NMSE .exe file."
    if p.stat().st_size == 0:
        return False, "The selected file is empty."
    if "nmse" not in p.name.casefold():
        return True, "The file name does not contain 'NMSE'. Make sure this is the NMSE application."
    return True, "NMSE executable looks valid."


# --------------------------------------------------------------------------- #
# Download <-> NMSE folder layout
# --------------------------------------------------------------------------- #

def _layout(folder):
    """[(path under nmse/, path in the download's editable tree)] for every file of every save."""
    workspace, _ = workspaces.load(folder)
    pairs, seen = [], set()
    for container in workspace["containers"]:
        name = container["name"]
        if name.lower().endswith(",savedgame"):
            name = name[:-len(",savedgame")]
        for f in container["files"]:
            relative = workspaces.safe_name(name) + "/" + workspaces.safe_name(f["name"])
            if relative.lower() in seen:
                raise ToolError("Two cloud files would get the same NMSE path: " + relative)
            seen.add(relative.lower())
            pairs.append((relative, f["path"]))
    return pairs


def export(folder):
    """Creates <folder>/nmse. Refuses to overwrite an existing one, which may hold edits."""
    folder = Path(folder).resolve()
    if workspaces.load(folder)[1]["target"]["title_id"] != NMS_TITLE_ID:
        raise ToolError("NMSE only edits No Man's Sky saves.")
    pairs = _layout(folder)
    if not any(relative.endswith("/data") for relative, _ in pairs):
        raise ToolError("This download has no 'data' files, so NMSE cannot open it.")
    out = folder / "nmse"
    if out.exists():
        raise ToolError("This download was already exported. Open its nmse folder, or make a new download.")
    staging = folder / f".nmse-staging-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    try:
        for relative, source in pairs:
            target = safe_file(staging, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(safe_file(folder, source), target)
        os.replace(staging, out)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return out


# --------------------------------------------------------------------------- #
# Validation and comparison
# --------------------------------------------------------------------------- #

class DuplicateKeyError(ValueError):
    pass


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise DuplicateKeyError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def validate_json_text(raw: bytes) -> tuple[bool, str]:
    """Validate UTF-8 JSON bytes. Returns ``(ok, message)``."""
    if len(raw) > MAX_JSON_BYTES:
        return False, "File exceeds the 128 MB JSON validation limit."
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return False, f"Not valid UTF-8 text: {exc}"
    try:
        json.loads(text, object_pairs_hook=_pairs)
    except DuplicateKeyError as exc:
        return False, str(exc)
    except json.JSONDecodeError as exc:
        return False, f"{exc.msg} (line {exc.lineno}, column {exc.colno})"
    except (ValueError, RecursionError) as exc:
        return False, str(exc)
    return True, "Valid JSON"


def looks_like_json(raw: bytes) -> bool:
    """True when a changed file is JSON text (decoded save data usually is)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    stripped = raw.lstrip()
    if not stripped or stripped[:1] not in (b"{", b"["):
        return False
    try:
        stripped.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def compare(folder) -> dict:
    """Compare the nmse folder with the download's editable files. Read-only."""
    folder = Path(folder).resolve()
    pairs = _layout(folder)
    out = folder / "nmse"
    if not out.is_dir():
        raise ToolError("Export this download to NMSE first.")
    files = []
    changed: list[str] = []
    missing: list[str] = []
    invalid: list[dict] = []
    expected_paths = set()
    for relative, destination in pairs:
        nmse_file = safe_file(out, relative)
        target = safe_file(folder, destination)
        expected_paths.add(nmse_file.resolve())
        entry = {"relative": relative, "source": destination, "edited_size": 0, "original_size": 0,
                 "changed": False, "valid_json": None, "error": ""}
        try:
            entry["original_size"] = target.stat().st_size if target.is_file() else 0
        except OSError:
            pass
        if not nmse_file.is_file():
            missing.append(relative)
            entry["error"] = "missing from nmse folder"
            files.append(entry)
            continue
        raw = nmse_file.read_bytes()
        entry["edited_size"] = len(raw)
        original = target.read_bytes() if target.is_file() else b""
        if raw != original:
            entry["changed"] = True
            changed.append(relative)
            if looks_like_json(raw):
                ok, message = validate_json_text(raw)
                entry["valid_json"] = ok
                if not ok:
                    entry["error"] = message
                    invalid.append({"relative": relative, "error": message})
        files.append(entry)
    extras = []
    try:
        for p in sorted(out.rglob("*")):
            if p.is_file() and p.resolve() not in expected_paths:
                extras.append(p.relative_to(out).as_posix())
    except OSError:
        pass
    return {
        "folder": str(folder),
        "nmse_folder": str(out),
        "files": files,
        "changed": changed,
        "missing": missing,
        "invalid_json": invalid,
        "extras": extras[:100],
        "can_import": not missing and not invalid and bool(changed),
    }


def render_compare_text(report: dict) -> str:
    lines = ["XCSE \u2014 NMSE TRANSFER COMPARISON", "=" * 40,
             f"Download: {report['folder']}", f"NMSE folder: {report['nmse_folder']}",
             f"Changed files: {len(report['changed'])}", ""]
    for item in report["files"]:
        if not os.path.exists(report["nmse_folder"]):
            break
        state = "MISSING" if not item["edited_size"] and item["error"] else (
            "INVALID JSON" if item["valid_json"] is False else ("CHANGED" if item["changed"] else "unchanged"))
        lines.append(f"  [{state}] {item['relative']}  ({item['original_size']} -> {item['edited_size']} bytes)")
        if item["error"]:
            lines.append("      ERROR: " + item["error"])
        elif item["valid_json"] is True:
            lines.append("      JSON: valid")
    if report["extras"]:
        lines.append("")
        lines.append("Extra files in the nmse folder (not imported): " + ", ".join(report["extras"][:20]))
    lines += ["", "No files were changed by this comparison."]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #

def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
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


def _backup_dir(folder: Path) -> Path:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    root = folder / "nmse-backups"
    root.mkdir(parents=True, exist_ok=True)
    candidate = root / stamp
    counter = 2
    while candidate.exists():
        candidate = root / f"{stamp}_{counter}"
        counter += 1
    return candidate


def import_edits_detailed(folder) -> dict:
    """Validate and import NMSE edits with a verified backup before writing.

    Returns ``{"changed": [...], "backup": str, "report": compare_report}``.
    Raises ToolError without writing anything when files are missing or a
    changed JSON file is malformed.
    """
    folder = Path(folder).resolve()
    report = compare(folder)
    out = folder / "nmse"
    if report["missing"]:
        raise ToolError("Files are missing from the nmse folder: " + ", ".join(report["missing"][:5]))
    if report["invalid_json"]:
        first = report["invalid_json"][0]
        raise ToolError(f"NMSE edited file '{first['relative']}' is not valid JSON: {first['error']}. "
                        "Nothing was imported. Fix the file in NMSE and save again.")
    if not report["changed"]:
        return {"changed": [], "backup": "", "report": report}

    # Read and verify every source and original before writing anything.
    pending = []
    for item in report["files"]:
        if not item["changed"]:
            continue
        relative = item["relative"]
        source_file = safe_file(out, relative)
        target = safe_file(folder, item["source"])
        raw = source_file.read_bytes()
        if not target.is_file():
            raise ToolError("Editable file is missing: " + item["source"])
        original = target.read_bytes()
        if raw == original:
            continue
        pending.append({"relative": relative, "target": target, "raw": raw,
                        "original": original, "original_sha": _sha(original)})

    # Timestamped backup of the original editable files, verified before writing.
    backup = _backup_dir(folder)
    backup.mkdir(parents=True, exist_ok=False)
    manifest = {"created": datetime.datetime.now().astimezone().isoformat(), "files": []}
    for entry in pending:
        backup_file = safe_file(backup, entry["relative"])
        backup_file.parent.mkdir(parents=True, exist_ok=True)
        backup_file.write_bytes(entry["original"])
        if _sha(backup_file.read_bytes()) != entry["original_sha"]:
            raise ToolError("Import backup verification failed. Nothing was imported.")
        manifest["files"].append({"relative": entry["relative"], "source": str(entry["target"]),
                                  "size": len(entry["original"]), "sha256": entry["original_sha"]})
    (backup / "backup_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Write changed files atomically; roll back on any failure.
    written: list[dict] = []
    try:
        for entry in pending:
            if _sha(entry["target"].read_bytes()) != entry["original_sha"]:
                raise ToolError(f"Editable file changed during import: {entry['relative']}")
            _atomic_write_bytes(entry["target"], entry["raw"])
            written.append(entry)
            if _sha(entry["target"].read_bytes()) != _sha(entry["raw"]):
                raise ToolError(f"Read-back verification failed for {entry['relative']}")
    except Exception as exc:
        rollback_errors = []
        for entry in reversed(written):
            try:
                _atomic_write_bytes(entry["target"], entry["original"])
            except Exception as rollback_exc:  # keep the first error visible
                rollback_errors.append(f"{entry['relative']}: {rollback_exc}")
        note = " All earlier writes were rolled back."
        if rollback_errors:
            note = " Rollback errors: " + "; ".join(rollback_errors) + f". Restore from backup: {backup}"
        raise ToolError(f"{exc}.{note}") from exc

    return {"changed": [entry["relative"] for entry in pending], "backup": str(backup), "report": report}


def import_edits(folder):
    """Copies changed files from <folder>/nmse into the editable tree. Returns their names."""
    return import_edits_detailed(folder)["changed"]
