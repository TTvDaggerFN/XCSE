"""Built-in graphical save editor model for XCSE.

This module holds the logic behind the **Save Editor** tab.  It works on the
JSON payload of a No Man's Sky save and on ordinary JSON files.  It knows how
to decode and re-encode the Xbox / NMS save containers (through
``nms_cloud.save_codec``), how to find the main editable areas with the help
of readable field names, and how to apply one field change at a time without
dropping unknown keys or changing the order of existing keys.

Safety rules:
- JSON is parsed strictly: duplicate keys and NaN/Infinity are rejected.
- Floating point numbers keep their original text (``RawFloat``) so an
  unedited number is written back exactly as it was read.
- A save is written only after the new bytes validate and read back.
- The existing file is copied to a timestamped ``.bak`` first.  An older
  backup is never overwritten.
- Graphical edits change existing values only.  Adding, renaming or deleting
  a node is possible only through the explicit JSON tree actions.
"""
from __future__ import annotations

import copy
import datetime
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .json_editor import JsonValidationError
from .nms_cloud import save_codec

DATA_DIR = Path(__file__).resolve().parent / "data"
MAPPING_FILE = DATA_DIR / "nms_mapping.json"
MAX_FILE_BYTES = 256 * 1024 * 1024

CURRENCY_NAMES = {"Units": "Units", "Nanites": "Nanites", "Specials": "Quicksilver (Specials)"}
PLAYER_PRIORITY = ["Units", "Nanites", "Specials", "Health", "Shield", "Energy",
                   "PrimaryShip", "ActiveMultioolIndex", "ProgressionLevel", "SaveSummary"]
OVERVIEW_NAMES = ["Version", "Platform", "ActiveContext", "SaveName", "TotalPlayTime", "SaveSummary"]


class FieldEditError(ValueError):
    """A graphical field edit could not be applied safely."""


# --------------------------------------------------------------------------- #
# JSON with exact number text
# --------------------------------------------------------------------------- #

class RawFloat(float):
    """A JSON float that keeps the exact text used in the file."""

    def __new__(cls, text: str):
        obj = super().__new__(cls, text)
        obj.raw_text = text
        return obj

    def __deepcopy__(self, memo):
        return RawFloat(self.raw_text)

    def __reduce__(self):
        return (RawFloat, (self.raw_text,))


def _reject_constant(value: str):
    raise JsonValidationError(f"Invalid JSON value: {value}")


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise JsonValidationError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def parse_document(text: str) -> Any:
    """Parse strict JSON text, keeping exact float text and key order."""
    if not isinstance(text, str):
        raise JsonValidationError("JSON text must be a string.")
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_float=RawFloat,
                          parse_constant=_reject_constant)
    except JsonValidationError:
        raise
    except json.JSONDecodeError as exc:
        raise JsonValidationError(exc.msg, exc.lineno, exc.colno) from exc
    except (TypeError, ValueError, RecursionError) as exc:
        raise JsonValidationError(str(exc)) from exc


def _render_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, RawFloat):
        return value.raw_text
    if isinstance(value, float):
        if not math.isfinite(value):
            raise JsonValidationError("A non-finite number cannot be saved as JSON.")
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    raise JsonValidationError(f"This value cannot be saved as JSON: {type(value).__name__}")


def _render(value: Any, indent: int | None, level: int) -> str:
    if isinstance(value, dict):
        if not value:
            return "{}"
        if indent is None:
            return "{" + ",".join(json.dumps(str(k), ensure_ascii=False) + ":" +
                                  _render(v, indent, level) for k, v in value.items()) + "}"
        pad = " " * (indent * (level + 1))
        close = " " * (indent * level)
        return ("{\n" + ",\n".join(pad + json.dumps(str(k), ensure_ascii=False) + ": " +
                                   _render(v, indent, level + 1) for k, v in value.items()) +
                "\n" + close + "}")
    if isinstance(value, list):
        if not value:
            return "[]"
        if indent is None:
            return "[" + ",".join(_render(v, indent, level) for v in value) + "]"
        pad = " " * (indent * (level + 1))
        close = " " * (indent * level)
        return ("[\n" + ",\n".join(pad + _render(v, indent, level + 1) for v in value) +
                "\n" + close + "]")
    return _render_scalar(value)


def dump_document(value: Any, *, indent: int | None = 2) -> str:
    """Serialize *value*, keeping RawFloat text and original key order."""
    if indent is not None and (not isinstance(indent, int) or indent < 0):
        raise JsonValidationError("Indent must be a non-negative number or None.")
    return _render(value, indent, 0)


def format_document(text: str, indent: int = 2) -> str:
    """Pretty-print strict JSON text; raises JsonValidationError."""
    return dump_document(parse_document(text), indent=indent) + "\n"


def compact_document_text(text: str) -> str:
    return dump_document(parse_document(text), indent=None)


# --------------------------------------------------------------------------- #
# JSON Pointer helpers
# --------------------------------------------------------------------------- #

