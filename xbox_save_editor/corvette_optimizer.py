"""Tazmd NMS Corvette Optimizer ship file support for the XCSE Save Editor.

This module exchanges ships between a decoded No Man's Sky save and the files
used by TAZmd's public "Tazmd NMS Corvette Optimizer" release (version 2.1.1):

* ``.nmscorv`` - one JSON file with ``Ship`` (ship ownership), ``Base``
  (the Corvette build and its ``Objects``), ``CharacterCustomisationData``
  and ``UsesLegacyColours``.
* ``.nmsship`` - a ZIP package with ``objects.json``, ``so.json`` and
  ``ccd.json``.
* ``.so`` - ship ownership only (Inventory, class, technology, no objects).
* Structure only ``.json``/``.txt`` files (an objects array or a full base).

The key maps below are the maps used by the Optimizer, so exported files use
the same readable field names and import accepts the same files.  Nothing in
this module writes to the save file: imports return an updated document and the
existing Save Editor save path makes the verified backup and write.
"""
from __future__ import annotations

import copy
import datetime
import io
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from . import save_editor as se
from .json_editor import JsonValidationError

MAX_SHIP_FILE_BYTES = 256 * 1024 * 1024
CORVETTE_EXTENSIONS = (".nmscorv", ".nmsship", ".so")
CORVETTE_BASE_TYPE = "PlayerShipBase"
SHIP_BASE_TYPES = ("PlayerShipBase", "UITempShipBase")

CHARACTER_CUSTOMISATION_DATA = {
    "SelectedPreset": "^",
    "CustomData": {
        "DescriptorGroups": [],
        "PaletteID": "^",
        "Colours": [],
        "TextureOptions": [],
        "BoneScales": [],
        "Scale": 1.0,
    },
}


class CorvetteError(ValueError):
    """A ship file cannot be read, exported or imported safely."""


# --------------------------------------------------------------------------- #
# Optimizer key maps (TAZmd NMS Corvette Optimizer 2.1.1)
# --------------------------------------------------------------------------- #

_MAPPER_PAIRS = (
    ("wMC", "Position"), ("b1:", "Timestamp"), ("b@r", "TimeStamp"),
    ("3?K", "Owner"), ("NKm", "Name"), ("i4g", "IsReported"),
    ("oZw", "GalacticAddress"), ("tww", "IsFeatured"), ("aNu", "At"),
    ("wJ0", "Up"), ("r<7", "ObjectID"), ("CVX", "UserData"),
    ("wx7", "LastUpdateTimestamp"), ("oHw", "Forward"), ("D9@", "ScreenshotAt"),
    ("rIR", "ScreenshotPos"), ("@ZJ", "Objects"),
    ("7ND", "DifficultyPresetType"), ("E7u", "DifficultyPreset"),
    ("?<y", "PersistentBaseDifficultyFlags"), ("6nS", "Difficulty"),
    ("cI>", "BaseAutoPowerSetting"), ("6Ts", "AutoPowerSetting"),
    ("DPp", "PersistentBaseTypes"), ("peI", "BaseType"), ("h4X", "BaseVersion"),
    ("pwt", "PresetGameMode"), ("idA", "GameMode"), ("BpT", "OriginalBaseVersion"),
    ("J=S", "LastEditedById"), ("vyN", "LastEditedByUsername"),
    ("C0j", "PlatformToken"), ("F?0", "PersistentPlayerBases"),
    ("6f=", "PlayerStateData"), ("B2h", "RID"), ("f5Q", "LID"), ("K7E", "UID"),
    ("D6b", "PTK"), ("3I1", "TS"), ("V?:", "USN"), ("@Cs", "ShipOwnership"),
    ("vxi", "PlayerFreighterName"), ("vLc", "BaseContext"),
    ("yhJ", "UniverseAddress"), ("dZj", "VoxelX"), ("IyE", "VoxelY"),
    ("uXE", "VoxelZ"), ("vby", "SolarSystemIndex"), ("jsv", "PlanetIndex"),
    ("rnc", "SpawnStateData"), ("mEH", "PlayerPositionInSystem"),
    ("jk4", "LastKnownPlayerState"), ("l2U", "PlayerTransformAt"),
    ("aHM", "PlanetPositions"), ("Iis", "RealityIndex"), ("sHl", "Message"),
    ("n:R", "SaveSummary"),
)

