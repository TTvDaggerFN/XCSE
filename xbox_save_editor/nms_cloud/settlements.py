"""Settlement ownership diagnostics and guarded repair for decoded No Man's Sky JSON saves.

Save structure used here was checked against the NMSE source code
(``vectorcmdr/NMSE``: ``Core/SettlementLogic.cs``, ``IO/SaveSlotManager.cs``,
``UI/Panels/MainStatsPanel.cs``) and MBINCompiler (``GcSettlementState.cs``,
``GcDiscoveryOwner.cs``, ``GcPlayerStateData.cs``):

* ``PlayerStateData.SettlementStatesV2`` is an array of settlement records
  (``GcSettlementState``). Each record has ``UniqueId``, ``Name``, ``SeedValue``,
  ``Owner``, ``Stats``, ``BuildingStates`` and other game fields.
* ``Owner`` is a ``GcDiscoveryOwner``: ``LID`` (local id), ``UID`` (online id),
  ``USN`` (user name), ``PTK`` (platform token) and ``TS`` (timestamp).
* ``CommonStateData.UsedDiscoveryOwnersV2`` lists the save owner's own identity
  records. NMSE treats a settlement as the player's when any non-empty
  ``Owner.LID``/``UID``/``USN`` matches one of those identities.
* NMSE's ownership transfer changes ``UID`` and ``PTK``, changes ``LID`` and
  ``USN`` only when the existing value is non-empty, leaves ``TS`` alone, and
  never adds a key that the ``Owner`` object does not already have.

This module follows the same conservative rules. It never deletes settlement
records, never reorders the settlement array, never creates a missing ``Owner``
object, and never edits stats, buildings, missions or inventory. A repair only
updates fields that already exist inside one selected ``Owner`` object, after
an explicit preview and confirmation, with a verified timestamped backup, an
atomic write and a post-repair comparison of the whole document.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_DIFF_ITEMS = 200

TERMS = ("settlement", "overseer", "manager", "management", "ownership", "owned", "colony", "administrat")
ID_TERMS = ("settlementid", "settlement_id", "colonyid", "colony_id", "uniqueid")
OWNER_TERMS = ("settlementowner", "settlement_owner", "ownedsettlement", "owned_settlement",
               "overseer", "manager", "managementposition", "management_position")

SETTLEMENTS_KEY = "settlementstatesv2"
PLAYER_OWNERS_KEY = "useddiscoveryownersv2"
HISTORY_KEY = "settlementhistory"
LOCAL_DATA_KEY = "settlementlocalsavedata"
RING_INDEX_KEY = "settlementstateringbufferindexv2"
OWNER_FIELDS = ("LID", "UID", "USN", "PTK", "TS")
IDENTIFIER_FIELDS = ("LID", "UID", "USN")

SOURCE_NOTE = ("Structure verified against NMSE (SettlementLogic.cs, SaveSlotManager.cs, MainStatsPanel.cs) "
               "and MBINCompiler (GcSettlementState.cs, GcDiscoveryOwner.cs).")


class SettlementError(ValueError):
    """A settlement diagnostic or repair could not be completed safely."""


# --------------------------------------------------------------------------- #
# Generic walk / helpers
# --------------------------------------------------------------------------- #

def _walk(value: Any, path: str = "$", parent_key: str = ""):
    if isinstance(value, dict):
        for key, child in value.items():
            key_s = str(key)
            child_path = f"{path}.{key_s}"
            yield child_path, key_s, child
            yield from _walk(child, child_path, key_s)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            child_path = f"{path}[{i}]"
            yield child_path, parent_key, child
            yield from _walk(child, child_path, parent_key)


def _compact(key: str) -> str:
    return str(key).casefold().replace("-", "").replace("_", "").replace(" ", "")


def _safe_value(value: Any, limit: int = 500) -> str:
    try:
        rendered = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        rendered = repr(value)
    return rendered if len(rendered) <= limit else rendered[:limit] + "\u2026"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return str(value).strip()
    return ""


def _load_file(path: Path) -> tuple[bytes, str, Any]:
    path = Path(path)
    if not path.is_file():
        raise SettlementError("Selected JSON file does not exist.")
    raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise SettlementError("Selected JSON exceeds the diagnostic size limit (128 MB).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SettlementError(f"File is not valid UTF-8 JSON: {exc}") from exc

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise SettlementError(f"Duplicate JSON key {key!r}; fix the JSON before inspection.")
            result[key] = value
        return result

    try:
        data = json.loads(text, object_pairs_hook=pairs)
    except SettlementError:
        raise
    except json.JSONDecodeError as exc:
        raise SettlementError(f"Invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    except (ValueError, RecursionError) as exc:
        raise SettlementError(f"Invalid JSON: {exc}") from exc
    return raw, text, data


def _find_named_lists(data: Any, wanted: str) -> list[tuple[str, list]]:
    """Find arrays whose key matches *wanted* (case/underscore insensitive), at any depth."""
    target = _compact(wanted)
    found = []
    if isinstance(data, dict):
        for key, value in data.items():
            if _compact(str(key)) == target and isinstance(value, list):
                found.append(("$." + str(key), value))
    for node_path, key, value in _walk(data):
        if _compact(key) == target and isinstance(value, list) and isinstance(value, list):
            path = node_path
            if not any(path == existing for existing, _ in found):
                found.append((path, value))
    return found


def _find_settlement_lists(data: Any) -> list[tuple[str, list]]:
    return _find_named_lists(data, SETTLEMENTS_KEY)


def _find_value(data: Any, wanted: str) -> Any:
    target = _compact(wanted)
    if isinstance(data, dict):
        for key, value in data.items():
            if _compact(str(key)) == target:
                return value
    for _path, key, value in _walk(data):
        if _compact(key) == target:
            return value
    return None


# --------------------------------------------------------------------------- #
# Owner identities
# --------------------------------------------------------------------------- #

def normalize_identity(identity: dict) -> dict:
    """Validate and clean an owner identity (LID/UID/USN/PTK/TS)."""
    if not isinstance(identity, dict):
        raise SettlementError("Owner identity must be an object.")
    clean: dict[str, Any] = {}
    limits = {"LID": 256, "UID": 256, "USN": 128, "PTK": 16}
    for key, limit in limits.items():
        if key not in identity or identity.get(key) is None:
            continue
        value = identity.get(key)
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise SettlementError(f"{key} must be text.")
        text = str(value).strip()
        if any(ord(ch) < 32 for ch in text):
            raise SettlementError(f"{key} contains control characters.")
        if len(text) > limit:
            raise SettlementError(f"{key} is too long (limit {limit}).")
        if text:
            clean[key] = text
    if "TS" in identity and identity.get("TS") not in (None, ""):
        ts = identity.get("TS")
        if isinstance(ts, bool) or not isinstance(ts, int) or ts < 0 or ts > 2 ** 63 - 1:
            raise SettlementError("TS must be a non-negative integer timestamp.")
        clean["TS"] = ts
    if not any(clean.get(k) for k in IDENTIFIER_FIELDS):
        raise SettlementError("At least one of LID, UID or USN is required for an owner identity.")
    return clean


def find_player_identities(data: Any) -> list[dict]:
    """Player ownership identities from ``CommonStateData.UsedDiscoveryOwnersV2``."""
    identities: list[dict] = []
    for list_path, records in _find_named_lists(data, PLAYER_OWNERS_KEY):
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            item = {"path": f"{list_path}[{index}]", "index": index}
            for key in ("LID", "UID", "USN", "PTK"):
                value = _text(record.get(key))
                if value:
                    item[key] = value
            if any(item.get(k) for k in IDENTIFIER_FIELDS):
                identities.append(item)
    return identities


def _identity_label(identity: dict) -> str:
    parts = []
    for key in ("USN", "UID", "LID", "PTK"):
        if identity.get(key):
            parts.append(f"{key}={identity[key]}")
    return ", ".join(parts) if parts else "(empty identity)"


def _owner_snapshot(owner: Any) -> dict:
    if not isinstance(owner, dict):
        return {}
    return {k: owner.get(k) for k in OWNER_FIELDS if k in owner}


def _match_identity(owner: dict, identity: dict) -> list[str]:
    matched = []
    for key in IDENTIFIER_FIELDS:
        a, b = _text(owner.get(key)), _text(identity.get(key))
        if a and b and a == b:
            matched.append(key)
    return matched


def evaluate_owner(owner: Any, identities: list[dict]) -> dict:
    """Describe whether an Owner object matches one of the player's identities."""
    result = {"status": "", "matches_player": False, "identity_path": "", "matched_fields": [],
              "matched_paths": [], "blank": False, "notes": []}
    if not isinstance(owner, dict):
        result["status"] = "no_owner_object"
        return result
    identifiers = {k: _text(owner.get(k)) for k in IDENTIFIER_FIELDS}
    if not any(identifiers.values()):
        result["status"] = "blank_owner"
        result["blank"] = True
        return result
    if not identities:
        result["status"] = "unverified_no_player_identity"
        result["notes"].append("The save does not list a player identity in UsedDiscoveryOwnersV2.")
        return result
    hits = []
    for identity in identities:
        matched = _match_identity(owner, identity)
        if matched:
            hits.append((identity, matched))
    if not hits:
        result["status"] = "owner_not_matched"
        result["notes"].append("Owner identifiers do not match any identity in UsedDiscoveryOwnersV2.")
        return result
    result["matches_player"] = True
    result["status"] = "matches_player"
    result["identity_path"] = str(hits[0][0].get("path", ""))
    result["matched_fields"] = hits[0][1]
    result["matched_paths"] = [str(h.get("path", "")) for h, _ in hits]
    # A single identity should explain all non-empty identifiers when possible.
    best = hits[0]
    conflicts = []
    for key in IDENTIFIER_FIELDS:
        owner_value = _text(owner.get(key))
        if not owner_value:
            continue
        identity_value = _text(best[0].get(key))
        if identity_value and identity_value != owner_value:
            other_match = any(_text(h.get(key)) == owner_value for h, _ in hits)
            if not other_match:
                conflicts.append(key)
    if conflicts:
        result["status"] = "mixed_owner_identifiers"
        result["notes"].append("Owner fields match different identities or hold stale values: " + ", ".join(conflicts))
    return result


