"""Xbox Connected Storage status, validation and error explanations.

The active cloud implementation lives in :mod:`xbox_save_editor.nms_cloud`. This
module reports which parts are present, validates title metadata, and turns
low-level cloud failures into short user messages. It never starts a sign-in or
sends a request by itself.
"""
from __future__ import annotations

import importlib.util
import json
import os
import platform
import re
import uuid
from pathlib import Path

# From public sources: the Xbox save folder suffix and title ID 0x3980429C.
NMS_SCID = "29070100-b936-489a-bce8-b9af3980429c"
NMS_TITLE_ID = str(int(NMS_SCID[-8:], 16))

ACTIVE_MODULES = (
    "common.py", "discovery.py", "backup.py", "workspaces.py", "storage.py",
    "transport.py", "errors.py", "native_bridge.py", "download.py", "upload.py",
    "uploads.py", "games.py", "nmse.py", "save_codec.py", "settlements.py", "repair.py",
)
REQUIRED_WINDOWS_SCRIPTS = ("launch_xbox_app_broker.ps1", "native_storage_broker.ps1")
REQUIRED_BACKEND = ("storage.py", "errors.py", "workspaces.py")


def _nms_cloud_dir() -> Path:
    return Path(__file__).resolve().parent / "nms_cloud"


def _module_available(filename: str) -> bool:
    name = "xbox_save_editor.nms_cloud." + filename[:-3]
    if name in ("xbox_save_editor.nms_cloud.settlements", "xbox_save_editor.nms_cloud.repair"):
        # Ship as ordinary data modules; also bundled as hidden imports.
        pass
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def inspect_cloud_backend(project_root: Path | str | None = None) -> dict:
    """Report the state of the active Xbox cloud backend.

    Upload is supported by the code but remains experimental: it is only ever
    started by an explicit user action, and only for a verified title/account.
    """
    cloud_dir = _nms_cloud_dir()
    modules_present = [name for name in ACTIVE_MODULES if _module_available(name)]
    modules_missing = [name for name in ACTIVE_MODULES if name not in modules_present]
    scripts_present = [name for name in REQUIRED_WINDOWS_SCRIPTS if (cloud_dir / "windows" / name).is_file()]
    scripts_missing = [name for name in REQUIRED_WINDOWS_SCRIPTS if name not in scripts_present]
    is_windows = os.name == "nt"
    installed = not modules_missing and not scripts_missing
    notes = [
        "Cloud download and upload use the Xbox app's own signed-in account on this PC through a native broker.",
        "Download: experimental. The original project reports a real-account download worked; this build was not tested against live Xbox services.",
        "Upload: experimental. Tested against a simulating server only; a real-account upload is not confirmed. Use a test save and keep a backup.",
        "Conflict protection is active: an upload stops when the cloud save changed after the download, and a lock held by another device is reported.",
        "Before every upload XCSE makes and verifies an independent backup of the cloud saves it is about to replace.",
        "SCID and Title ID are configured; the package family name is read from Title Hub or the installed game at run time.",
        "Built-in game preset: No Man's Sky. Other games can be added with validated Title ID, SCID and package family name.",
    ]
    if not is_windows:
        notes.insert(0, "Xbox cloud features need Windows 10/11 and the Xbox app. They are not available on this operating system.")
    return {
        "active_backend": "xbox_save_editor.nms_cloud",
        "ready": installed,
        "windows_available": is_windows,
        "platform": platform.system() or os.name,
        "modules_present": modules_present,
        "modules_missing": modules_missing,
        "scripts_present": scripts_present,
        "scripts_missing": scripts_missing,
        "direct_download_enabled": installed and is_windows,
        "direct_upload_enabled": installed and is_windows,
        "download_status": "experimental",
        "upload_status": "experimental",
        "upload_conflict_protection": True,
        "metadata_ready": False,
        "scid": NMS_SCID,
        "title_id": NMS_TITLE_ID,
        "notes": notes,
    }


def inspect_supplied_cloud_sources(project_root: Path):
    """Backward-compatible status call used by older GUI code.

    It now reports the active ``nms_cloud`` backend. The historical GTA VI
    reference files under ``cloud_backend_reference`` are not part of the app.
    """
    status = inspect_cloud_backend(project_root)
    refs = Path(project_root) / "cloud_backend_reference" if project_root else None
    present = {p.name for p in refs.iterdir()} if refs and refs.is_dir() else set()
    status["reference_files_present"] = sorted(present)
    status["missing_modules"] = list(status["modules_missing"])
    return status


def validate_title_metadata(metadata: dict) -> tuple[bool, list[str]]:
    """Validate shape only; this cannot establish that IDs belong to No Man's Sky."""
    problems = []
    if not isinstance(metadata, dict):
        return False, ["Metadata must be a JSON object."]
    name = str(metadata.get("name", "")).strip()
    if "no man's sky" not in name.casefold() and "no mans sky" not in name.casefold():
        problems.append("The title name must identify No Man's Sky.")
    title_id = str(metadata.get("title_id", "")).strip()
    if not title_id.isdigit():
        problems.append("A decimal Xbox Title ID is required.")
    try:
        uuid.UUID(str(metadata.get("scid", "")))
    except (ValueError, TypeError, AttributeError):
        problems.append("A valid SCID UUID is required.")
    pfn = str(metadata.get("pfn", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9.\-]+_[A-Za-z0-9]+", pfn):
        problems.append("A valid package family name is required.")
    return not problems, problems


def load_title_metadata(project_root: Path):
    path = Path(project_root) / "title_metadata.json"
    if not path.is_file():
        return None, ["title_metadata.json has not been created."]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"Could not read title_metadata.json: {exc}"]
    ok, problems = validate_title_metadata(data)
    return (data if ok else None), problems