def _escape(token: Any) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def _unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def join_pointer(base: str, token: Any) -> str:
    return (base.rstrip("/") if base else "") + "/" + _escape(token)


def split_pointer(pointer: str) -> list[str]:
    if pointer in ("", None):
        return []
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise FieldEditError("Invalid field path.")
    return [_unescape(part) for part in pointer[1:].split("/")]


def pointer_get(root: Any, pointer: str) -> Any:
    value = root
    for token in split_pointer(pointer):
        if isinstance(value, dict):
            if token not in value:
                raise FieldEditError("Field not found: " + pointer)
            value = value[token]
        elif isinstance(value, list):
            index = _list_index(token, len(value), pointer)
            value = value[index]
        else:
            raise FieldEditError("Field path goes through a value: " + pointer)
    return value


def pointer_parent(root: Any, pointer: str) -> tuple[Any, str]:
    parts = split_pointer(pointer)
    if not parts:
        raise FieldEditError("The root has no parent.")
    parent = pointer_get(root, "/" + "/".join(_escape(p) for p in parts[:-1])) if len(parts) > 1 else root
    return parent, parts[-1]


def _list_index(token: str, length: int, pointer: str = "") -> int:
    if not token.isdigit():
        raise FieldEditError("List index is not a number: " + token)
    index = int(token)
    if index < 0 or index >= length:
        raise FieldEditError("List index is out of range" + (": " + pointer if pointer else "."))
    return index


def pointer_set(root: Any, pointer: str, value: Any) -> Any:
    parts = split_pointer(pointer)
    if not parts:
        return value
    parent = pointer_get(root, "/" + "/".join(_escape(p) for p in parts[:-1])) if len(parts) > 1 else root
    token = parts[-1]
    if isinstance(parent, dict):
        if token not in parent:
            raise FieldEditError("Field not found: " + pointer)
        parent[token] = value
    elif isinstance(parent, list):
        index = _list_index(token, len(parent), pointer)
        parent[index] = value
    else:
        raise FieldEditError("Cannot set a field on this value: " + pointer)
    return root


def _replace_container(root: Any, pointer: str, new_value: Any) -> Any:
    if pointer == "":
        return new_value
    return pointer_set(root, pointer, new_value)


# --------------------------------------------------------------------------- #
# Readable key map (MBINCompiler mapping, LGPL-3.0; see data/NOTICE.txt)
# --------------------------------------------------------------------------- #

class KeyMap:
    """Translate between three-character game keys and readable field names."""

    def __init__(self, pairs=()):
        self.forward: dict[str, str] = {}
        self.reverse: dict[str, list[str]] = {}
        for key, name in pairs:
            key, name = str(key), str(name)
            if not key or not name:
                continue
            self.forward.setdefault(key, name)
            bucket = self.reverse.setdefault(name, [])
            if key not in bucket:
                bucket.append(key)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "KeyMap":
        path = Path(path) if path else MAPPING_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            pairs = [(item["Key"], item["Value"]) for item in data.get("Mapping", [])
                     if isinstance(item, dict) and "Key" in item and "Value" in item]
        except (OSError, ValueError, TypeError, KeyError):
            pairs = []
        if not pairs:
            pairs = [
                ("6f=", "PlayerStateData"), ("vLc", "BaseContext"), ("2YS", "ExpeditionContext"),
                ("<h0", "CommonStateData"), ("XTp", "ActiveContext"), ("F2P", "Version"),
                ("wGS", "Units"), ("7QL", "Nanites"), ("kN;", "Specials"), ("Pk4", "SaveName"),
            ]
        return cls(pairs)

    def friendly(self, key: str) -> str:
        return self.forward.get(str(key), str(key))

    def keys_for(self, name: str) -> list[str]:
        result = []
        for key in [name, *self.reverse.get(name, [])]:
            if key not in result:
                result.append(key)
        return result


_DEFAULT_MAP: KeyMap | None = None


def default_key_map() -> KeyMap:
    global _DEFAULT_MAP
    if _DEFAULT_MAP is None:
        _DEFAULT_MAP = KeyMap.load()
    return _DEFAULT_MAP


def resolve_key(mapping: KeyMap, obj: Any, name: str) -> str | None:
    """Return the actual key in *obj* for readable *name*, or None."""
    if not isinstance(obj, dict):
        return None
    for candidate in mapping.keys_for(name):
        if candidate in obj:
            return candidate
    return None


def get_named(mapping: KeyMap, obj: Any, name: str, default=None):
    key = resolve_key(mapping, obj, name)
    return obj[key] if key is not None else default


# --------------------------------------------------------------------------- #
# Finding known parts of a save
# --------------------------------------------------------------------------- #