# --------------------------------------------------------------------------- #
# Settlement discovery
# --------------------------------------------------------------------------- #

def inspect_targets(path: Path) -> dict:
    """Load one decoded file for repair: player identities, settlement records and file hash."""
    path = Path(path).resolve()
    raw, _text_data, data = _load_file(path)
    identities = find_player_identities(data)
    result: list[dict] = []
    for list_path, records in _find_settlement_lists(data):
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            owner = record.get("Owner")
            owner_present = isinstance(owner, dict)
            evaluation = evaluate_owner(owner, identities)
            result.append({
                "file": str(path),
                "list_path": list_path,
                "index": index,
                "path": f"{list_path}[{index}]",
                "name": str(record.get("Name", "") or ""),
                "unique_id": _text(record.get("UniqueId")),
                "seed": _text(record.get("SeedValue")),
                "owner_present": owner_present,
                "owner": _owner_snapshot(owner) if owner_present else None,
                "owner_fields": [k for k in (owner.keys() if isinstance(owner, dict) else [])],
                "owner_blank": evaluation["blank"],
                "match": evaluation,
                "status": evaluation["status"],
            })
    return {"file": str(path), "file_sha256": hashlib.sha256(raw).hexdigest(),
            "identities": identities, "settlements": result}


def settlement_candidates(path: Path) -> list[dict]:
    """Return every SettlementStatesV2 entry with its exact JSON path and owner analysis."""
    return inspect_targets(path)["settlements"]


