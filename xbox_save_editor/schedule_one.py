"""Schedule I save support for XCSE.

Schedule I (by TVGS) keeps each save slot as a folder of plain UTF-8 JSON
files written by Unity JsonUtility. Every file carries ``DataType``,
``DataVersion`` and ``GameVersion``. On Windows the game stores up to five
slots per account in::

    %USERPROFILE%\\AppData\\LocalLow\\TVGS\\Schedule I\\Saves\\<account>\\SaveGame_N

XCSE opens those JSON files with the built-in Save Editor. The well-known
money, rank, time, game, metadata and player-cash values get a graphical form;
every other field stays available through All values and RAW JSON. Writes use
``save_editor.save_text_file`` (strict validation, timestamped backup, atomic
write, read-back check and rollback).

Schedule I (Game Preview) is also a built-in Xbox cloud preset. The public
store listing gives the Title ID and package family name. Its SCID is not
public, so the cloud code reads it from Xbox Title Hub at download time.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
from pathlib import Path
from typing import Any

GAME_NAME = "Schedule I"
TITLE_ID = "2096160122"
TITLE_ID_HEX = format(int(TITLE_ID), "08x")       # 7cf0dd7a
SCID = ""                                         # not public; read from Title Hub
SCID_SUFFIX = TITLE_ID_HEX
PFN = "TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p"
STEAM_APP_ID = "3164500"

SLOT_RE = re.compile(r"^SaveGame_[1-5]$", re.IGNORECASE)
ENVELOPE_FIELDS = frozenset({"DataType", "DataVersion", "GameVersion"})

# Data types seen in public Schedule I save files. Unknown types still open in
# the editor; a file inside a SaveGame_N folder is also recognized by its path.
DATA_TYPES = frozenset({
    "MoneyData", "RankData", "TimeData", "GameData", "MetaData", "PlayerData",
    "InventoryData", "ItemData", "CashData", "ClothingData", "DateTimeData",
    "PropertyData", "BusinessData", "DealerData", "CustomerData", "QuestData",
    "ProductManagerData", "WeedData", "CocaineData", "MethData", "ShroomData",
    "WeedProductData", "PlantData", "LawData", "CartelData", "DeliveryData",
    "TrashData", "GraffitiData", "VehicleData", "ShopData", "SewerData",
    "SupplierData", "VariablesData", "WorldStorageData", "ObjectData",
})

TOP_LEVEL_FILES = (
    "Game.json", "Metadata.json", "Money.json", "Rank.json", "Time.json",
    "Variables.json", "Quests.json", "NPCs.json", "Products.json", "Law.json",
    "Cartel.json", "Deliveries.json", "GenericSaveables.json", "Graffiti.json",
    "OwnedVehicles.json", "Sewer.json", "Shops.json", "Trash.json",
    "WorldStorageEntities.json",
)

SECTION_INFO = {
    "money": ("Money", "Bank balance, net worth, lifetime earnings and weekly deposits."),
    "rank": ("Rank and XP", "Rank, tier, XP and total XP."),
    "time": ("Time and play time", "In-game day, time of day and real play time."),
    "game": ("Game and organisation", "Organisation name, seed and game settings."),
    "metadata": ("Save metadata", "Creation date, last played date and versions."),
    "inventory": ("Player cash", "Cash carried by the host player. The bank balance is in Money.json."),
    "player": ("Player", "Player intro flag and other player values."),
    "other": ("Save values", "Scalar values from this Schedule I save file."),
}

SECTION_NOTES = {
    "money": ("Edit the money values, then click APPLY CHANGES. OnlineBalance is the bank balance. "
              "Values are US dollars, stored as floating-point numbers."),
    "rank": "Edit rank, tier or XP, then click APPLY CHANGES. Values are plain numbers.",
    "time": ("Edit in-game time or play time, then click APPLY CHANGES. Playtime is in seconds; "
             "TimeOfDay is the in-game clock in HHMM form."),
    "game": "Edit the organisation name or another value, then click APPLY CHANGES.",
    "metadata": ("Edit the save dates or versions, then click APPLY CHANGES. "
                 "Object fields such as LastPlayedDate are expanded here."),
    "inventory": ("Cash on hand is stored in the first CashData item of Players/Player_0/Inventory.json. "
                  "The game may store each item as JSON text inside a string; XCSE edits that text in place "
                  "and keeps the other fields and item order."),
    "player": "Edit the player values, then click APPLY CHANGES.",
    "other": ("Edit a scalar value, then click APPLY CHANGES. Use All values or RAW JSON for arrays "
              "and deeply nested fields."),
}

FIELD_LABELS = {
    "money": (
        ("OnlineBalance", "Bank balance (OnlineBalance)"),
        ("Networth", "Net worth (Networth)"),
        ("LifetimeEarnings", "Lifetime earnings (LifetimeEarnings)"),
        ("WeeklyDepositSum", "Weekly deposit sum (WeeklyDepositSum)"),
    ),
    "rank": (
        ("Rank", "Rank (Rank)"),
        ("Tier", "Tier (Tier)"),
        ("XP", "XP in current tier (XP)"),
        ("TotalXP", "Total XP (TotalXP)"),
        ("CurrentRank", "Current rank name (CurrentRank)"),
    ),
    "time": (
        ("TimeOfDay", "Time of day, HHMM (TimeOfDay)"),
        ("ElapsedDays", "Elapsed days (ElapsedDays)"),
        ("Playtime", "Play time in seconds (Playtime)"),
    ),
    "game": (
        ("OrganisationName", "Organisation name (OrganisationName)"),
        ("Seed", "Seed (Seed)"),
    ),
    "metadata": (
        ("LastSaveVersion", "Last save version (LastSaveVersion)"),
        ("CreationVersion", "Creation version (CreationVersion)"),
        ("PlayTutorial", "Play tutorial (PlayTutorial)"),
    ),
    "player": (
        ("IntroCompleted", "Intro completed (IntroCompleted)"),
        ("PlayerCode", "Player code (PlayerCode)"),
    ),
}


# --------------------------------------------------------------------------- #
# Local save discovery
# --------------------------------------------------------------------------- #

def save_root() -> Path:
    """Default PC save folder for Schedule I (Steam/Windows layout)."""
    override = os.environ.get("XCSE_SCHEDULE_ONE_SAVE_ROOT", "").strip()
    if override:
        return Path(override)
    home = os.environ.get("USERPROFILE") or str(Path.home())
    return Path(home) / "AppData" / "LocalLow" / "TVGS" / "Schedule I" / "Saves"


def _path_parts(value: Any) -> list[str]:
    return [part for part in re.split(r"[\\/]+", str(value or "")) if part]


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _slot_info(account: str, slot: Path) -> dict:
    game = _read_json(slot / "Game.json")
    organisation = str(game.get("OrganisationName") or "").strip()
    version = str(game.get("GameVersion") or "").strip()
    stamp = 0.0
    for name in ("Metadata.json", "Game.json"):
        try:
            stamp = max(stamp, (slot / name).stat().st_mtime)
        except OSError:
            pass
    if not stamp:
        try:
            stamp = slot.stat().st_mtime
        except OSError:
            stamp = 0.0
    try:
        files = sum(1 for p in slot.rglob("*.json") if p.is_file())
    except OSError:
        files = 0
    try:
        slot_number = int(slot.name.rsplit("_", 1)[-1])
    except ValueError:
        slot_number = 0
    return {
        "account": account,
        "slot": slot_number,
        "name": slot.name,
        "path": slot,
        "organisation": organisation,
        "game_version": version,
        "modified": datetime.datetime.fromtimestamp(stamp),
        "files": files,
    }


def find_local_saves(root: str | Path | None = None) -> list[dict]:
    """Find local Schedule I save slots. Read-only; returns newest first."""
    base = Path(root) if root is not None else save_root()
    try:
        base = base.expanduser()
        if not base.is_dir():
            return []
    except OSError:
        return []
    candidates: list[tuple[str, Path]] = []
    if SLOT_RE.fullmatch(base.name):
        candidates.append((base.parent.name, base))
    else:
        try:
            children = sorted(p for p in base.iterdir() if p.is_dir())
        except OSError:
            return []
        for account in children:
            if SLOT_RE.fullmatch(account.name):
                # Older saves can sit directly under the Saves folder.
                candidates.append(("", account))
                continue
            try:
                slots = sorted(p for p in account.iterdir() if p.is_dir() and SLOT_RE.fullmatch(p.name))
            except OSError:
                continue
            for slot in slots:
                candidates.append((account.name, slot))
    saves: list[dict] = []
    seen: set[str] = set()
    for account, slot in candidates:
        key = str(slot)
        if key in seen:
            continue
        seen.add(key)
        try:
            if not any((slot / name).is_file() for name in ("Game.json", "Money.json", "Metadata.json", "Time.json")):
                continue
        except OSError:
            continue
        saves.append(_slot_info(account, slot))
    saves.sort(key=lambda item: (item["modified"], item["name"]), reverse=True)
    return saves


def describe_slot(info: dict) -> str:
    """One-line label for a Slot record returned by :func:`find_local_saves`."""
    organisation = info.get("organisation") or "(no organisation name)"
    version = info.get("game_version") or "?"
    modified = info.get("modified")
    when = modified.strftime("%Y-%m-%d %H:%M") if isinstance(modified, datetime.datetime) else "-"
    account = f"  [{info['account']}]" if info.get("account") else ""
    return (f"{info.get('name', 'SaveGame')}{account}  -  {organisation}  -  v{version}  -  "
            f"{when}  -  {info.get('files', 0)} JSON file(s)")


def slot_folder(path: str | Path) -> Path | None:
    """Return *path* when it is a Schedule I slot folder, else None."""
    candidate = Path(path)
    if candidate.is_dir() and any((candidate / name).is_file()
                                  for name in ("Game.json", "Money.json", "Time.json", "Metadata.json")):
        return candidate
    return None


def file_choices(slot: str | Path) -> list[dict]:
    """Editable files in one slot, with the main stat files first."""
    slot = Path(slot)
    priority = (
        "Money.json", "Rank.json", "Time.json", "Game.json",
        "Players/Player_0/Inventory.json", "Players/Player_0/Player.json", "Metadata.json",
    )
    choices: list[dict] = []
    seen: set[str] = set()

    def add(relative: str, path: Path) -> None:
        try:
            key = str(path.resolve()).casefold()
        except OSError:
            key = str(path).casefold()
        if path.is_file() and key not in seen:
            seen.add(key)
            choices.append({"label": relative, "path": path})

    for relative in priority:
        add(relative, slot / Path(relative))
    try:
        players = sorted((slot / "Players").glob("*/Inventory.json"))
    except OSError:
        players = []
    for path in players:
        add(path.relative_to(slot).as_posix(), path)
    try:
        top_files = sorted(slot.glob("*.json"), key=lambda p: p.name.casefold())
    except OSError:
        top_files = []
    for path in top_files:
        if path.name.casefold() in {"money.json", "rank.json", "time.json", "game.json", "metadata.json"}:
            continue
        add(path.name, path)
    return choices


# --------------------------------------------------------------------------- #
# Document detection and file kind
# --------------------------------------------------------------------------- #

def detect_document(root: Any, filename: str | Path | None = None) -> bool:
    """True when *root* looks like a Schedule I save JSON document."""
    if not isinstance(root, dict):
        return False
    dtype = str(root.get("DataType") or "")
    envelope = "DataType" in root and ("DataVersion" in root or "GameVersion" in root)
    parts = _path_parts(filename)
    base = parts[-1].casefold() if parts else ""
    in_slot = any(SLOT_RE.fullmatch(part) for part in parts)
    if dtype in DATA_TYPES:
        return True
    if envelope and in_slot:
        return True
    if envelope and base in {"money.json", "rank.json", "time.json", "game.json",
                             "metadata.json", "inventory.json", "player.json"}:
        return True
    if base == "inventory.json" and isinstance(root.get("Items"), list):
        return True
    if isinstance(root.get("Items"), list) and cash_field(root) is not None:
        return True
    if any(key in root for key in ("OnlineBalance", "LifetimeEarnings", "ElapsedDays",
                                   "OrganisationName", "LastPlayedDate")):
        return True
    return False


def file_kind(root: Any, filename: str | Path | None = None) -> str:
    """Return money, rank, time, game, metadata, inventory, player or other."""
    if not isinstance(root, dict):
        return "other"
    dtype = str(root.get("DataType") or "")
    parts = _path_parts(filename)
    base = parts[-1].casefold() if parts else ""
    if dtype == "MoneyData" or base == "money.json":
        return "money"
    if dtype == "RankData" or base == "rank.json":
        return "rank"
    if dtype == "TimeData" or base == "time.json":
        return "time"
    if dtype == "GameData" or base == "game.json":
        return "game"
    if dtype == "MetaData" or base == "metadata.json":
        return "metadata"
    if (dtype == "InventoryData" or base == "inventory.json"
            or (isinstance(root.get("Items"), list) and dtype == "")):
        return "inventory"
    if dtype == "PlayerData" or base == "player.json":
        return "player"
    return "other"


# --------------------------------------------------------------------------- #
# Graphical sections
# --------------------------------------------------------------------------- #

def sections(root: Any, filename: str | Path | None = None) -> list[dict]:
    """Section descriptors for the graphical editor's left list."""
    kind = file_kind(root, filename)
    title, subtitle = SECTION_INFO[kind]
    return [
        {"id": "overview", "title": title, "subtitle": subtitle},
        {"id": "all", "title": "All values",
         "subtitle": "Every field in this file. Edit, add, rename or delete a node."},
    ]