_MAPPER_SO_PAIRS = (
    ("NTx", "Resource"), ("93M", "Filename"), ("@EL", "Seed"), ("@ui", "Seed"),
    ("<d2", "ProceduralTexture"), ("bnT", "Samplers"), ("QlJ", "AltId"),
    (";l5", "Inventory"), ("gan", "Inventory_Cargo"), ("PMT", "Inventory_TechOnly"),
    ("pMa", "InventoryLayout"), ("CA4", "InventoryLayout_Cargo"),
    ("9T@", "InventoryLayout_Tech"), ("9;o", "Level"), (":No", "Slots"),
    ("hl?", "ValidSlotIndices"), ("B@N", "Class"), ("1o6", "InventoryClass"),
    ("WA4", "StackSizeGroup"), ("rri", "InventoryStackSizeGroup"),
    ("@bB", "BaseStatValues"), ("QL1", "BaseStatID"), (">MX", "Value"),
    ("MMm", "SpecialSlots"), ("=Tb", "Width"), ("N9>", "Height"), ("iF:", "IsCool"),
    ("NKm", "Name"), ("F2P", "Version"), ("2c0", "NumSlotsFromTech"),
    ("Vn8", "Type"), ("elv", "InventoryType"), ("QA1", "InventorySpecialSlotType"),
    ("b2n", "Id"), ("1o9", "Amount"), ("F9q", "MaxAmount"),
    ("eVk", "DamageFactor"), ("b76", "FullyInstalled"), ("5tH", "AddedAutomatically"),
    ("3ZH", "Index"), (">Qh", "X"), ("XJ>", "Y"), ("YTa", "Location"),
    (">fW", "Location"), ("l?l", "Direction"), ("Ps4", "Position"),
    ("wMC", "Position"), ("8nH", "Direction"), ("FAc", "Forward"), ("FA8", "FA8"),
    ("GuI", "IsPrimary"), ("yhJ", "Stats"), ("Iis", "Level"),
    ("oZw", "StatValues"), ("dZj", "Damage"), ("IyE", "Shield"),
    ("uXE", "Hyperdrive"), ("vby", "Agility"), ("jsv", "Technology"),
    ("sHl", "Message"),
)


def _reverse_map(pairs) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, name in pairs:
        result.setdefault(name, key)
    return result


MAPPER = dict(_MAPPER_PAIRS)
MAPPER_REVERSE = _reverse_map(_MAPPER_PAIRS)
MAPPER_SO = dict(_MAPPER_SO_PAIRS)
MAPPER_SO_REVERSE = _reverse_map(_MAPPER_SO_PAIRS)
_MAPPER_RAW_ONLY = {key for key, name in _MAPPER_PAIRS if key != name}
_MAPPER_SO_RAW_ONLY = {key for key, name in _MAPPER_SO_PAIRS if key != name}


def _map_tree(value: Any, table: dict[str, str]) -> Any:
    """Map object keys with *table*, recursively; unknown keys stay unchanged."""
    if isinstance(value, dict):
        return {table.get(key, key): _map_tree(child, table) for key, child in value.items()}
    if isinstance(value, list):
        return [_map_tree(child, table) for child in value]
    return value


