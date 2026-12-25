"""Safe JSON editing helpers used by the XCSE Built-in Editor.

All parsing keeps every key in the document (no filtering, no schema). Duplicate
keys are rejected because a Python dict cannot keep both values and silently
dropping one could destroy save data.
"""
from __future__ import annotations

import datetime
import difflib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any


class JsonValidationError(ValueError):
    """Invalid JSON text, with line/column information when available."""

    def __init__(self, message: str, line: int = 0, column: int = 0):
        self.line = int(line)
        self.column = int(column)
        where = f" (line {self.line}, column {self.column})" if self.line else ""
        super().__init__(f"{message}{where}")


class _Pairs(dict):
    """dict built from JSON pairs that reports duplicate keys."""

    def __init__(self, pairs):
        super().__init__()
        for key, value in pairs:
            if key in self:
                raise JsonValidationError(f"Duplicate JSON key: {key!r}")
            self[key] = value


def parse_json_text(text: str) -> Any:
    """Parse strict JSON text and raise JsonValidationError with a clear message."""
    if not isinstance(text, str):
        raise JsonValidationError("JSON text must be a string.")
    try:
        return json.loads(text, object_pairs_hook=_Pairs, parse_constant=_reject_constant)
    except JsonValidationError:
        raise
    except json.JSONDecodeError as exc:
        raise JsonValidationError(exc.msg, exc.lineno, exc.colno) from exc
    except (TypeError, ValueError, RecursionError) as exc:
        raise JsonValidationError(str(exc)) from exc


def _reject_constant(value: str):
    raise JsonValidationError(f"Invalid JSON value: {value}")


def validate_json_text(text: str) -> tuple[bool, str, int, int]:
    """Return ``(ok, message, line, column)`` for *text*."""
    try:
        parse_json_text(text)
        return True, "Valid JSON", 0, 0
    except JsonValidationError as exc:
        return False, str(exc), exc.line, exc.column


def load_json(path: Path) -> Any:
    raw = Path(path).read_text(encoding="utf-8-sig")
    return parse_json_text(raw)