def section_note(kind: str) -> str:
    return SECTION_NOTES.get(kind, SECTION_NOTES["other"])


def _field_spec(root: dict, key: str, label: str) -> dict | None:
    from . import save_editor as se

    if key not in root or isinstance(root[key], (dict, list)) or root[key] is None:
        return None
    spec = se.make_field_spec(root[key], se.join_pointer("", key), key, key)
    if spec is not None:
        spec["label"] = label
    return spec


def _scalar_specs(root: dict, *, skip: set[str] | tuple[str, ...] = (), depth: int = 1,
                  max_fields: int = 120) -> list[dict]:
    """Collect scalar fields up to *depth* object levels, skipping the envelope."""
    from . import save_editor as se

    skip_set = set(skip)
    specs: list[dict] = []

    def walk(node: Any, pointer: str, prefix: str, level: int) -> None:
        if len(specs) >= max_fields or not isinstance(node, dict):
            return
        for key, child in node.items():
            if len(specs) >= max_fields:
                return
            if key in ENVELOPE_FIELDS:
                continue
            if level == 0 and key in skip_set:
                continue
            label = f"{prefix}.{key}" if prefix else key
            child_pointer = se.join_pointer(pointer, key)
            if isinstance(child, dict):
                if level < depth:
                    walk(child, child_pointer, label, level + 1)
            elif isinstance(child, list):
                continue
            else:
                spec = se.make_field_spec(child, child_pointer, key, key)
                if spec is not None:
                    spec["label"] = label
                    specs.append(spec)

    walk(root, "", "", 0)
    return specs