def _has_raw_keys(value: Any, raw_only: set[str]) -> bool:
    """True when a value contains known raw game keys (not readable keys)."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in raw_only or _has_raw_keys(child, raw_only):
                return True
        return False
    if isinstance(value, list):
        return any(_has_raw_keys(child, raw_only) for child in value)
    return False


def map_to_optimizer(value: Any) -> Any:
    """Return a deep copy of a base/object tree with Optimizer readable names."""
    return _map_tree(copy.deepcopy(value), MAPPER)


def map_to_raw(value: Any) -> Any:
    """Return a deep copy of a mapped base/object tree with raw game keys."""
    return _map_tree(copy.deepcopy(value), MAPPER_REVERSE)


def map_ship_to_optimizer(value: Any) -> Any:
    """Return a deep copy of a ship ownership tree with Optimizer readable names."""
    return _map_tree(copy.deepcopy(value), MAPPER_SO)


def map_ship_to_raw(value: Any) -> Any:
    """Return a deep copy of a mapped ship ownership tree with raw game keys."""
    return _map_tree(copy.deepcopy(value), MAPPER_SO_REVERSE)


def safe_file_name(name: Any, fallback: str = "Corvette") -> str:
    """Make a ship name safe for a Windows/Linux file name."""
    text = "".join("_" if ch in '\\/:*?"<>|' or ord(ch) < 32 else ch for ch in str(name or ""))
    text = text.strip().strip(".")[:80]
    return text or fallback


# --------------------------------------------------------------------------- #
# Finding ships in a decoded No Man's Sky save
# --------------------------------------------------------------------------- #

def _base_type(mapping: se.KeyMap, base: Any) -> str:
    if not isinstance(base, dict):
        return ""
    value = se.get_named(mapping, base, "BaseType", None)
    if isinstance(value, dict):
        value = se.get_named(mapping, value, "PersistentBaseTypes", None)
    return str(value).strip() if isinstance(value, str) else ""


def _user_data(mapping: se.KeyMap, base: Any) -> int | None:
    if not isinstance(base, dict):
        return None
    value = se.get_named(mapping, base, "UserData", None)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            try:
                return int(text)
            except ValueError:
                return None
    return None


def _find_base_for_slot(mapping: se.KeyMap, bases: Any, slot_index: int):
    """Return ``(base_index, base, base_type)`` for a ship slot, or (None, None, "")."""
    if not isinstance(bases, list):
        return None, None, ""
    fallback = None
    for index, base in enumerate(bases):
        if not isinstance(base, dict):
            continue
        base_type = _base_type(mapping, base)
        if base_type not in SHIP_BASE_TYPES:
            continue
        if _user_data(mapping, base) != slot_index:
            continue
        if base_type == CORVETTE_BASE_TYPE:
            return index, base, base_type
        if fallback is None:
            fallback = (index, base, base_type)
    return fallback if fallback is not None else (None, None, "")


def _record_name(mapping: se.KeyMap, record: Any) -> str:
    if not isinstance(record, dict):
        return ""
    for name in ("Name", "CustomName", "ShipName", "Nickname", "PlayerFreighterName"):
        value = se.get_named(mapping, record, name, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    # Mapped Optimizer data always has "Name"; raw game data has "NKm".
    for key in ("Name", "NKm"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _slot_name(mapping: se.KeyMap, ship: Any, base: Any) -> str:
    return _record_name(mapping, ship) or _record_name(mapping, base)


def _objects_list(mapping: se.KeyMap, base: Any) -> list:
    if not isinstance(base, dict):
        return []
    key = se.resolve_key(mapping, base, "Objects")
    value = base.get(key) if key is not None else None
    return value if isinstance(value, list) else []


def _locate_context(root: Any, mapping: se.KeyMap) -> dict:
    if not isinstance(root, dict):
        raise CorvetteError("The open document is not a No Man's Sky save JSON object.")
    player_ptr, player = se.find_active_player(root, mapping)
    if not player:
        raise CorvetteError("No active No Man's Sky player state (PlayerStateData) was found in this save.")
    ships_key = se.resolve_key(mapping, player, "ShipOwnership")
    ships = player.get(ships_key) if ships_key is not None else None
    if not isinstance(ships, list):
        raise CorvetteError("This save has no ShipOwnership list.")
    bases_key = se.resolve_key(mapping, player, "PersistentPlayerBases")
    bases = player.get(bases_key) if bases_key is not None else None
    if not isinstance(bases, list):
        bases, bases_key = None, None
    return {
        "player_ptr": player_ptr,
        "player": player,
        "ships_key": ships_key,
        "ships": ships,
        "ships_ptr": se.join_pointer(player_ptr, ships_key),
        "bases_key": bases_key,
        "bases": bases,
        "bases_ptr": se.join_pointer(player_ptr, bases_key) if bases_key is not None else None,
    }


def _check_slot_index(ship_index: Any, slot_count: int) -> None:
    if isinstance(ship_index, bool) or not isinstance(ship_index, int):
        raise CorvetteError("A ship slot number is required.")
    if ship_index < 0 or ship_index >= slot_count:
        raise CorvetteError(
            f"Ship slot {ship_index + 1} is out of range. This save has {slot_count} ship slot(s)."
        )


def ship_slots(root: Any, mapping: se.KeyMap | None = None) -> list[dict]:
    """Return the ShipOwnership slots with their linked Corvette base details."""
    mapping = mapping or se.default_key_map()
    try:
        context = _locate_context(root, mapping)
    except CorvetteError:
        return []
    slots: list[dict] = []
    for index, ship in enumerate(context["ships"]):
        ship_obj = ship if isinstance(ship, dict) else {}
        has_ship = bool(ship_obj)
        base_index, base, base_type = _find_base_for_slot(mapping, context["bases"], index)
        base_name = _record_name(mapping, base)
        ship_name = _record_name(mapping, ship_obj)
        name = ship_name or base_name
        object_count = len(_objects_list(mapping, base)) if base is not None else 0
        has_base = base is not None
        has_corvette_base = base_type == CORVETTE_BASE_TYPE
        pointer = se.join_pointer(context["ships_ptr"], index)
        base_pointer = (se.join_pointer(context["bases_ptr"], base_index)
                        if base_index is not None and context["bases_ptr"] else None)
        label_name = name or "(unnamed)"
        if not has_ship and not has_base:
            label = f"#{index + 1}: (empty slot)"
        elif has_corvette_base:
            label = f"#{index + 1}: {label_name} (Corvette build, {object_count} object(s))"
        elif has_base and base_type:
            label = f"#{index + 1}: {label_name} ({base_type} build, {object_count} object(s))"
        elif has_ship:
            label = f"#{index + 1}: {label_name} (no Corvette build)"
        else:
            label = f"#{index + 1}: {label_name}"
        slots.append({
            "index": index,
            "label": label,
            "name": name,
            "ship_name": ship_name,
            "base_name": base_name,
            "pointer": pointer,
            "base_index": base_index,
            "base_pointer": base_pointer,
            "base_type": base_type,
            "has_ship": has_ship,
            "has_base": has_base,
            "has_corvette_base": has_corvette_base,
            "object_count": object_count,
        })
    return slots


# --------------------------------------------------------------------------- #
# Building export files
# --------------------------------------------------------------------------- #

def _json_text(value: Any, *, indent: int | None = 2) -> str:
    try:
        return se.dump_document(value, indent=indent) + "\n"
    except JsonValidationError as exc:
        raise CorvetteError("Cannot write ship JSON: " + str(exc)) from exc


def _build_corvette_document(mapping: se.KeyMap, ship: dict, base: dict, name: str) -> dict:
    mapped_ship = _map_tree(copy.deepcopy(ship), MAPPER_SO)
    if "FA8" in mapped_ship:
        mapped_ship["VehicleCargo"] = mapped_ship.pop("FA8")
    mapped_ship["Name"] = name
    mapped_base = _map_tree(copy.deepcopy(base), MAPPER)
    mapped_base["Objects"] = _map_tree(copy.deepcopy(_objects_list(mapping, base)), MAPPER)
    mapped_base["UserData"] = 0
    mapped_base["Name"] = name
    return {
        "Ship": mapped_ship,
        "Base": mapped_base,
        "CharacterCustomisationData": copy.deepcopy(CHARACTER_CUSTOMISATION_DATA),
        "UsesLegacyColours": False,
    }


def _zip_package(objects: list, ship: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("objects.json", _json_text(objects, indent=2).encode("utf-8"))
        archive.writestr("so.json", _json_text(ship, indent=2).encode("utf-8"))
        archive.writestr("ccd.json", _json_text(CHARACTER_CUSTOMISATION_DATA, indent=None).encode("utf-8"))
    return buffer.getvalue()


def _backup_export_file(path: Path, backup_root: Path | None = None) -> Path:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    root = Path(backup_root) if backup_root is not None else path.parent
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CorvetteError(f"Cannot create the export backup folder {root}: {exc}") from exc
    candidate = root / f"{path.name}.{stamp}.bak"
    counter = 2
    while candidate.exists():
        candidate = root / f"{path.name}.{stamp}_{counter}.bak"
        counter += 1
    try:
        shutil.copy2(path, candidate)
    except OSError as exc:
        raise CorvetteError(f"Cannot back up the existing export file {path}: {exc}") from exc
    return candidate


def _write_export(path: Path, data: bytes, backup_root: Path | None = None) -> tuple[Path | None, bool]:
    path = Path(path)
    original: bytes | None = None
    if path.exists():
        if not path.is_file():
            raise CorvetteError("The export target is not a file: " + str(path))
        try:
            original = path.read_bytes()
        except OSError as exc:
            raise CorvetteError(f"Cannot read the existing export file {path}: {exc}") from exc
        if original == data:
            return None, False
    backup = _backup_export_file(path, backup_root) if original is not None else None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CorvetteError(f"Cannot create the export folder {path.parent}: {exc}") from exc
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except OSError as exc:
        raise CorvetteError(f"Cannot write the export file {path}: {exc}") from exc
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    try:
        written = path.read_bytes()
    except OSError as exc:
        written = b""
        check_error = exc
    else:
        check_error = None
    if check_error is not None or written != data:
        if original is not None:
            try:
                temp = Path(temp_name)
                temp.write_bytes(original)
                os.replace(temp, path)
            except OSError:
                pass
        else:
            try:
                path.unlink()
            except OSError:
                pass
        raise CorvetteError("Export verification failed: the written file differs from the ship data.")
    return backup, True


def export_ship(root: Any, ship_index: int, path: str | Path, mapping: se.KeyMap | None = None, *,
                backup_root: str | Path | None = None) -> dict:
    """Export one ship slot to a Tazmd Corvette Optimizer file.

    The format comes from the target file name: ``.nmscorv`` (default one-file
    format), ``.nmsship`` (ZIP package) or ``.so`` (ship ownership only).
    `.nmscorv` and `.nmsship` need a matching ``PlayerShipBase`` Corvette build
    for the slot, like the Optimizer.  An existing target is backed up first.
    """
    mapping = mapping or se.default_key_map()
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in CORVETTE_EXTENSIONS:
        raise CorvetteError("Unsupported ship export format. Use .nmscorv, .nmsship or .so.")
    context = _locate_context(root, mapping)
    _check_slot_index(ship_index, len(context["ships"]))
    ship = context["ships"][ship_index]
    if not isinstance(ship, dict) or not ship:
        raise CorvetteError(f"Ship slot {ship_index + 1} has no ShipOwnership record to export.")
    base_index, base, base_type = _find_base_for_slot(mapping, context["bases"], ship_index)
    name = _slot_name(mapping, ship, base)
    object_count = len(_objects_list(mapping, base)) if base is not None else 0

    if suffix == ".so":
        document = _map_tree(copy.deepcopy(ship), MAPPER_SO)
        data = _json_text(document, indent=2).encode("utf-8")
        fmt = "so"
    else:
        if base is None or base_type != CORVETTE_BASE_TYPE:
            raise CorvetteError(
                f"Ship slot {ship_index + 1} has no Corvette build ({CORVETTE_BASE_TYPE}). "
                "Only a Corvette slot can be exported as .nmscorv or .nmsship. Use .so for other ships."
            )
        if suffix == ".nmscorv":
            data = _json_text(_build_corvette_document(mapping, ship, base, name), indent=2).encode("utf-8")
            fmt = "nmscorv"
        else:
            mapped_ship = _map_tree(copy.deepcopy(ship), MAPPER_SO)
            mapped_objects = _map_tree(copy.deepcopy(_objects_list(mapping, base)), MAPPER)
            data = _zip_package(mapped_objects, mapped_ship)
            fmt = "nmsship"
    backup, written = _write_export(target, data, Path(backup_root) if backup_root is not None else None)
    return {
        "path": str(target),
        "format": fmt,
        "bytes": len(data),
        "written": written,
        "unchanged": not written,
        "backup": str(backup) if backup is not None else None,
        "ship_index": ship_index,
        "ship_slot": ship_index + 1,
        "ship_name": name,
        "object_count": object_count,
    }


# --------------------------------------------------------------------------- #
# Reading Optimizer ship files
# --------------------------------------------------------------------------- #

def _decode_utf8(raw: bytes, label: str) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CorvetteError(f"{label} is not valid UTF-8 text.") from exc


def _parse_json_text(text: str, label: str) -> Any:
    try:
        return se.parse_document(text)
    except JsonValidationError as exc:
        raise CorvetteError(f"Invalid JSON in {label}: {exc}") from exc


def _validate_objects(value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise CorvetteError(f"{label} must be a JSON array of objects.")
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise CorvetteError(f"{label} item {index} is not a JSON object.")
    return copy.deepcopy(value)


def _direct_name(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    for key in ("Name", "NKm"):
        text = value.get(key)
        if isinstance(text, str) and text.strip():
            return text.strip()
    return ""


def _extract_objects_document(document: Any, label: str) -> tuple[list, str]:
    if isinstance(document, list):
        return _validate_objects(document, label), ""
    if isinstance(document, dict):
        if "Objects" in document:
            return _validate_objects(document["Objects"], label), _direct_name(document)
        if "ObjectID" in document or "r<7" in document:
            return _validate_objects([document], label), ""
    raise CorvetteError(f"{label} must be a JSON array of objects or an object with an Objects array.")


def _looks_like_ship(document: dict) -> bool:
    strong_keys = {
        "Resource", "NTx", "Inventory", ";l5", "Inventory_Cargo", "gan",
        "Inventory_TechOnly", "PMT", "InventoryLayout", "pMa",
        "InventoryLayout_Cargo", "CA4", "InventoryLayout_Tech", "9T@",
        "Filename", "93M", "Class", "B@N", "Seed", "@EL", "@ui", "FA8",
        "VehicleCargo",
    }
    if any(key in document for key in strong_keys):
        return True
    ship_keys = set(MAPPER_SO) | set(MAPPER_SO.values()) | {"VehicleCargo"}
    if "Name" in document or "NKm" in document:
        return all(key in ship_keys for key in document)
    return False


def _classify_document(document: Any, path: Path | None = None) -> dict:
    source = str(path) if path is not None else ""
    warnings: list[str] = []
    if isinstance(document, list):
        objects = _validate_objects(document, "Ship file")
        return {
            "format": "objects", "ship": None, "ship_raw": False,
            "objects": objects, "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
            "name": "", "base": None, "character_customisation": None,
            "uses_legacy_colours": None, "source_path": source, "warnings": warnings,
        }
    if not isinstance(document, dict):
        raise CorvetteError("Unsupported ship file JSON root. Expected an object or an array.")

    if "Ship" in document or "Base" in document:
        ship = document.get("Ship")
        base = document.get("Base")
        if not isinstance(ship, dict) or not isinstance(base, dict):
            raise CorvetteError("Invalid .nmscorv file: Ship and Base objects are required.")
        if not isinstance(base.get("Objects"), list):
            raise CorvetteError("Invalid .nmscorv file: Base.Objects must be a JSON array.")
        ship = copy.deepcopy(ship)
        if ship.get("VehicleCargo") is not None:
            ship["FA8"] = ship.pop("VehicleCargo")
        objects = _validate_objects(base["Objects"], "Base.Objects")
        return {
            "format": "nmscorv", "ship": ship,
            "ship_raw": _has_raw_keys(ship, _MAPPER_SO_RAW_ONLY),
            "objects": objects,
            "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
            "name": _direct_name(ship) or _direct_name(base),
            "base": copy.deepcopy(base),
            "character_customisation": copy.deepcopy(document.get("CharacterCustomisationData")),
            "uses_legacy_colours": document.get("UsesLegacyColours"),
            "source_path": source, "warnings": warnings,
        }

    base_markers = ("BaseType", "BaseVersion", "OriginalBaseVersion",
                    "PersistentBaseTypes", "peI", "h4X", "BpT")
    if isinstance(document.get("Objects"), list) and any(key in document for key in base_markers):
        objects = _validate_objects(document["Objects"], "Objects")
        return {
            "format": "full_base", "ship": None, "ship_raw": False,
            "objects": objects, "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
            "name": _direct_name(document), "base": copy.deepcopy(document),
            "character_customisation": None, "uses_legacy_colours": None,
            "source_path": source, "warnings": warnings,
        }

    if "ObjectID" in document or "r<7" in document:
        objects = _validate_objects([document], "Ship file")
        return {
            "format": "objects", "ship": None, "ship_raw": False,
            "objects": objects, "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
            "name": "", "base": None, "character_customisation": None,
            "uses_legacy_colours": None, "source_path": source, "warnings": warnings,
        }

    if isinstance(document.get("Objects"), list):
        objects = _validate_objects(document["Objects"], "Objects")
        return {
            "format": "objects", "ship": None, "ship_raw": False,
            "objects": objects, "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
            "name": _direct_name(document), "base": copy.deepcopy(document),
            "character_customisation": None, "uses_legacy_colours": None,
            "source_path": source, "warnings": warnings,
        }

    if _looks_like_ship(document):
        ship = copy.deepcopy(document)
        return {
            "format": "so", "ship": ship,
            "ship_raw": _has_raw_keys(ship, _MAPPER_SO_RAW_ONLY),
            "objects": None, "objects_raw": False,
            "name": _direct_name(ship), "base": None,
            "character_customisation": None, "uses_legacy_colours": None,
            "source_path": source, "warnings": warnings,
        }

    raise CorvetteError(
        "Unsupported ship file. Use a Tazmd Corvette Optimizer .nmscorv file, an .nmsship package, "
        "a .so Ship Ownership file, or an Objects JSON array."
    )


def _load_nmsship_zip(raw: bytes, path: Path | None) -> dict:
    source = str(path) if path is not None else ""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries: dict[str, bytes] = {}
            total = 0
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
                if name not in ("objects.json", "so.json", "ccd.json"):
                    continue
                if name in entries:
                    raise CorvetteError(f"Invalid .nmsship file: duplicate {name} entry.")
                if info.file_size > MAX_SHIP_FILE_BYTES:
                    raise CorvetteError("The .nmsship entry is too large to load safely.")
                total += info.file_size
                if total > MAX_SHIP_FILE_BYTES:
                    raise CorvetteError("The .nmsship package is too large to load safely.")
                try:
                    data = archive.read(info)
                except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
                    raise CorvetteError(f"Cannot read {name} from the .nmsship file: {exc}") from exc
                if len(data) > MAX_SHIP_FILE_BYTES:
                    raise CorvetteError("The .nmsship entry is too large to load safely.")
                entries[name] = data
    except zipfile.BadZipFile as exc:
        raise CorvetteError(f"Cannot read .nmsship file: {exc}") from exc
    if "objects.json" not in entries:
        raise CorvetteError("objects.json not found in .nmsship file.")
    objects_document = _parse_json_text(_decode_utf8(entries["objects.json"], "objects.json"), "objects.json")
    objects, wrapper_name = _extract_objects_document(objects_document, "objects.json")
    ship = None
    ship_raw = False
    ship_name = ""
    if "so.json" in entries:
        so_document = _parse_json_text(_decode_utf8(entries["so.json"], "so.json"), "so.json")
        if not isinstance(so_document, dict):
            raise CorvetteError("so.json in the .nmsship file must be a JSON object.")
        ship = copy.deepcopy(so_document)
        ship_raw = _has_raw_keys(ship, _MAPPER_SO_RAW_ONLY)
        ship_name = _direct_name(ship)
    ccd = None
    if "ccd.json" in entries:
        try:
            ccd_document = _parse_json_text(_decode_utf8(entries["ccd.json"], "ccd.json"), "ccd.json")
            if isinstance(ccd_document, dict):
                ccd = ccd_document
        except CorvetteError:
            ccd = None
    return {
        "format": "nmsship", "ship": ship, "ship_raw": ship_raw,
        "objects": objects,
        "objects_raw": _has_raw_keys(objects, _MAPPER_RAW_ONLY),
        "name": ship_name or wrapper_name, "base": None,
        "character_customisation": ccd, "uses_legacy_colours": None,
        "source_path": source, "warnings": [],
    }


def load_ship_file(path: str | Path) -> dict:
    """Read an Optimizer ship file and return its ship, objects and format."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise CorvetteError(f"Cannot read ship file {path}: {exc}") from exc
    if not raw:
        raise CorvetteError("The ship file is empty.")
    if len(raw) > MAX_SHIP_FILE_BYTES:
        raise CorvetteError("The ship file is larger than the 256 MB safety limit.")
    if zipfile.is_zipfile(io.BytesIO(raw)):
        incoming = _load_nmsship_zip(raw, path)
        incoming["source_path"] = str(path)
        return incoming
    if path.suffix.lower() == ".nmsship":
        raise CorvetteError("Cannot read .nmsship file: it is not a ZIP package.")
    text = _decode_utf8(raw, "Ship file")
    document = _parse_json_text(text, path.name or "ship file")
    incoming = _classify_document(document, path)
    incoming["source_path"] = str(path)
    return incoming