def find_active_player(root: Any, mapping: KeyMap | None = None) -> tuple[str | None, dict | None]:
    """Return ``(pointer, PlayerStateData)`` for the active context, or (None, None)."""
    mapping = mapping or default_key_map()
    if not isinstance(root, dict):
        return None, None
    context = get_named(mapping, root, "ActiveContext")
    expedition = isinstance(context, str) and context.strip().casefold() in {"season", "expedition"}
    context_names = ["ExpeditionContext", "BaseContext"] if expedition else ["BaseContext", "ExpeditionContext"]
    for context_name in context_names:
        ctx_key = resolve_key(mapping, root, context_name)
        if ctx_key is None or not isinstance(root[ctx_key], dict):
            continue
        player_key = resolve_key(mapping, root[ctx_key], "PlayerStateData")
        if player_key is not None and isinstance(root[ctx_key][player_key], dict):
            return join_pointer(join_pointer("", ctx_key), player_key), root[ctx_key][player_key]
    player_key = resolve_key(mapping, root, "PlayerStateData")
    if player_key is not None and isinstance(root[player_key], dict):
        return join_pointer("", player_key), root[player_key]
    return None, None


def find_common_state(root: Any, mapping: KeyMap | None = None) -> tuple[str | None, dict | None]:
    mapping = mapping or default_key_map()
    if not isinstance(root, dict):
        return None, None
    key = resolve_key(mapping, root, "CommonStateData")
    if key is not None and isinstance(root[key], dict):
        return join_pointer("", key), root[key]
    return None, None


def find_first_object(root: Any, name: str, mapping: KeyMap | None = None,
                      max_depth: int = 4) -> tuple[str | None, dict | None]:
    """Find the first object at *name* (readable or mapped key), breadth first."""
    mapping = mapping or default_key_map()
    candidates = mapping.keys_for(name)
    queue: list[tuple[Any, str, int]] = [(root, "", 0)]
    while queue:
        value, pointer, depth = queue.pop(0)
        if isinstance(value, dict):
            for candidate in candidates:
                if candidate in value and isinstance(value[candidate], dict):
                    return join_pointer(pointer, candidate), value[candidate]
            if depth >= max_depth:
                continue
            for key, child in value.items():
                if isinstance(child, (dict, list)):
                    queue.append((child, join_pointer(pointer, key), depth + 1))
        elif isinstance(value, list) and depth < max_depth:
            for index, child in enumerate(value[:50]):
                if isinstance(child, (dict, list)):
                    queue.append((child, join_pointer(pointer, index), depth + 1))
    return None, None


def detect_save_kind(root: Any, mapping: KeyMap | None = None) -> bool:
    """True when the root looks like a No Man's Sky save payload."""
    mapping = mapping or default_key_map()
    if not isinstance(root, dict):
        return False
    for name in ("Version", "Platform", "ActiveContext", "BaseContext", "ExpeditionContext",
                 "PlayerStateData", "CommonStateData"):
        if resolve_key(mapping, root, name) is not None:
            return True
    return False


# --------------------------------------------------------------------------- #
# Field descriptions and edits
# --------------------------------------------------------------------------- #

def value_kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "string"
    if value is None:
        return "null"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return "string"


def _display_value(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, RawFloat):
        return value.raw_text
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _currency_display(value: int) -> int:
    return value + (1 << 32) if value < 0 else value


def _parse_currency(text: Any, label: str = "Currency") -> int:
    raw = str(text).strip().replace(",", "").replace("_", "").replace(" ", "")
    if not re.fullmatch(r"\d+", raw):
        raise FieldEditError(f"{label} must be a whole number between 0 and 4,294,967,295.")
    value = int(raw)
    if value < 0 or value > 0xFFFFFFFF:
        raise FieldEditError(f"{label} must be between 0 and 4,294,967,295.")
    return value - (1 << 32) if value > 0x7FFFFFFF else value


def _parse_int(text: Any, label: str = "Value") -> int:
    raw = str(text).strip().replace(",", "").replace("_", "")
    if not re.fullmatch(r"[+-]?\d+", raw):
        raise FieldEditError(f"{label} must be a whole number.")
    value = int(raw)
    if value < -(1 << 63) or value > (1 << 64) - 1:
        raise FieldEditError(f"{label} is outside the supported 64-bit integer range.")
    return value


def _parse_float(text: Any, label: str = "Value") -> float | int:
    raw = str(text).strip()
    if not raw:
        raise FieldEditError(f"{label} must be a number.")
    number = raw[1:] if raw.startswith("+") else raw
    if re.fullmatch(r"-?\d+", number):
        if not re.fullmatch(r"-?(?:0|[1-9]\d*)", number):
            raise FieldEditError(f"{label} must be a number without leading zeros.")
        value = int(number)
        if abs(value) > 10 ** 308:
            raise FieldEditError(f"{label} must be a finite number.")
        return value
    if not re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?", number):
        raise FieldEditError(f"{label} must be a number.")
    try:
        value = float(number)
    except ValueError as exc:
        raise FieldEditError(f"{label} must be a number.") from exc
    if not math.isfinite(value):
        raise FieldEditError(f"{label} must be a finite number.")
    return RawFloat(number)