def _embedded_item(entry: Any) -> dict | None:
    """Return one inventory item as a dict, for dict or JSON-string entries."""
    from . import save_editor as se

    if isinstance(entry, dict):
        return entry
    if isinstance(entry, str):
        try:
            value = se.parse_document(entry)
        except Exception:
            return None
        return value if isinstance(value, dict) else None
    return None


def cash_field(root: Any) -> dict | None:
    """Editable CashBalance spec for the first CashData item, or None."""
    from . import save_editor as se

    if not isinstance(root, dict) or not isinstance(root.get("Items"), list):
        return None
    for index, entry in enumerate(root["Items"]):
        item = _embedded_item(entry)
        if not isinstance(item, dict) or item.get("DataType") != "CashData":
            continue
        balance = item.get("CashBalance")
        if isinstance(balance, bool) or not isinstance(balance, (int, float)):
            continue
        spec = se.make_field_spec(balance, se.join_pointer("/Items", index),
                                  "CashBalance", "CashBalance")
        if spec is None:
            continue
        spec["label"] = "Cash on hand (CashBalance)"
        spec["value"] = balance
        spec["embedded_item"] = index
        spec["embedded_field"] = "CashBalance"
        spec["pointer"] = se.join_pointer(se.join_pointer("/Items", index), "CashBalance")
        return spec
    return None


