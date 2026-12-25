"""No Man's Sky decoded-save diagnostics and conservative repair planning.

This module never guesses undocumented save fields and never writes to source files.
It audits decoded JSON produced by NMSE (or another compatible decoder), creates a
human-readable report, and records candidate findings for future verified repair rules.
"""
from __future__ import annotations

import json
import hashlib
from collections import Counter
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 128 * 1024 * 1024
NMS_TERMS = {
    "settlement": ("settlement", "settlementstate", "settlementstates"),
    "bases": ("base", "building", "construction"),
    "ships": ("ship", "spaceship", "starship", "freighter"),
    "inventory": ("inventory", "cargo", "container", "slot"),
    "technology": ("technology", "tech", "upgrade", "module"),
    "missions": ("mission", "quest", "objective", "expedition"),
    "economy": ("currency", "units", "nanite", "quicksilver", "wallet"),
    "discovery": ("discovery", "discovered", "planet", "system", "flora", "fauna"),
    "companions": ("companion", "pet", "egg"),
    "multiplayer": ("guild", "season", "community"),
}

class DuplicateKeyError(ValueError):
    pass

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result

def _walk(value: Any, path="$"):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{path}[{index}]")

def _category_counts(data):
    counts = Counter()
    keys = []
    for path, value in _walk(data):
        if isinstance(value, dict):
            for key in value:
                keys.append(str(key).casefold())
        elif isinstance(value, list):
            continue
    haystack = " ".join(keys)
    for category, terms in NMS_TERMS.items():
        counts[category] = sum(1 for term in terms if term in haystack)
    return {k: v for k, v in counts.items() if v}

def inspect_file(path: Path):
    path = Path(path)
    result = {"file": path.name, "path": str(path), "status": "ok", "bytes": 0,
              "sha256": "", "top_level_type": "", "top_level_keys": [],
              "categories": {}, "findings": [], "repairable": []}
    try:
        size = path.stat().st_size
        result["bytes"] = size
        if size > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds diagnostic limit ({MAX_FILE_BYTES} bytes)")
        raw = path.read_bytes()
        result["sha256"] = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs)
        result["top_level_type"] = type(data).__name__
        if isinstance(data, dict):
            result["top_level_keys"] = list(data.keys())[:200]
        result["categories"] = _category_counts(data)
        # Report only objective structural observations; no speculative data edits.
        if not isinstance(data, (dict, list)):
            result["findings"].append({"severity": "warning", "code": "unusual_root",
                "message": "Decoded JSON root is neither an object nor an array."})
        if isinstance(data, dict) and not data:
            result["findings"].append({"severity": "warning", "code": "empty_object",
                "message": "The JSON root object is empty."})
        if isinstance(data, list) and not data:
            result["findings"].append({"severity": "warning", "code": "empty_array",
                "message": "The JSON root array is empty."})
        nulls = [p for p, v in _walk(data) if v is None]
        if nulls:
            result["findings"].append({"severity": "info", "code": "null_values",
                "message": f"{len(nulls)} null value(s) found; null may be valid in game data.",
                "examples": nulls[:20]})
        result["summary"] = {"objects": sum(isinstance(v, dict) for _, v in _walk(data)),
                             "arrays": sum(isinstance(v, list) for _, v in _walk(data)),
                             "strings": sum(isinstance(v, str) for _, v in _walk(data)),
                             "numbers": sum(isinstance(v, (int, float)) and not isinstance(v, bool) for _, v in _walk(data))}
    except DuplicateKeyError as exc:
        result["status"] = "invalid"
        result["findings"].append({"severity": "error", "code": "duplicate_json_key", "message": str(exc)})
    except (UnicodeError, json.JSONDecodeError, OSError, ValueError) as exc:
        result["status"] = "invalid"
        result["findings"].append({"severity": "error", "code": "unreadable_json", "message": str(exc)})
    return result

def scan_folder(folder):
    """Scan decoded JSON files recursively. Does not change any files."""
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError("Choose a folder containing decoded No Man's Sky save files.")
    files = sorted(p for p in folder.rglob("*.json") if p.is_file() and not any(
        part.lower() in {".git", "__pycache__", "node_modules"} for part in p.parts))
    reports = [inspect_file(p) for p in files]
    if not reports:
        raise ValueError("No .json files found. Export/decode the save with NMSE first.")
    return {"schema": 1, "folder": str(folder), "files_scanned": len(reports),
            "valid_files": sum(r["status"] == "ok" for r in reports),
            "invalid_files": sum(r["status"] != "ok" for r in reports),
            "findings": sum(len(r["findings"]) for r in reports), "files": reports}

def write_report(report, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(destination)
    return destination

def render_text(report):
    lines = ["XCSE — No Man's Sky Save Diagnostics", "=" * 42,
             f"Folder: {report['folder']}", f"Files scanned: {report['files_scanned']}",
             f"Valid JSON: {report['valid_files']}", f"Invalid JSON: {report['invalid_files']}",
             f"Findings: {report['findings']}", "",
             "IMPORTANT: This report is diagnostic only. No save data was modified.",
             "A finding is not proof of corruption; game fields can legitimately be null or empty.", ""]
    for item in report["files"]:
        lines += [f"[{item['status'].upper()}] {item['file']} ({item['bytes']} bytes)"]
        if item.get("categories"):
            lines.append("  Detected data areas: " + ", ".join(item["categories"]))
        for finding in item["findings"]:
            lines.append(f"  {finding['severity'].upper()} {finding['code']}: {finding['message']}")
    return "\n".join(lines)