def make_field_spec(value: Any, pointer: str, friendly: str, key: str = "") -> dict | None:
    kind = value_kind(value)
    if kind in ("object", "array", "null"):
        return None
    label = friendly or key
    if kind == "int" and friendly in CURRENCY_NAMES:
        return {"pointer": pointer, "label": CURRENCY_NAMES[friendly], "friendly": friendly,
                "kind": "currency", "display": str(_currency_display(value)), "value": value}
    if kind == "int":
        return {"pointer": pointer, "label": label, "friendly": friendly, "kind": "int",
                "display": str(value), "value": value}
    if kind == "float":
        return {"pointer": pointer, "label": label, "friendly": friendly, "kind": "float",
                "display": _display_value(value), "value": value}
    if kind == "bool":
        return {"pointer": pointer, "label": label, "friendly": friendly, "kind": "bool",
                "display": _display_value(value), "value": value}
    return {"pointer": pointer, "label": label, "friendly": friendly, "kind": "string",
            "display": _display_value(value), "value": value}


def flatten_scalars(value: Any, mapping: KeyMap, base_pointer: str = "",
                    base_label: str = "", *, max_depth: int = 1,
                    max_fields: int = 160) -> list[dict]:
    """Describe every scalar field under *value* up to *max_depth* dict levels."""
    specs: list[dict] = []

    def walk(node: Any, pointer: str, label_prefix: str, depth: int) -> None:
        if len(specs) >= max_fields:
            return
        if isinstance(node, dict):
            for key, child in node.items():
                if len(specs) >= max_fields:
                    return
                friendly = mapping.friendly(key)
                label = f"{label_prefix}.{friendly}" if label_prefix else friendly
                child_pointer = join_pointer(pointer, key)
                if isinstance(child, dict):
                    if depth < max_depth:
                        walk(child, child_pointer, label, depth + 1)
                elif isinstance(child, list):
                    continue
                else:
                    spec = make_field_spec(child, child_pointer, friendly, key)
                    if spec is not None:
                        spec["label"] = f"{label_prefix}.{spec['label']}" if label_prefix else spec["label"]
                        specs.append(spec)

    if isinstance(value, dict):
        walk(value, base_pointer, base_label, 0)
    return specs


def apply_field_specs(root: Any, specs: list[dict], new_values: list[Any]) -> tuple[Any, list[dict]]:
    """Apply edited values to *root*.  All values validate before anything changes."""
    if len(specs) != len(new_values):
        raise FieldEditError("The form and its values do not match.")
    changes: list[tuple[str, Any, Any]] = []
    for spec, new in zip(specs, new_values):
        kind = spec["kind"]
        label = spec.get("label") or spec.get("pointer") or "Value"
        old = spec.get("value")
        if kind == "bool":
            value = bool(new)
            if isinstance(old, bool) and value == old:
                continue
        else:
            text = str(new)
            if text == spec.get("display"):
                continue
            if kind == "currency":
                value = _parse_currency(text, label)
            elif kind == "int":
                value = _parse_int(text, label)
            elif kind == "float":
                value = _parse_float(text, label)
            elif kind == "string":
                value = text
            else:
                raise FieldEditError(f"{label}: this field cannot be edited here.")
        changes.append((spec["pointer"], value, old))
    updated = root
    for pointer, value, _old in changes:
        updated = pointer_set(updated, pointer, value)
    return updated, [{"pointer": pointer, "value": value} for pointer, value, _old in changes]


def parse_scalar_text(kind: str, text: Any, label: str = "Value") -> Any:
    if kind == "currency":
        return _parse_currency(text, label)
    if kind == "int":
        return _parse_int(text, label)
    if kind == "float":
        return _parse_float(text, label)
    if kind == "bool":
        if isinstance(text, bool):
            return text
        raw = str(text).strip().casefold()
        if raw in ("true", "1", "yes", "on"):
            return True
        if raw in ("false", "0", "no", "off"):
            return False
        raise FieldEditError(f"{label} must be true or false.")
    if kind == "null":
        if str(text).strip() != "null":
            raise FieldEditError(f"{label} must stay null.")
        return None
    if kind == "string":
        return str(text)
    raise FieldEditError(f"{label}: unsupported value type {kind}.")


# --------------------------------------------------------------------------- #
# JSON tree operations (All values section)
# --------------------------------------------------------------------------- #

def iter_nodes(root: Any, mapping: KeyMap | None = None, *, max_nodes: int = 6000) -> tuple[list[dict], bool]:
    """Depth-first list of tree rows with JSON Pointer paths and readable labels."""
    mapping = mapping or default_key_map()
    rows: list[dict] = []
    truncated = False

    def walk(value: Any, pointer: str, parent: str | None, key: str, label: str, depth: int) -> None:
        nonlocal truncated
        if len(rows) >= max_nodes:
            truncated = True
            return
        rows.append({"pointer": pointer, "parent": parent, "key": key, "label": label,
                     "type": value_kind(value), "value": value, "preview": _preview(value),
                     "depth": depth})
        if isinstance(value, dict):
            for child_key, child in value.items():
                friendly = mapping.friendly(child_key)
                walk(child, join_pointer(pointer, child_key), pointer, str(child_key),
                     friendly, depth + 1)
                if truncated:
                    return
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, join_pointer(pointer, index), pointer, f"[{index}]", f"[{index}]", depth + 1)
                if truncated:
                    return

    walk(root, "", None, "Root", "Root", 0)
    return rows, truncated