def section_fields(section_id: str, root: Any, filename: str | Path | None = None) -> list[dict]:
    """Field specs for one Schedule I graphical section."""
    if section_id == "all" or not isinstance(root, dict):
        return []
    kind = file_kind(root, filename)
    specs: list[dict] = []
    used: set[str] = set()
    if kind == "inventory":
        cash = cash_field(root)
        if cash is not None:
            specs.append(cash)
    for key, label in FIELD_LABELS.get(kind, ()):
        used.add(key)
        spec = _field_spec(root, key, label)
        if spec is not None:
            specs.append(spec)
    depth = 2 if kind in ("game", "metadata", "player", "other") else 1
    skip = set(used)
    if kind == "inventory":
        skip.add("Items")
    specs.extend(_scalar_specs(root, skip=skip, depth=depth))
    return specs


def apply_fields(root: Any, specs: list[dict], new_values: list[Any]) -> tuple[Any, list[dict]]:
    """Apply graphical edits on a copy of *root*. All values validate first.

    The original document is never changed. Embedded CashData items stored as
    JSON strings are parsed, edited and written back as compact JSON strings.
    Raises ``save_editor.FieldEditError`` for invalid input.
    """
    from . import save_editor as se

    if len(specs) != len(new_values):
        raise se.FieldEditError("The form and its values do not match.")
    updated = copy.deepcopy(root)
    regular_specs: list[dict] = []
    regular_values: list[Any] = []
    embedded: list[tuple[dict, Any]] = []
    for spec, value in zip(specs, new_values):
        if "embedded_item" in spec:
            embedded.append((spec, value))
        else:
            regular_specs.append(spec)
            regular_values.append(value)
    updated, changes = se.apply_field_specs(updated, regular_specs, regular_values)
    for spec, new in embedded:
        label = spec.get("label") or "Cash"
        text = str(new)
        if text == spec.get("display"):
            continue
        kind = spec.get("kind")
        if kind == "int":
            value = se._parse_int(text, label)
        else:
            value = se._parse_float(text, label)
        index = int(spec["embedded_item"])
        field = str(spec["embedded_field"])
        items = updated.get("Items") if isinstance(updated, dict) else None
        if not isinstance(items, list) or not 0 <= index < len(items):
            raise se.FieldEditError("The cash entry is no longer in this inventory.")
        container = items[index]
        if isinstance(container, str):
            try:
                target = se.parse_document(container)
            except se.JsonValidationError as exc:
                raise se.FieldEditError("The cash entry is not valid JSON: " + str(exc)) from exc
            is_string = True
        else:
            target = container
            is_string = False
        if not isinstance(target, dict) or target.get("DataType") != "CashData":
            raise se.FieldEditError("The cash entry changed. Reload the file and try again.")
        target[field] = value
        items[index] = se.dump_document(target, indent=None) if is_string else target
        changes.append({"pointer": spec.get("pointer", "/Items/%d/%s" % (index, field)), "value": value})
    return updated, changes