def _settlement_summary(record: dict, record_path: str, identities: list[dict]) -> dict:
    owner = record.get("Owner")
    evaluation = evaluate_owner(owner, identities)
    return {
        "path": record_path,
        "name": str(record.get("Name", "") or ""),
        "unique_id": _text(record.get("UniqueId")),
        "seed": _text(record.get("SeedValue")),
        "owner_present": isinstance(owner, dict),
        "owner": _owner_snapshot(owner) if isinstance(owner, dict) else {},
        "owner_blank": evaluation["blank"],
        "status": evaluation["status"],
        "matches_player": evaluation["matches_player"],
        "matched_fields": evaluation["matched_fields"],
        "matched_identity": evaluation["identity_path"],
        "notes": evaluation["notes"],
    }


def _diagnose_settlements(data: Any, settlements: list[dict], identities: list[dict]) -> list[dict]:
    """Produce duplicate, conflicting and orphaned reference observations."""
    diagnostics: list[dict] = []

    def add(severity: str, code: str, message: str, **extra) -> None:
        diagnostics.append({"severity": severity, "code": code, "message": message, **extra})

    for item in settlements:
        if item["owner_present"] and item["status"] == "owner_not_matched":
            add("warning", "owner_not_in_player_identities",
                f"Settlement {item['name'] or '(unnamed)'} at {item['path']} has an Owner that matches no identity in UsedDiscoveryOwnersV2.",
                path=item["path"], owner=item["owner"])
        elif item["owner_present"] and item["status"] == "mixed_owner_identifiers":
            add("warning", "mixed_owner_identifiers",
                f"Settlement {item['name'] or '(unnamed)'} at {item['path']} has Owner fields that match different identities.",
                path=item["path"], owner=item["owner"])
        elif item["status"] == "blank_owner":
            add("info", "blank_owner",
                f"Settlement {item['name'] or '(unnamed)'} at {item['path']} has an Owner object with no identifiers. "
                "XCSE treats this as a free or empty slot and does not fill it automatically.",
                path=item["path"])
        elif item["status"] == "no_owner_object" and (item["unique_id"] or item["name"] or item["seed"] not in ("", "0")):
            add("info", "settlement_without_owner",
                f"Settlement {item['name'] or '(unnamed)'} at {item['path']} has no Owner object. "
                "No repair is offered because XCSE will not create undocumented fields.",
                path=item["path"])

    # Duplicate identifiers inside SettlementStatesV2.
    by_unique: dict[str, list[dict]] = defaultdict(list)
    by_seed: dict[str, list[dict]] = defaultdict(list)
    for item in settlements:
        if item["unique_id"]:
            by_unique[item["unique_id"]].append(item)
        if item["seed"] and item["seed"] not in ("0",):
            by_seed[item["seed"]].append(item)
    for value, items in by_unique.items():
        if len(items) > 1:
            add("warning", "duplicate_settlement_unique_id",
                f"UniqueId {value} appears in {len(items)} settlement records.",
                value=value, paths=[i["path"] for i in items])
    for value, items in by_seed.items():
        if len(items) > 1:
            add("info", "repeated_settlement_seed",
                f"SeedValue {value} appears in {len(items)} settlement records. Repeated seeds can be stale "
                "ring-buffer copies, but XCSE does not delete records automatically.",
                value=value, paths=[i["path"] for i in items])

    # Conflicting ownership for records that share an identifier.
    for group_name, groups in (("UniqueId", by_unique), ("SeedValue", by_seed)):
        for value, items in groups.items():
            if len(items) < 2:
                continue
            owners = set()
            for i in items:
                sig = tuple(_text(i["owner"].get(k)) for k in IDENTIFIER_FIELDS) if i["owner_present"] else None
                owners.add(sig)
            if len(owners) > 1 and any(sig is not None for sig in owners):
                add("warning", "conflicting_settlement_ownership",
                    f"Records with {group_name} {value} have different Owner values.",
                    value=value, paths=[i["path"] for i in items],
                    owners=[i["owner"] for i in items if i["owner_present"]])

    # Ring buffer index range.
    ring = _find_value(data, RING_INDEX_KEY)
    settlement_count = len(settlements)
    if isinstance(ring, int) and not isinstance(ring, bool) and settlement_count:
        if ring < 0 or ring >= settlement_count:
            add("info", "ring_buffer_index_out_of_range",
                f"{RING_INDEX_KEY}={ring} is outside the settlement records found (0..{settlement_count - 1}).",
                value=ring, count=settlement_count)

    # Orphaned references: SettlementHistory and SettlementLocalSaveData seeds.
    seeds = {i["seed"] for i in settlements if i["seed"] and i["seed"] not in ("0",)}
    for list_path, records in _find_named_lists(data, HISTORY_KEY):
        for i, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            seed = _text(record.get("SeedValue"))
            if seed and seed not in ("0",) and seed not in seeds:
                add("info", "history_without_settlement",
                    f"SettlementHistory[{i}] references seed {seed}, which has no matching SettlementStatesV2 record.",
                    path=f"{list_path}[{i}]", seed=seed)
    for list_path, records in _find_named_lists(data, LOCAL_DATA_KEY):
        for i, record in enumerate(records):
            if not isinstance(record, dict):
                continue
            seed = _text(record.get("Seed"))
            if seed and seed not in ("0",) and seed not in seeds:
                add("info", "local_data_without_settlement",
                    f"SettlementLocalSaveData[{i}] references seed {seed}, which has no matching SettlementStatesV2 record.",
                    path=f"{list_path}[{i}]", seed=seed)
    return diagnostics