def _preview(value: Any) -> str:
    if isinstance(value, dict):
        return f"{{{len(value)} field(s)}}"
    if isinstance(value, list):
        return f"[{len(value)} item(s)]"
    text = _render_scalar(value)
    return text if len(text) <= 140 else text[:137] + "..."


def node_editor_text(value: Any) -> str:
    """Text shown in the node value editor for one value."""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return dump_document(value, indent=None)
    return _display_value(value)


def set_node_value(root: Any, pointer: str, text: str) -> tuple[Any, Any]:
    """Set one node from editor text, keeping its current JSON type."""
    current = pointer_get(root, pointer)
    kind = value_kind(current)
    if kind == "string":
        value = str(text)
    elif kind == "int":
        value = _parse_int(text)
    elif kind == "float":
        value = _parse_float(text)
    elif kind == "bool":
        raw = str(text).strip().casefold()
        if raw not in ("true", "false"):
            raise FieldEditError("A boolean value must be true or false.")
        value = raw == "true"
    elif kind == "null":
        if str(text).strip() != "null":
            raise FieldEditError("A null value must stay null.")
        value = None
    elif kind in ("object", "array"):
        try:
            parsed = parse_document(text)
        except JsonValidationError as exc:
            raise FieldEditError("Invalid JSON value: " + str(exc)) from exc
        if value_kind(parsed) != kind:
            raise FieldEditError(f"This field is a JSON {kind}; the new value must be a {kind} too.")
        value = parsed
    else:
        raise FieldEditError("This value cannot be edited.")
    return pointer_set(root, pointer, value), value


def rename_node_key(root: Any, pointer: str, new_key: str) -> tuple[Any, str]:
    """Rename an object key in place, keeping its position and value."""
    parts = split_pointer(pointer)
    if not parts:
        raise FieldEditError("The root has no key to rename.")
    new_key = str(new_key)
    if not new_key:
        raise FieldEditError("The new key cannot be empty.")
    if any(ord(ch) < 32 for ch in new_key):
        raise FieldEditError("The new key contains control characters.")
    parent = pointer_parent(root, pointer)[0]
    if not isinstance(parent, dict):
        raise FieldEditError("Only object keys can be renamed.")
    old_key = parts[-1]
    if old_key not in parent:
        raise FieldEditError("Field not found.")
    if new_key == old_key:
        return root, pointer
    if new_key in parent:
        raise FieldEditError(f"The key '{new_key}' already exists here.")
    items = [(new_key if k == old_key else k, v) for k, v in parent.items()]
    parent.clear()
    parent.update(items)
    new_pointer = join_pointer("/" + "/".join(_escape(p) for p in parts[:-1]) if len(parts) > 1 else "", new_key)
    return root, new_pointer


def delete_node(root: Any, pointer: str) -> Any:
    parts = split_pointer(pointer)
    if not parts:
        raise FieldEditError("The root cannot be deleted.")
    parent, token = pointer_parent(root, pointer)
    if isinstance(parent, dict):
        if token not in parent:
            raise FieldEditError("Field not found.")
        del parent[token]
    elif isinstance(parent, list):
        index = _list_index(token, len(parent), pointer)
        del parent[index]
    else:
        raise FieldEditError("This value cannot be deleted.")
    return root


def add_child_node(root: Any, pointer: str, key: str, value_text: str) -> tuple[Any, str]:
    """Add a child to an object or append an item to an array."""
    parent = pointer_get(root, pointer)
    try:
        value = parse_document(value_text)
    except JsonValidationError as exc:
        raise FieldEditError("Invalid JSON value: " + str(exc)) from exc
    if isinstance(parent, dict):
        key = str(key)
        if not key:
            raise FieldEditError("Enter a key for the new field.")
        if any(ord(ch) < 32 for ch in key):
            raise FieldEditError("The key contains control characters.")
        if key in parent:
            raise FieldEditError(f"The key '{key}' already exists here.")
        parent[key] = value
        return root, join_pointer(pointer, key)
    if isinstance(parent, list):
        parent.append(value)
        return root, join_pointer(pointer, len(parent) - 1)
    raise FieldEditError("New values can be added only to an object or an array.")


# --------------------------------------------------------------------------- #
# Sections shown in the graphical editor
# --------------------------------------------------------------------------- #

def _priority_specs(specs: list[dict]) -> list[dict]:
    def rank(spec: dict) -> int:
        friendly = spec.get("friendly", "")
        return PLAYER_PRIORITY.index(friendly) if friendly in PLAYER_PRIORITY else len(PLAYER_PRIORITY)
    return sorted(specs, key=rank)