def _dump(value: Any, *, indent: int | None = 2) -> str:
    try:
        if indent is None:
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        else:
            payload = json.dumps(value, ensure_ascii=False, indent=indent, allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise JsonValidationError(f"This value cannot be saved as JSON: {exc}") from exc
    # Validate the result before it can touch a file.
    parse_json_text(payload)
    return payload


def format_json_text(text: str) -> str:
    """Re-indent JSON text with two spaces; raises JsonValidationError."""
    return _dump(parse_json_text(text), indent=2)


def compact_json_text(text: str) -> str:
    """Return compact single-line JSON text; raises JsonValidationError."""
    return _dump(parse_json_text(text), indent=None)


def save_json(path: Path, value: Any) -> None:
    """Validate serializability, then write atomically (temp file + fsync + replace)."""
    payload = _dump(value, indent=2)
    _write_atomic(Path(path), payload)


def _write_atomic(path: Path, payload: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def backup_file(path: Path, backup_root: Path | None = None) -> Path:
    """Make a timestamped copy of *path* without ever overwriting an older copy."""
    path = Path(path)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    root = Path(backup_root) if backup_root is not None else path.parent
    root.mkdir(parents=True, exist_ok=True)
    base = f"{path.stem}.{stamp}{path.suffix or ''}.bak"
    backup = root / base
    counter = 2
    while backup.exists():
        backup = root / f"{path.stem}.{stamp}_{counter}{path.suffix or ''}.bak"
        counter += 1
    shutil.copy2(path, backup)
    return backup


def safe_save_json_text(path: Path, text: str, *, backup_root: Path | None = None) -> dict:
    """Validate editor text, back up the current file, then atomically replace it.

    Returns ``{"backup": Path | None, "bytes": int}``. Raises JsonValidationError
    without touching the file when the text is not valid JSON.
    """
    value = parse_json_text(text)
    payload = _dump(value, indent=2)
    path = Path(path)
    backup = backup_file(path, backup_root) if path.is_file() else None
    _write_atomic(path, payload)
    # Read back and validate to make sure the file is usable.
    load_json(path)
    return {"backup": backup, "bytes": len(payload.encode("utf-8"))}


# --------------------------------------------------------------------------- #
# Search, replace, diff and tree helpers
# --------------------------------------------------------------------------- #

def index_to_line_column(text: str, index: int) -> tuple[int, int]:
    line = text.count("\n", 0, index) + 1
    last_newline = text.rfind("\n", 0, index)
    column = index - last_newline
    return line, column


def find_matches(text: str, query: str, *, case_sensitive: bool = False,
                 use_regex: bool = False) -> list[dict]:
    """Find all matches and return their character offsets and line/column."""
    if not query:
        return []
    flags = 0 if case_sensitive else re.IGNORECASE
    if use_regex:
        try:
            pattern = re.compile(query, flags)
        except re.error as exc:
            raise ValueError(f"Invalid search pattern: {exc}") from exc
        spans = [(m.start(), m.end()) for m in pattern.finditer(text) if m.end() > m.start()]
    else:
        pattern = re.compile(re.escape(query), flags)
        spans = [(m.start(), m.end()) for m in pattern.finditer(text)]
    matches = []
    for start, end in spans:
        line, column = index_to_line_column(text, start)
        matches.append({"start": start, "end": end, "line": line, "column": column})
    return matches


def replace_all(text: str, find: str, replacement: str, *, case_sensitive: bool = False,
                use_regex: bool = False) -> tuple[str, int]:
    """Replace every match. Returns ``(new_text, count)``."""
    if not find:
        return text, 0
    flags = 0 if case_sensitive else re.IGNORECASE
    if use_regex:
        try:
            pattern = re.compile(find, flags)
        except re.error as exc:
            raise ValueError(f"Invalid search pattern: {exc}") from exc
        result, count = pattern.subn(replacement, text)
        return result, count
    pattern = re.compile(re.escape(find), flags)
    result, count = pattern.subn(lambda _m: replacement, text)
    return result, count


def changed_line_numbers(old_text: str, new_text: str) -> set[int]:
    """Return 1-based line numbers in *new_text* that differ from *old_text*."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    changed: set[int] = set()
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changed.update(range(j1 + 1, j2 + 1))
    return changed


def unified_text_diff(old_text: str, new_text: str, *, old_label: str = "original",
                      new_label: str = "modified", max_lines: int = 4000) -> str:
    diff = list(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(),
                                     fromfile=old_label, tofile=new_label, lineterm=""))
    if len(diff) > max_lines:
        return "\n".join(diff[:max_lines] + [f"... diff truncated after {max_lines} lines ..."])
    return "\n".join(diff)


def compare_texts(old_text: str, new_text: str) -> dict:
    """Compare two JSON documents (or plain texts) for the editor's compare view."""
    result: dict[str, Any] = {
        "identical": old_text == new_text,
        "json_valid": False,
        "summary": "",
        "diff": "",
        "error": "",
    }
    try:
        old_value = parse_json_text(old_text)
        new_value = parse_json_text(new_text)
    except JsonValidationError as exc:
        result["diff"] = unified_text_diff(old_text, new_text)
        result["summary"] = "Text differs (JSON is not valid in one or both sides)." if not result["identical"] else "Identical text."
        result["error"] = str(exc)
        return result
    result["json_valid"] = True
    old_fmt = _dump(old_value, indent=2)
    new_fmt = _dump(new_value, indent=2)
    result["identical"] = old_value == new_value
    result["diff"] = unified_text_diff(old_fmt, new_fmt)
    if result["identical"]:
        result["summary"] = "The two JSON documents have the same data."
    else:
        old_lines = old_fmt.splitlines()
        new_lines = new_fmt.splitlines()
        added = removed = 0
        matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag in ("replace", "delete"):
                removed += i2 - i1
            if tag in ("replace", "insert"):
                added += j2 - j1
        result["summary"] = f"Different JSON data: {added} line(s) added or changed, {removed} line(s) removed or changed."
    return result


def compare_files(path_a: Path, path_b: Path) -> dict:
    """Compare two files as text and, when valid, as formatted JSON."""
    a = Path(path_a).read_text(encoding="utf-8-sig")
    b = Path(path_b).read_text(encoding="utf-8-sig")
    result = compare_texts(a, b)
    result["a"] = str(path_a)
    result["b"] = str(path_b)
    return result


def tree_rows(value: Any, *, max_rows: int = 5000) -> tuple[list[dict], bool]:
    """Flatten JSON into display rows for a tree view.

    Returns ``(rows, truncated)``. Each row has path, parent, key, type and a
    short value preview. The row order is depth-first so a Treeview can attach
    children to the row named by ``parent``.
    """
    rows: list[dict] = []
    truncated = False

    def preview(v: Any) -> str:
        if isinstance(v, dict):
            return f"{{{len(v)} key(s)}}"
        if isinstance(v, list):
            return f"[{len(v)} item(s)]"
        text = json.dumps(v, ensure_ascii=False)
        return text if len(text) <= 160 else text[:157] + "..."

    def type_name(v: Any) -> str:
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "boolean"
        if isinstance(v, (int, float)):
            return "number"
        if isinstance(v, str):
            return "string"
        if isinstance(v, dict):
            return "object"
        if isinstance(v, list):
            return "array"
        return type(v).__name__

    def walk(v: Any, path: str, parent: str, key: str, depth: int) -> None:
        nonlocal truncated
        if len(rows) >= max_rows:
            truncated = True
            return
        rows.append({"path": path, "parent": parent, "key": key, "type": type_name(v),
                     "value": preview(v), "depth": depth})
        if isinstance(v, dict):
            for k, child in v.items():
                child_path = f"{path}.{k}"
                walk(child, child_path, path, str(k), depth + 1)
                if truncated:
                    return
        elif isinstance(v, list):
            for i, child in enumerate(v):
                child_path = f"{path}[{i}]"
                walk(child, child_path, path, f"[{i}]", depth + 1)
                if truncated:
                    return

    walk(value, "$", "", "Root", 0)
    return rows, truncated