# --------------------------------------------------------------------------- #
# File and folder diagnostics
# --------------------------------------------------------------------------- #

def inspect_file(path: Path) -> dict:
    path = Path(path)
    result = {"file": path.name, "path": str(path), "status": "ok", "sha256": "", "bytes": 0,
              "matches": [], "possible_ids": [], "duplicate_ids": [], "owner_like_fields": [],
              "settlements": [], "player_identities": [], "diagnostics": [],
              "repair_status": "NO_AUTOMATIC_PATCH_AVAILABLE"}
    try:
        raw, text_data, data = _load_file(path)
        result["bytes"] = len(raw)
        result["sha256"] = hashlib.sha256(raw).hexdigest()
        compact_terms = tuple(t.replace("_", "") for t in TERMS)
        ids: dict[str, list[str]] = defaultdict(list)
        for node_path, key, value in _walk(data):
            folded = _compact(key)
            if any(t in folded for t in compact_terms):
                result["matches"].append({"path": node_path, "key": key, "type": type(value).__name__,
                                          "value": _safe_value(value)})
            if any(t in folded for t in OWNER_TERMS):
                result["owner_like_fields"].append({"path": node_path, "key": key, "value": _safe_value(value)})
            if any(t in folded for t in ID_TERMS) and isinstance(value, (str, int)) and not isinstance(value, bool):
                val = _text(value)
                if val and val != "0":
                    ids[val].append(node_path)
                    result["possible_ids"].append({"path": node_path, "key": key, "value": val})
        result["duplicate_ids"] = [{"value": value, "paths": paths} for value, paths in ids.items() if len(paths) > 1]

        identities = find_player_identities(data)
        result["player_identities"] = identities
        settlements: list[dict] = []
        for list_path, records in _find_settlement_lists(data):
            for index, record in enumerate(records):
                if not isinstance(record, dict) or not record:
                    continue
                settlements.append(_settlement_summary(record, f"{list_path}[{index}]", identities))
        result["settlements"] = settlements
        result["diagnostics"] = _diagnose_settlements(data, settlements, identities)
        result["matches"] = result["matches"][:2000]
        result["owner_like_fields"] = result["owner_like_fields"][:500]
        result["possible_ids"] = result["possible_ids"][:500]
        if settlements:
            editable = sum(1 for s in settlements if s["owner_present"])
            result["repair_status"] = "TARGETED_OWNER_REPAIR_AVAILABLE" if editable else "NO_OWNER_OBJECT_TO_REPAIR"
            result["notes"] = ["Field-name matches are clues, not proof of corruption.",
                               SOURCE_NOTE]
        elif result["matches"]:
            result["notes"] = ["No SettlementStatesV2 array was found in this file; other settlement-like keys are listed for reference."]
        else:
            result["notes"] = ["No settlement/overseer/ownership-like keys were found in this decoded JSON file."]
    except SettlementError as exc:
        result["status"] = "invalid"
        result["error"] = str(exc)
    except OSError as exc:
        result["status"] = "invalid"
        result["error"] = str(exc)
    return result