def validate_target(title_id: str, scid: str) -> list[str]:
    """Validate a game's title ID and SCID for No Man's Sky cloud work."""
    problems = []
    if str(title_id) != NMS_TITLE_ID:
        problems.append(f"Title ID must be {NMS_TITLE_ID} for No Man's Sky.")
    try:
        if not str(uuid.UUID(str(scid))).lower().endswith(NMS_SCID[-8:]):
            problems.append("The SCID does not belong to No Man's Sky.")
    except (ValueError, AttributeError, TypeError):
        problems.append("The SCID is not a valid UUID.")
    return problems


_ERROR_TEXT = {
    "xbox_windows_required": ("Windows required", "Xbox cloud features need Windows 10 or 11 with the Xbox app installed and signed in."),
    "xbox_app_missing": ("Xbox app not found", "The Xbox app is not installed for this Windows user. Install it from the Microsoft Store, sign in, and try again."),
    "xbox_helper_failed": ("Xbox helper failed", "The Xbox app helper could not start. Security software or a Windows policy may have blocked Windows PowerShell."),
    "xbox_signed_out": ("Not signed in", "No Xbox account is signed in. Open the Xbox app, sign in with the account that owns the save, and try again."),
    "xbox_gaming_services": ("Gaming Services problem", "Xbox Gaming Services is missing or damaged. Repair it from the Xbox app or reinstall it from the Microsoft Store."),
    "xbox_account_changed": ("Account changed", "The signed-in Xbox account does not match the account used for this download."),
    "xbox_profile_check_failed": ("Profile check failed", "Xbox Live refused the profile check. Check your connection, then try again."),
    "xbox_service_busy": ("Xbox service busy", "Xbox Live is busy right now. Wait a moment and try again."),
    "xbox_broker_timeout": ("Xbox app timeout", "The Xbox app did not finish signing in time. Open it, check your sign-in, and try again."),
    "xbox_broker_failed": ("Xbox broker failed", "The Xbox app helper stopped unexpectedly. Close the Xbox app, open it again, and retry."),
    "xbox_signin_expired": ("Sign-in expired", "The Xbox app could not renew the sign-in. Open the Xbox app and sign in again."),
    "xbox_cloud_locked": ("Cloud save locked", "Xbox cloud storage is locked by another device or by the running game. Close the game everywhere, wait a little, and try again."),
    "xbox_cloud_changed": ("Cloud save changed", "The cloud save changed after your download. Download a fresh copy before editing, then repeat your edit and upload."),
    "xbox_cloud_denied": ("Access denied", "Xbox Live denied access to this cloud save. Check that you are signed in to the account that owns it."),
    "xbox_cloud_not_found": ("Cloud save missing", "Xbox cloud storage has no save for this game and account."),
    "xbox_cloud_timeout": ("No answer from Xbox", "Xbox cloud storage did not answer in time. Check your connection and try again."),
    "xbox_network": ("Network problem", "XCSE could not connect to Xbox cloud storage. Check your internet connection."),
    "xbox_connection_dropped": ("Connection dropped", "The connection to Xbox cloud storage dropped. Try again."),
    "xbox_broker_closed": ("Xbox app link closed", "The link to the Xbox app closed. Keep the Xbox app open and try again."),
    "xbox_save_ambiguous": ("Ambiguous save", "Xbox cloud storage lists more than one container with the same name. XCSE will not guess which one is yours."),
    "xbox_save_not_in_cloud": ("Save missing in cloud", "This save container is no longer in the Xbox cloud. Download a fresh copy from the game."),
    "xbox_no_such_slot": ("Slot not found", "The download does not contain this save container."),
    "xbox_windows_arm": ("Windows on ARM problem", "The Xbox app helper could not load its sign-in library on this ARM PC."),
    "xbox_cloud_failed": ("Xbox cloud error", "The Xbox cloud request failed. See the log for the technical detail."),
}


def describe_error(exc: BaseException) -> dict:
    """Return a user-facing title, message and technical detail for *exc*."""
    from .app_logging import redact

    code = ""
    detail = ""
    try:
        from .nms_cloud import errors as cloud_errors
        code, detail = cloud_errors.classify(exc)
    except Exception:
        detail = str(exc)
    if not code:
        tail = getattr(exc, "code", "")
        if isinstance(tail, str) and tail.startswith("xbox_"):
            code = tail
        detail = detail or str(exc)
    title, message = _ERROR_TEXT.get(code, ("Operation failed", "The operation did not finish. See the detail below."))
    return {"code": code or "error", "title": title, "message": message, "detail": redact(detail)[:1200]}


def sync_checklist():
    return [
        "Close the game on the Xbox and PC before changing local save data.",
        "Create and verify a fresh backup of the current local WGS store.",
        "Only restore data produced by a game-aware Xbox save converter/editor.",
        "Open the Xbox app while online and launch the game.",
        "If Xbox presents a sync-conflict prompt, compare timestamps and choose the intended copy.",
        "Wait for the game to finish loading, then quit normally so its save can sync.",
        "Re-open the game and verify the expected progress before deleting any backup.",
    ]