# --------------------------------------------------------------------------- #
# Importing a ship into a save document
# --------------------------------------------------------------------------- #

def _set_name_key(record: dict, name: str, *, raw_style: bool) -> None:
    record["NKm" if raw_style else "Name"] = name


def _is_raw_base(mapping: se.KeyMap, base: dict, raw_ships: bool) -> bool:
    if "@ZJ" in base:
        return True
    if "Objects" in base:
        return False
    if any(key in base for key in ("peI", "CVX", "NKm", "h4X", "BpT", "J=S", "vyN")):
        return True
    return raw_ships


def apply_ship_import(root: Any, ship_index: int, incoming: dict, mapping: se.KeyMap | None = None, *,
                      source_path: str | Path | None = None) -> tuple[Any, dict]:
    """Import parsed ship data into one slot of a save document.

    Returns ``(updated_root, info)``.  The input document is not changed.
    Build objects are only written into a slot that has a matching
    ``PlayerShipBase`` Corvette build.  ``.so`` files replace ship ownership
    only and keep the current ship name.  The target slot's ``UserData``,
    base type, base position and other base fields are preserved.
    """
    mapping = mapping or se.default_key_map()
    if not isinstance(incoming, dict):
        raise CorvetteError("No ship data was loaded.")
    fmt = str(incoming.get("format") or "")
    ship_in = incoming.get("ship")
    objects_in = incoming.get("objects")
    if ship_in is not None:
        if not isinstance(ship_in, dict):
            raise CorvetteError("The ship ownership data in this file is not a JSON object.")
        ship_in = copy.deepcopy(ship_in)
        if ship_in.get("VehicleCargo") is not None:
            ship_in["FA8"] = ship_in.pop("VehicleCargo")
    if objects_in is not None:
        objects_in = _validate_objects(objects_in, "Ship build objects")
    if ship_in is None and objects_in is None:
        raise CorvetteError("The ship file has no ship ownership or build objects to import.")

    updated = copy.deepcopy(root)
    context = _locate_context(updated, mapping)
    _check_slot_index(ship_index, len(context["ships"]))
    ships = context["ships"]
    raw_ships = context["ships_key"] == "@Cs"
    base_index, base, base_type = _find_base_for_slot(mapping, context["bases"], ship_index)
    if objects_in is not None and (base is None or base_type != CORVETTE_BASE_TYPE):
        raise CorvetteError(
            f"Ship slot {ship_index + 1} has no Corvette build ({CORVETTE_BASE_TYPE}) in this save. "
            "Only a Corvette slot can accept .nmscorv/.nmsship build objects. Use a .so Ship Ownership "
            "file to change ship ownership only."
        )

    current_ship = ships[ship_index] if isinstance(ships[ship_index], dict) else {}
    existing_name = _slot_name(mapping, current_ship, base)
    provided = incoming.get("name") or ""
    provided = provided.strip() if isinstance(provided, str) else ""
    if provided.casefold() == "default":
        provided = Path(source_path).stem if source_path is not None else ""
    if fmt == "so":
        final_name = existing_name or provided
        explicit_name = False
    else:
        final_name = provided or existing_name
        explicit_name = bool(provided)

    base_name_updated = False
    objects_replaced = False
    if objects_in is not None:
        base_style_raw = _is_raw_base(mapping, base, raw_ships)
        objects_key = se.resolve_key(mapping, base, "Objects")
        if objects_key is None:
            objects_key = "@ZJ" if base_style_raw else "Objects"
        if objects_key == "@ZJ":
            base_style_raw = True
        elif objects_key == "Objects":
            base_style_raw = False
        source_raw = bool(incoming.get("objects_raw"))
        if base_style_raw:
            target_objects = (copy.deepcopy(objects_in) if source_raw
                              else _map_tree(objects_in, MAPPER_REVERSE))
        else:
            target_objects = (copy.deepcopy(objects_in) if not source_raw
                              else _map_tree(objects_in, MAPPER))
        base[objects_key] = target_objects
        objects_replaced = True
        if explicit_name and final_name:
            _set_name_key(base, final_name, raw_style=base_style_raw)
            base_name_updated = True

    ownership_replaced = False
    if ship_in is not None:
        source_raw = bool(incoming.get("ship_raw"))
        if raw_ships:
            record = (copy.deepcopy(ship_in) if source_raw
                      else _map_tree(ship_in, MAPPER_SO_REVERSE))
            _set_name_key(record, final_name, raw_style=True)
        else:
            record = (copy.deepcopy(ship_in) if not source_raw
                      else _map_tree(ship_in, MAPPER_SO))
            _set_name_key(record, final_name, raw_style=False)
        ships[ship_index] = record
        ownership_replaced = True
    elif explicit_name and final_name:
        current = ships[ship_index]
        if not isinstance(current, dict):
            current = {}
            ships[ship_index] = current
        _set_name_key(current, final_name, raw_style=raw_ships)

    warnings = [str(item) for item in (incoming.get("warnings") or [])]
    if fmt == "so":
        warnings.append("Ship ownership only: build objects were not changed and the ship name was preserved.")
    return updated, {
        "format": fmt or "ship",
        "ship_index": ship_index,
        "ship_slot": ship_index + 1,
        "ship_name": final_name,
        "objects_replaced": objects_replaced,
        "object_count": len(objects_in) if objects_in is not None else None,
        "ownership_replaced": ownership_replaced,
        "base_name_updated": base_name_updated,
        "warnings": warnings,
    }


def import_ship_file(root: Any, ship_index: int, path: str | Path, mapping: se.KeyMap | None = None) -> tuple[Any, dict]:
    """Load *path* and import it into ship slot *ship_index* of *root*."""
    incoming = load_ship_file(path)
    return apply_ship_import(root, ship_index, incoming, mapping, source_path=path)