def scan_folder(folder: Path) -> dict:
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise SettlementError("Choose the decoded NMSE folder containing JSON files.")
    files = sorted(p for p in folder.rglob("*.json") if p.is_file() and
                   not any(part.lower() in {".git", "__pycache__", "node_modules"} for part in p.parts))
    if not files:
        raise SettlementError("No decoded .json files found. Export/decode the Xbox save with NMSE first.")
    reports = [inspect_file(p) for p in files]

    # Folder-wide player identities, deduplicated by value.
    identities: list[dict] = []
    seen_identity: set[tuple] = set()
    for report in reports:
        for identity in report.get("player_identities", []):
            sig = tuple(identity.get(k, "") for k in ("LID", "UID", "USN", "PTK"))
            if sig not in seen_identity:
                seen_identity.add(sig)
                item = dict(identity)
                item["file"] = report["file"]
                identities.append(item)
    # Re-evaluate settlements that had no identities in their own file.
    for report in reports:
        file_identities = report.get("player_identities", [])
        if file_identities or not identities:
            continue
        for item in report.get("settlements", []):
            owner = item.get("owner") if item.get("owner_present") else None
            evaluation = evaluate_owner(owner, identities)
            item["status"] = evaluation["status"]
            item["matches_player"] = evaluation["matches_player"]
            item["matched_fields"] = evaluation["matched_fields"]
            item["matched_identity"] = evaluation["identity_path"]
            item["notes"] = evaluation["notes"]

    all_settlements = []
    all_diagnostics = []
    for report in reports:
        for item in report.get("settlements", []):
            entry = dict(item)
            entry["file"] = report["file"]
            entry["file_path"] = report["path"]
            entry["file_sha256"] = report["sha256"]
            all_settlements.append(entry)
        for diag in report.get("diagnostics", []):
            entry = dict(diag)
            entry["file"] = report["file"]
            all_diagnostics.append(entry)

    # Cross-file repeated identifiers and ownership conflicts.
    all_ids: dict[str, list[str]] = defaultdict(list)
    by_unique: dict[str, list[dict]] = defaultdict(list)
    for report in reports:
        for item in report.get("possible_ids", []):
            all_ids[item["value"]].append(f"{report['file']}:{item['path']}")
    for item in all_settlements:
        if item["unique_id"]:
            by_unique[item["unique_id"]].append(item)
    cross_dupes = [{"value": value, "locations": locations} for value, locations in all_ids.items() if len(locations) > 1]
    for value, items in by_unique.items():
        files = {i["file"] for i in items}
        if len(files) > 1:
            all_diagnostics.append({
                "severity": "warning", "code": "duplicate_settlement_unique_id_across_files",
                "message": f"UniqueId {value} appears in {len(items)} settlement records across {len(files)} files.",
                "value": value, "paths": [f"{i['file']}:{i['path']}" for i in items], "file": "(multiple)",
            })

    status_counts = defaultdict(int)
    for item in all_settlements:
        status_counts[item["status"]] += 1
    if all_diagnostics:
        result_status = "attention"
    elif all_settlements:
        result_status = "ok"
    else:
        result_status = "no_settlements_found"

    return {
        "schema": 2,
        "tool": "XCSE Settlement Repair & Recovery",
        "version": "24.0.3",
        "folder": str(folder),
        "files_scanned": len(reports),
        "valid_files": sum(r["status"] == "ok" for r in reports),
        "invalid_files": sum(r["status"] != "ok" for r in reports),
        "total_matches": sum(len(r.get("matches", [])) for r in reports),
        "duplicate_ids_across_files": cross_dupes,
        "player_identities": identities,
        "settlements": all_settlements,
        "settlement_status_counts": dict(status_counts),
        "diagnostics": all_diagnostics,
        "status": result_status,
        "files": reports,
        "source_note": SOURCE_NOTE,
        "repair_policy": {
            "automatic_edits": False,
            "targeted_owner_repair": True,
            "scope": "One existing Owner object in one selected SettlementStatesV2 record.",
            "creates_missing_fields": False,
            "deletes_settlement_records": False,
            "touches_stats_buildings_missions_inventory": False,
            "requires_confirmation": True,
            "backup_before_write": True,
            "atomic_write": True,
            "post_repair_validation": True,
            "reason": "The save format is version-sensitive. Only an existing Owner object may be aligned to a player "
                      "identity from the same save (UsedDiscoveryOwnersV2) or to values the user supplies. XCSE does "
                      "not treat a duplicate ID as proof of corruption and does not delete or invent records.",
            "next_step": "Review the owner status of each settlement. Use Repair selected settlement owner, check the "
                         "before/after preview, confirm, then test the imported save in game before uploading.",
        },
    }


def render_text(report: dict) -> str:
    lines = ["XCSE \u2014 SETTLEMENT REPAIR & RECOVERY", "=" * 44,
             f"Folder: {report['folder']}", f"Files scanned: {report['files_scanned']}",
             f"Valid JSON: {report['valid_files']}", f"Invalid JSON: {report['invalid_files']}",
             f"Settlement-related matches: {report['total_matches']}",
             f"Settlement records: {len(report.get('settlements', []))}",
             f"Player identities found: {len(report.get('player_identities', []))}", ""]
    lines.append("REPAIR SAFETY: NO SAVE VALUES WERE CHANGED BY THIS INSPECTION.")
    lines.append("A repair changes only an existing Owner object, after preview and confirmation, with a backup.")
    lines.append(report.get("source_note", ""))
    lines.append("")
    identities = report.get("player_identities", [])
    if identities:
        lines.append("PLAYER IDENTITIES (UsedDiscoveryOwnersV2)")
        for identity in identities:
            lines.append(f"  {identity.get('file', '')}:{identity.get('path', '')}  {_identity_label(identity)}")
        lines.append("")
    else:
        lines.append("No UsedDiscoveryOwnersV2 identity was found. Ownership matches cannot be verified automatically.")
        lines.append("")
    settlements = report.get("settlements", [])
    if settlements:
        lines.append("SETTLEMENT RECORDS (SettlementStatesV2)")
        for item in settlements:
            owner_text = _identity_label(item.get("owner") or {}) if item.get("owner_present") else "(no Owner object)"
            lines.append(f"  {item['file']}:{item['path']}  name={item.get('name') or '(unnamed)'}  "
                         f"unique_id={item.get('unique_id') or '-'}  seed={item.get('seed') or '-'}")
            lines.append(f"      status={item.get('status')}  owner: {owner_text}")
        lines.append("")
    diagnostics = report.get("diagnostics", [])
    if diagnostics:
        lines.append("DIAGNOSTICS")
        for diag in diagnostics:
            prefix = f"{diag.get('file', '')}: " if diag.get("file") else ""
            lines.append(f"  [{diag.get('severity', 'info').upper()}] {diag.get('code')}: {prefix}{diag.get('message')}")
        lines.append("")
    if report.get("duplicate_ids_across_files"):
        lines.append("REPEATED IDENTIFIERS ACROSS FILES")
        for item in report["duplicate_ids_across_files"]:
            lines.append(f"  {item['value']}: " + "; ".join(item["locations"]))
        lines.append("")
    for file in report["files"]:
        lines.append(f"[{file['status'].upper()}] {file['file']}  SHA256={file['sha256']}")
        if file["status"] != "ok":
            lines.append("  ERROR: " + file.get("error", "Unknown error"))
            continue
        if not file.get("settlements"):
            for item in file["matches"][:40]:
                lines.append(f"  {item['path']}  ({item['type']}) = {item['value']}")
            if len(file["matches"]) > 40:
                lines.append(f"  ... {len(file['matches']) - 40} more matches")
            if not file["matches"]:
                lines.append("  No matching keys found.")
        if file["duplicate_ids"]:
            lines.append("  Repeated IDs within this file:")
            for item in file["duplicate_ids"]:
                lines.append(f"    {item['value']}: " + "; ".join(item["paths"]))
    lines += ["", "NEXT STEP", report["repair_policy"]["next_step"]]
    return "\n".join(lines)