# --------------------------------------------------------------------------- #
# Summary text for INSPECT SAVE FILE
# --------------------------------------------------------------------------- #

def _shown(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if value.is_integer():
            return f"{int(value):,}"
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return str(value)


def summary_lines(root: Any, filename: str | Path | None = None) -> list[str]:
    """Readable summary lines for one Schedule I save file."""
    if not isinstance(root, dict):
        return []
    kind = file_kind(root, filename)
    lines: list[str] = []
    dtype = root.get("DataType")
    if dtype:
        lines.append("Schedule I data type: " + str(dtype))
    version = root.get("GameVersion")
    if version:
        lines.append("Game version: " + str(version))
    organisation = root.get("OrganisationName")
    if isinstance(organisation, str) and organisation.strip():
        lines.append("Organisation: " + organisation.strip())
    if kind == "money":
        for key, label in (("OnlineBalance", "Bank balance"), ("Networth", "Net worth"),
                           ("LifetimeEarnings", "Lifetime earnings"),
                           ("WeeklyDepositSum", "Weekly deposit sum")):
            if key in root and isinstance(root[key], (int, float)) and not isinstance(root[key], bool):
                lines.append(f"  {label} ({key}): {_shown(root[key])}")
    elif kind == "rank":
        for key in ("Rank", "Tier", "XP", "TotalXP"):
            if key in root and isinstance(root[key], (int, float)) and not isinstance(root[key], bool):
                lines.append(f"  {key}: {_shown(root[key])}")
        if isinstance(root.get("CurrentRank"), str) and root["CurrentRank"].strip():
            lines.append("  Current rank: " + root["CurrentRank"].strip())
    elif kind == "time":
        if "ElapsedDays" in root:
            lines.append(f"  Elapsed days: {_shown(root['ElapsedDays'])}")
        if "Playtime" in root:
            lines.append(f"  Play time: {_shown(root['Playtime'])} second(s)")
        if "TimeOfDay" in root:
            lines.append(f"  Time of day (HHMM): {_shown(root['TimeOfDay'])}")
    elif kind == "inventory":
        cash = cash_field(root)
        if cash is not None:
            lines.append(f"  Cash on hand (CashBalance): {_shown(cash['value'])}")
        if isinstance(root.get("Items"), list):
            lines.append(f"  Inventory item slots: {len(root['Items'])}")
    elif kind == "game":
        if "Seed" in root:
            lines.append(f"  Seed: {_shown(root['Seed'])}")
    elif kind == "player":
        if "IntroCompleted" in root:
            lines.append(f"  Intro completed: {_shown(root['IntroCompleted'])}")
    return lines