def overview_fields(root: Any, mapping: KeyMap | None = None) -> list[dict]:
    mapping = mapping or default_key_map()
    if not isinstance(root, dict):
        return []
    specs: list[dict] = []
    seen: set[str] = set()

    def add(value: Any, pointer: str, friendly: str, key: str, prefix: str = "") -> None:
        spec = make_field_spec(value, pointer, friendly, key)
        if spec and pointer not in seen:
            seen.add(pointer)
            if prefix:
                spec["label"] = prefix + spec["label"]
            specs.append(spec)

    for name in ("Version", "Platform", "ActiveContext"):
        key = resolve_key(mapping, root, name)
        if key is not None and not isinstance(root[key], (dict, list)):
            add(root[key], join_pointer("", key), name, key)
    common_ptr, common = find_common_state(root, mapping)
    if common:
        for name in ("SaveName", "TotalPlayTime"):
            key = resolve_key(mapping, common, name)
            if key is not None and not isinstance(common[key], (dict, list)):
                add(common[key], join_pointer(common_ptr, key), name, key)
    player_ptr, player = find_active_player(root, mapping)
    if player:
        for name in ("SaveSummary",):
            key = resolve_key(mapping, player, name)
            if key is not None and not isinstance(player[key], (dict, list)):
                add(player[key], join_pointer(player_ptr, key), name, key)
        game_mode = resolve_key(mapping, player, "GameMode")
        if game_mode is not None and not isinstance(player[game_mode], (dict, list)):
            add(player[game_mode], join_pointer(player_ptr, game_mode), "GameMode", game_mode)
    diff_ptr, diff = find_first_object(root, "DifficultyState", mapping)
    if diff:
        for spec in flatten_scalars(diff, mapping, base_pointer=diff_ptr, max_depth=1, max_fields=12):
            if spec["pointer"] not in seen:
                seen.add(spec["pointer"])
                spec["label"] = "Difficulty: " + spec["label"]
                specs.append(spec)
    return specs


def player_fields(root: Any, mapping: KeyMap | None = None) -> list[dict]:
    mapping = mapping or default_key_map()
    player_ptr, player = find_active_player(root, mapping)
    if not player:
        return []
    return _priority_specs(flatten_scalars(player, mapping, base_pointer=player_ptr,
                                           max_depth=1, max_fields=180))


def _record_name(mapping: KeyMap, record: Any) -> str:
    if not isinstance(record, dict):
        return ""
    for name in ("Name", "CustomName", "ShipName", "Nickname", "PlayerFreighterName"):
        key = resolve_key(mapping, record, name)
        if key is not None and isinstance(record[key], str) and record[key].strip():
            return record[key].strip()
    return ""


def _record_label(mapping: KeyMap, record: Any, index: int) -> str:
    base = f"#{index + 1}"
    if isinstance(record, dict) and not record:
        return base + ": (empty slot)"
    name = _record_name(mapping, record)
    if name:
        return f"{base}: {name}"
    if isinstance(record, dict):
        for seed_name in ("SeedValue", "Seed"):
            key = resolve_key(mapping, record, seed_name)
            if key is not None and not isinstance(record[key], (dict, list)):
                return f"{base}: seed {_display_value(record[key])}"
        if record:
            return f"{base}: {len(record)} field(s)"
    return base + ": " + _preview(record)


RECORD_SECTIONS = [
    ("starships", "Starships", ["ShipOwnership", "Ships"]),
    ("multitools", "Multi-tools", ["Multitools", "MultiToolOwnership", "MultitoolOwnership",
                                   "WeaponOwnership", "MultiTools"]),
    ("settlements", "Settlements", ["SettlementStatesV2", "Settlements"]),
    ("frigates", "Frigates", ["FleetFrigates"]),
    ("vehicles", "Exocraft", ["VehicleOwnership"]),
    ("companions", "Companions", ["Pets"]),
]


def record_lists(root: Any, mapping: KeyMap | None = None) -> list[dict]:
    """Known arrays of records (ships, multi-tools, settlements, ...)."""
    mapping = mapping or default_key_map()
    player_ptr, player = find_active_player(root, mapping)
    if not player:
        return []
    sections: list[dict] = []
    seen: set[str] = set()
    for section_id, title, names in RECORD_SECTIONS:
        key = None
        for name in names:
            key = resolve_key(mapping, player, name)
            if key is not None and isinstance(player[key], list):
                break
            key = None
        if key is None:
            continue
        pointer = join_pointer(player_ptr, key)
        if pointer in seen:
            continue
        seen.add(pointer)
        records = player[key]
        items = []
        for index, record in enumerate(records):
            items.append({"index": index, "pointer": join_pointer(pointer, index),
                          "label": _record_label(mapping, record, index), "value": record})
        sections.append({"id": section_id, "title": title, "friendly": mapping.friendly(key),
                         "pointer": pointer, "records": items, "key": key})
    return sections