def write_report(report: dict, destination: Path) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    temp = destination.with_name(destination.name + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    os.replace(temp, destination)
    return destination


# --------------------------------------------------------------------------- #
# Repair preview, apply, validation and rollback
# --------------------------------------------------------------------------- #

def _timestamp_name() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _unique_backup_path(path: Path) -> Path:
    stamp = _timestamp_name()
    backup = path.with_name(f"{path.stem}.xcse-settlement-backup-{stamp}{path.suffix or '.json'}")
    counter = 2
    while backup.exists():
        backup = path.with_name(f"{path.stem}.xcse-settlement-backup-{stamp}_{counter}{path.suffix or '.json'}")
        counter += 1
    return backup


def build_owner_patch(existing_owner: dict, identity: dict, *, update_timestamp: int | None = None) -> dict:
    """Compute the minimal change to an existing Owner object.

    Only keys already present in the Owner object are considered. Empty identity
    values never clear an existing value. TS is left unchanged unless an explicit
    timestamp is supplied.
    """
    if not isinstance(existing_owner, dict):
        raise SettlementError("The selected record has no Owner object. XCSE will not invent an unverified save field.")
    clean = normalize_identity(identity)
    if not any(k in existing_owner for k in IDENTIFIER_FIELDS):
        raise SettlementError("The Owner object has no LID, UID or USN field to update. Nothing safe can be changed.")
    updates: dict[str, Any] = {}
    changes: list[dict] = []
    unchanged: list[str] = []
    for key in ("LID", "UID", "USN", "PTK"):
        if key not in existing_owner:
            continue
        new_value = clean.get(key)
        if not new_value:
            unchanged.append(key)
            continue
        old_value = existing_owner.get(key)
        if old_value != new_value:
            updates[key] = new_value
            changes.append({"field": key, "before": old_value, "after": new_value})
    if update_timestamp is not None and "TS" in existing_owner:
        if isinstance(update_timestamp, bool) or not isinstance(update_timestamp, int) or update_timestamp < 0:
            raise SettlementError("The timestamp must be a non-negative integer.")
        old_ts = existing_owner.get("TS")
        if old_ts != update_timestamp:
            updates["TS"] = update_timestamp
            changes.append({"field": "TS", "before": old_ts, "after": update_timestamp})
    return {"updates": updates, "changes": changes, "unchanged": unchanged, "normalized_identity": clean}


def _diff_values(a: Any, b: Any, path: str = "$", out: list | None = None) -> list[dict]:
    if out is None:
        out = []
    if len(out) >= MAX_DIFF_ITEMS:
        return out
    if type(a) is not type(b):
        out.append({"path": path, "before": _safe_value(a, 200), "after": _safe_value(b, 200)})
        return out
    if isinstance(a, dict):
        for key in a.keys() | b.keys():
            if key not in a:
                out.append({"path": f"{path}.{key}", "before": None, "after": _safe_value(b[key], 200)})
            elif key not in b:
                out.append({"path": f"{path}.{key}", "before": _safe_value(a[key], 200), "after": None})
            else:
                _diff_values(a[key], b[key], f"{path}.{key}", out)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append({"path": path, "before": f"[{len(a)} items]", "after": f"[{len(b)} items]"})
        for i in range(min(len(a), len(b))):
            _diff_values(a[i], b[i], f"{path}[{i}]", out)
    elif a != b:
        out.append({"path": path, "before": _safe_value(a, 200), "after": _safe_value(b, 200)})
    return out[:MAX_DIFF_ITEMS]


def repair_preview(path: Path, list_path: str, index: int, identity: dict, *,
                   update_timestamp: int | None = None, expected_sha256: str | None = None,
                   identity_source: str = "manual") -> dict:
    """Build a before/after preview for one existing Owner object. Writes nothing."""
    path = Path(path).resolve()
    raw, _text_data, data = _load_file(path)
    file_sha = hashlib.sha256(raw).hexdigest()
    if expected_sha256 and file_sha != expected_sha256:
        raise SettlementError("The JSON file changed since the inspection. Run the inspection again before repairing.")
    lists = dict(_find_settlement_lists(data))
    records = lists.get(list_path)
    if not isinstance(records, list) or index < 0 or index >= len(records):
        raise SettlementError("The selected settlement list changed. Run the inspection again.")
    record = records[index]
    if not isinstance(record, dict):
        raise SettlementError("Selected settlement record is not an object.")
    owner = record.get("Owner")
    if not isinstance(owner, dict):
        raise SettlementError("This record has no existing Owner object. XCSE will not invent an unverified save-data field. "
                              "No change was made.")
    patch = build_owner_patch(owner, identity, update_timestamp=update_timestamp)
    before = _owner_snapshot(owner)
    after = copy.deepcopy(owner)
    after.update(patch["updates"])
    after_snapshot = _owner_snapshot(after)
    identities = find_player_identities(data)
    old_eval = evaluate_owner(owner, identities)
    new_eval = evaluate_owner(after, identities)
    warnings: list[str] = []
    if identity_source == "manual":
        warnings.append("These owner values were entered manually. They were not read from UsedDiscoveryOwnersV2 in this save.")
    if old_eval["matches_player"]:
        warnings.append("This settlement already matches a player identity in UsedDiscoveryOwnersV2: "
                        + old_eval["identity_path"])
    elif old_eval["status"] == "owner_not_matched":
        warnings.append("The current Owner does not match any identity in UsedDiscoveryOwnersV2. "
                        "This is the stale/conflicting reference case the repair targets.")
    if patch["changes"]:
        warnings.append("Existing owner metadata will be overwritten. A timestamped backup is created first.")
    if not new_eval["matches_player"] and identities:
        warnings.append("After the change, the Owner still will not match any UsedDiscoveryOwnersV2 identity.")
    verifiable = bool(patch["changes"]) and (identity_source != "manual" or new_eval["matches_player"])
    return {
        "file": str(path),
        "file_sha256": file_sha,
        "list_path": list_path,
        "index": index,
        "settlement": str(record.get("Name", "") or "(unnamed settlement)"),
        "unique_id": _text(record.get("UniqueId")),
        "seed": _text(record.get("SeedValue")),
        "path": f"{list_path}[{index}].Owner",
        "before": before,
        "after": after_snapshot,
        "changes": patch["changes"],
        "unchanged": patch["unchanged"],
        "changed": bool(patch["changes"]),
        "owner_status_before": old_eval["status"],
        "owner_status_after": new_eval["status"],
        "matches_player_after": new_eval["matches_player"],
        "verifiable": verifiable,
        "identity_source": identity_source,
        "identity": patch["normalized_identity"],
        "warnings": warnings,
        "diff": [{"path": f"{list_path}[{index}].Owner.{c['field']}", "before": _safe_value(c["before"], 200),
                  "after": _safe_value(c["after"], 200)} for c in patch["changes"]],
    }


def _serialize_like(data: Any, original_text: str) -> str:
    pretty = bool(re.search(r"\n[ \t]+\"", original_text))
    if pretty:
        payload = json.dumps(data, ensure_ascii=False, indent=2)
    else:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if original_text.endswith("\n") and not payload.endswith("\n"):
        payload += "\n"
    return payload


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


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def apply_repair(path: Path, list_path: str, index: int, identity: dict, *,
                 update_timestamp: int | None = None, expected_sha256: str | None = None,
                 confirm_overwrite: bool = False, confirmed: bool = False,
                 identity_source: str = "manual") -> dict:
    """Apply a previewed Owner repair with backup, atomic write and post-validation.

    *confirmed* must be True (the caller obtained the user's explicit consent).
    *confirm_overwrite* must be True when the existing Owner already contains
    identifier values that will be replaced. If post-repair validation fails,
    the original bytes are restored and SettlementError is raised.
    """
    if not confirmed:
        raise SettlementError("Repair needs explicit confirmation. No change was made.")
    path = Path(path).resolve()
    preview = repair_preview(path, list_path, index, identity, update_timestamp=update_timestamp,
                             expected_sha256=expected_sha256, identity_source=identity_source)
    if not preview["changed"]:
        result = dict(preview)
        result.update({"backup": "", "post_validation": {"ok": True, "notes": ["Owner metadata already matches; no write needed."]},
                       "file_sha256_after": preview["file_sha256"]})
        return result
    existing_identifiers = [k for k in IDENTIFIER_FIELDS if _text((preview["before"] or {}).get(k))]
    changed_identifier_fields = [c["field"] for c in preview["changes"] if c["field"] in IDENTIFIER_FIELDS]
    if existing_identifiers and changed_identifier_fields and not confirm_overwrite:
        raise SettlementError("This settlement already has owner data. Explicit overwrite confirmation is required. "
                              "No change was made.")

    original_raw = path.read_bytes()
    original_sha = hashlib.sha256(original_raw).hexdigest()
    if preview["file_sha256"] != original_sha:
        raise SettlementError("The JSON file changed after the preview. Nothing was written.")
    _raw, original_text, data = _load_file(path)

    # Rebuild a deep copy of the target before editing; keep the original for comparison.
    lists = dict(_find_settlement_lists(data))
    records = lists[list_path]
    record = records[index]
    owner = record.get("Owner")
    patch = build_owner_patch(owner, identity, update_timestamp=update_timestamp)
    expected_owner = copy.deepcopy(owner)
    expected_owner.update(patch["updates"])

    # Build the expected full document independently of the write.
    expected_doc = copy.deepcopy(data)
    dict(_find_settlement_lists(expected_doc))[list_path][index]["Owner"] = copy.deepcopy(expected_owner)
    expected_bytes = _serialize_like(expected_doc, original_text).encode("utf-8")
    expected_sha = hashlib.sha256(expected_bytes).hexdigest()

    # Verified timestamped backup next to the save. Never overwrite an older backup.
    backup = _unique_backup_path(path)
    shutil.copy2(path, backup)
    if hashlib.sha256(backup.read_bytes()).hexdigest() != original_sha:
        try:
            backup.unlink()
        except OSError:
            pass
        raise SettlementError("Backup verification failed before writing. The save was not changed.")

    written = False
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest() != original_sha:
            raise SettlementError("The JSON file changed before writing. The backup was kept and the save was not changed.")
        _atomic_write_text(path, expected_bytes.decode("utf-8"))
        written = True
        after_raw = path.read_bytes()
        after_sha = hashlib.sha256(after_raw).hexdigest()
        if after_sha != expected_sha:
            raise SettlementError("Written file does not match the expected result.")
        _r2, _t2, after_doc = _load_file(path)
        after_lists = dict(_find_settlement_lists(after_doc))
        after_owner = after_lists[list_path][index].get("Owner")
        if after_owner != expected_owner:
            raise SettlementError("Written Owner object differs from the preview.")
        # Whole-document comparison: only the target Owner object may differ.
        comparison_doc = copy.deepcopy(after_doc)
        dict(_find_settlement_lists(comparison_doc))[list_path][index]["Owner"] = copy.deepcopy(owner)
        if comparison_doc != data:
            raise SettlementError("A part of the save outside the selected Owner object changed.")
        if len(after_lists[list_path]) != len(records):
            raise SettlementError("Settlement record count changed unexpectedly.")
        if after_lists[list_path][index].get("Name") != record.get("Name"):
            raise SettlementError("Settlement identity fields changed unexpectedly.")
        identities = find_player_identities(after_doc)
        eval_after = evaluate_owner(after_owner, identities)
        verification = {
            "ok": True,
            "json_valid": True,
            "only_target_owner_changed": True,
            "owner_matches_preview": True,
            "file_sha256_before": original_sha,
            "file_sha256_after": after_sha,
            "owner_status_after": eval_after["status"],
            "matches_player_after": eval_after["matches_player"],
            "backup_sha256_matches_original": True,
            "notes": ["Whole-document comparison passed: only the selected Owner object differs.",
                      "Owner status after repair: " + eval_after["status"]],
        }
        if identity_source != "manual" and not eval_after["matches_player"]:
            raise SettlementError("Post-repair validation could not confirm the new Owner matches the player identity.")
    except Exception as exc:
        # Roll back from the verified backup.
        rollback_note = ""
        try:
            _atomic_write_text(path, original_raw.decode("utf-8"))
            restored_ok = hashlib.sha256(path.read_bytes()).hexdigest() == original_sha
            rollback_note = "The original file was restored from the backup." if restored_ok else \
                "Automatic rollback could not be confirmed; restore the backup manually."
        except Exception as rollback_exc:
            rollback_note = f"Automatic rollback failed ({rollback_exc}); restore the backup manually: {backup}"
        raise SettlementError(f"{exc} {rollback_note} Backup: {backup}") from exc

    result = dict(preview)
    result.update({
        "backup": str(backup),
        "post_validation": verification,
        "file_sha256_after": expected_sha,
        "written": written,
    })
    return result


def repair_existing_owner(path: Path, list_path: str, index: int, *, lid: str, uid: str,
                          usn: str, platform: str = "XB", timestamp: int = 0,
                          overwrite_existing: bool = False) -> dict:
    """Backward-compatible wrapper around :func:`apply_repair`.

    Only fields already present in the existing ``Owner`` object are updated.
    ``TS`` is changed only when a non-zero *timestamp* is supplied.
    """
    identity = {"LID": lid, "UID": uid, "USN": usn, "PTK": platform}
    if timestamp:
        identity["TS"] = int(timestamp)
    result = apply_repair(
        Path(path), list_path, index, identity,
        update_timestamp=(int(timestamp) if timestamp else None),
        confirm_overwrite=bool(overwrite_existing),
        confirmed=True, identity_source="manual",
    )
    return {
        "file": result["file"],
        "backup": result["backup"],
        "settlement": result["settlement"],
        "index": index,
        "path": result["path"],
        "before": result["before"],
        "after": result["after"],
        "changed": result["changed"],
        "post_validation": result.get("post_validation", {}),
        "warnings": result.get("warnings", []),
    }


def compare_with_backup(backup: Path, current: Path) -> dict:
    """Compare a settlement backup with the current file (before/after view)."""
    _b_raw, _b_text, before = _load_file(Path(backup))
    _c_raw, _c_text, after = _load_file(Path(current))
    diff = _diff_values(before, after)
    return {"backup": str(backup), "current": str(current), "identical": before == after,
            "diff": diff, "truncated": len(diff) >= MAX_DIFF_ITEMS}


def restore_from_backup(backup: Path, target: Path) -> dict:
    """Restore a settlement backup over *target* after verification."""
    backup, target = Path(backup).resolve(), Path(target).resolve()
    if not backup.is_file():
        raise SettlementError("Backup file not found.")
    raw = backup.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise SettlementError("Backup file is too large.")
    try:
        json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SettlementError(f"Backup is not valid JSON: {exc}") from exc
    before_restore = _unique_backup_path(target)
    if target.is_file():
        shutil.copy2(target, before_restore)
    _atomic_write_bytes(target, raw)
    if hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
        raise SettlementError("Restored file hash mismatch.")
    return {"restored": str(target), "backup": str(backup), "previous_copy": str(before_restore)}