def inventory_lists(root: Any, mapping: KeyMap | None = None) -> list[dict]:
    """Every inventory object in PlayerStateData that has a Slots array."""
    mapping = mapping or default_key_map()
    player_ptr, player = find_active_player(root, mapping)
    if not player:
        return []
    inventories: list[dict] = []
    for key, value in player.items():
        if not isinstance(value, dict):
            continue
        friendly = mapping.friendly(key)
        slots_key = resolve_key(mapping, value, "Slots")
        if slots_key is None or not isinstance(value[slots_key], list):
            continue
        if "Inventory" not in friendly and friendly not in ("Inventory",):
            # Some containers are named Chest1Inventory, ShipInventory, etc.
            continue
        pointer = join_pointer(player_ptr, key)
        inventories.append({"title": friendly, "key": key, "pointer": pointer, "value": value,
                            "slots_pointer": join_pointer(pointer, slots_key),
                            "slots": value[slots_key]})
    return inventories


def inventory_fields(section: dict, slot_index: int, mapping: KeyMap | None = None) -> list[dict]:
    mapping = mapping or default_key_map()
    specs = flatten_scalars(section["value"], mapping, base_pointer=section["pointer"],
                            max_depth=1, max_fields=20)
    slots = section["slots"]
    if 0 <= slot_index < len(slots):
        slot = slots[slot_index]
        slot_ptr = join_pointer(section["slots_pointer"], slot_index)
        if isinstance(slot, dict):
            specs += flatten_scalars(slot, mapping, base_pointer=slot_ptr, base_label="Slot",
                                     max_depth=2, max_fields=40)
    return specs


def slot_label(mapping: KeyMap, slot: Any, index: int) -> str:
    base = f"Slot {index + 1}"
    if isinstance(slot, dict) and not slot:
        return base + ": (empty)"
    if not isinstance(slot, dict):
        return base
    item_id = get_named(mapping, slot, "Id", "")
    if not item_id:
        item_id = slot.get("Id", "")
    amount = get_named(mapping, slot, "Amount", None)
    if amount is None:
        amount = slot.get("Amount", "")
    parts = [base]
    if item_id:
        parts.append(str(item_id))
    parts.append(f"x {_display_value(amount)}" if amount != "" else "")
    return ": ".join([parts[0], " ".join(p for p in parts[1:] if p)]) if len(parts) > 1 else base


def events_sections(root: Any, mapping: KeyMap | None = None) -> list[dict]:
    """Section descriptors for the graphical editor's left list."""
    mapping = mapping or default_key_map()
    sections = [
        {"id": "overview", "title": "Save overview", "subtitle": "File format, save name, game mode and difficulty."},
        {"id": "player", "title": "Player", "subtitle": "Currencies, health, shield, energy and other player values."},
    ]
    for item in record_lists(root, mapping):
        sections.append({"id": item["id"], "title": item["title"],
                         "subtitle": f"{len(item['records'])} record(s) in the active save.",
                         "records": item})
    inventories = inventory_lists(root, mapping)
    sections.append({"id": "inventories", "title": "Inventories",
                     "subtitle": f"{len(inventories)} inventory container(s) with item slots.",
                     "inventories": inventories})
    sections.append({"id": "all", "title": "All values",
                     "subtitle": "Every field in the save. Edit, add, rename or delete a node."})
    return sections


# --------------------------------------------------------------------------- #
# Loading and saving
# --------------------------------------------------------------------------- #

def read_save_file(path: str | Path) -> dict:
    """Decode a save container or JSON file and validate its JSON text."""
    info = save_codec.decode_file(path)
    parse_document(info["text"])
    meta = {key: info[key] for key in ("format", "encoding", "had_nul", "label", "size", "sha256")}
    return {
        "text": info["text"],
        "meta": meta,
        "format": info["format"],
        "encoding": info["encoding"],
        "had_nul": info["had_nul"],
        "label": info["label"],
        "size": info["size"],
        "sha256": info["sha256"],
        "path": str(path),
    }


def _atomic_write_bytes(path: Path, data: bytes) -> None:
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


def _backup_file(path: Path, backup_root: Path | None = None) -> Path:
    path = Path(path)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    root = Path(backup_root) if backup_root is not None else path.parent
    root.mkdir(parents=True, exist_ok=True)
    candidate = root / f"{path.name}.{stamp}.bak"
    counter = 2
    while candidate.exists():
        candidate = root / f"{path.name}.{stamp}_{counter}.bak"
        counter += 1
    shutil.copy2(path, candidate)
    return candidate


def save_text_file(path: str | Path, text: str, meta: dict | None = None, *,
                   backup_root: str | Path | None = None, force: bool = False) -> dict:
    """Validate *text*, back up the existing file, write it in its format and verify.

    Returns ``{"written": bool, "unchanged": bool, "backup": Path|None, "bytes": int,
    "text": str, "meta": dict, "label": str}``.
    """
    path = Path(path)
    value = parse_document(text)
    if meta is None or not meta.get("format"):
        meta = save_codec.guess_meta(path, dump_document(value, indent=None))
    meta = dict(meta)
    fmt = str(meta.get("format", "json"))
    if fmt == "json":
        payload_text = dump_document(value, indent=2) + "\n"
    else:
        payload_text = dump_document(value, indent=None)
    expected_compact = dump_document(value, indent=None)
    encoded = save_codec.encode_blob(payload_text, meta)
    if len(encoded) > MAX_FILE_BYTES:
        raise save_codec.SaveFormatError("The encoded save would exceed the 256 MB safety limit.")

    original: bytes | None = None
    if path.exists():
        if not path.is_file():
            raise save_codec.SaveFormatError("The destination is not a file: " + str(path))
        original = path.read_bytes()
        if not force and original == encoded:
            new_meta = dict(meta)
            new_meta.update({"size": len(original)})
            return {"written": False, "unchanged": True, "backup": None, "bytes": len(original),
                    "text": payload_text, "meta": new_meta, "label": meta.get("label", fmt)}

    backup: Path | None = None
    if original is not None:
        backup = _backup_file(path, Path(backup_root) if backup_root is not None else None)

    try:
        _atomic_write_bytes(path, encoded)
        written = path.read_bytes()
        if written != encoded:
            raise save_codec.SaveFormatError("Read-back bytes do not match the saved data.")
        info = save_codec.decode_blob(written)
        if path.suffix.lower() == ".json":
            try:
                info["text"] = written.decode("utf-8-sig")
                info["encoding"] = "utf-8"
                info["format"] = "json"
            except UnicodeDecodeError:
                pass
        check_value = parse_document(info["text"])
        check_compact = dump_document(check_value, indent=None)
        if check_compact != expected_compact:
            raise save_codec.SaveFormatError(
                "Read-back validation failed: the saved JSON differs from the editor content."
            )
        if fmt == "json":
            if info["format"] not in ("json", "plain"):
                raise save_codec.SaveFormatError("Read-back format differs from the original format.")
        elif info["format"] != fmt:
            raise save_codec.SaveFormatError("Read-back format differs from the original format.")
    except Exception as exc:
        if original is not None:
            try:
                _atomic_write_bytes(path, original)
            except OSError:
                pass
        else:
            try:
                path.unlink()
            except OSError:
                pass
        if isinstance(exc, (save_codec.SaveFormatError, JsonValidationError)):
            raise
        raise save_codec.SaveFormatError(f"Save failed and was rolled back: {exc}") from exc

    new_meta = dict(meta)
    new_meta.update({"size": len(encoded), "format": info["format"] if fmt == "json" else fmt})
    return {"written": True, "unchanged": False, "backup": backup, "bytes": len(encoded),
            "text": payload_text, "meta": new_meta, "label": meta.get("label", fmt)}


# --------------------------------------------------------------------------- #
# Summary text for INSPECT SAVE FILE
# --------------------------------------------------------------------------- #

def summarize_document(root: Any, mapping: KeyMap | None = None, meta: dict | None = None) -> str:
    mapping = mapping or default_key_map()
    lines = ["XCSE \u2014 SAVE INSPECTION", "=" * 36]
    if meta:
        lines.append(f"Container: {meta.get('label', meta.get('format', 'unknown'))}")
        if meta.get("size") is not None:
            lines.append(f"File size: {meta['size']} byte(s)")
    if isinstance(root, dict):
        lines.append(f"JSON root: object with {len(root)} field(s)")
        labels = [mapping.friendly(k) for k in list(root.keys())[:24]]
        lines.append("Top-level fields: " + ", ".join(labels) + (" ..." if len(root) > 24 else ""))
    elif isinstance(root, list):
        lines.append(f"JSON root: array with {len(root)} item(s)")
    else:
        lines.append("JSON root: " + value_kind(root))
    from . import schedule_one

    nms_layout = detect_save_kind(root, mapping)
    schedule_layout = schedule_one.detect_document(root)
    lines.append("No Man's Sky save layout: " + ("yes" if nms_layout else "not detected"))
    if schedule_layout:
        lines.append("Schedule I save layout: yes")
        lines.extend(schedule_one.summary_lines(root, (meta or {}).get("source_path")))
    player_ptr, player = find_active_player(root, mapping)
    if player:
        lines.append("Active player state: " + player_ptr)
        for name in ("Units", "Nanites", "Specials"):
            key = resolve_key(mapping, player, name)
            if key is not None and isinstance(player[key], int) and not isinstance(player[key], bool):
                label = CURRENCY_NAMES[name]
                lines.append(f"  {label}: {_currency_display(player[key]):,}")
    for item in record_lists(root, mapping):
        lines.append(f"{item['title']}: {len(item['records'])} record(s)")
    inventories = inventory_lists(root, mapping)
    if inventories:
        lines.append("Inventories: " + ", ".join(f"{inv['title']} ({len(inv['slots'])} slots)"
                                                 for inv in inventories))
    else:
        lines.append("Inventories: none found with readable key names")
    if not nms_layout and not schedule_layout:
        lines.append("")
        lines.append("This is valid JSON, but it has no readable No Man's Sky or Schedule I "
                     "top-level fields. You can still edit every value in the editor.")
    return "\n".join(lines)
