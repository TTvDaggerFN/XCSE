"""Tests for safe JSON parsing, validation, editing helpers and backups."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from xbox_save_editor import json_editor as je


class JsonEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-json-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_validate_reports_line_and_column(self):
        ok, message, line, col = je.validate_json_text('{\n  "a": 1,\n  "b": \n}')
        self.assertFalse(ok)
        self.assertEqual((line, col), (4, 1))
        self.assertIn("line 4", message)
        self.assertEqual(je.validate_json_text('{"a": [1, 2, 3]}')[0], True)

    def test_duplicate_keys_and_nan_are_rejected(self):
        with self.assertRaises(je.JsonValidationError) as ctx:
            je.parse_json_text('{"a": 1, "a": 2}')
        self.assertIn("Duplicate JSON key", str(ctx.exception))
        with self.assertRaises(je.JsonValidationError):
            je.parse_json_text('{"a": NaN}')
        with self.assertRaises(je.JsonValidationError):
            je.parse_json_text("[1, 2,")

    def test_format_and_compact_roundtrip_preserve_unknown_fields(self):
        text = '{"b": 1, "a": {"unknown": [true, null, 1.5, "\\u03bb"]}, "x": {}}'
        value = je.parse_json_text(text)
        formatted = je.format_json_text(text)
        self.assertIn('\n  "b": 1', formatted)
        self.assertEqual(je.parse_json_text(formatted), value)
        self.assertEqual(je.compact_json_text(formatted), '{"b":1,"a":{"unknown":[true,null,1.5,"\u03bb"]},"x":{}}')

    def test_load_and_save_preserve_all_fields(self):
        path = self.tmp / "save.json"
        original = {"PlayerStateData": {"UnknownField": {"keep": [1, 2, 3]}, "Name": "Test"}, "Extra": None}
        path.write_text(json.dumps(original), encoding="utf-8")
        loaded = je.load_json(path)
        self.assertEqual(loaded, original)
        loaded["PlayerStateData"]["Name"] = "Changed"
        je.save_json(path, loaded)
        reread = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(reread["PlayerStateData"]["UnknownField"], {"keep": [1, 2, 3]})
        self.assertEqual(reread["Extra"], None)
        self.assertEqual(reread["PlayerStateData"]["Name"], "Changed")

    def test_save_json_rejects_non_serializable_without_touching_file(self):
        path = self.tmp / "save.json"
        path.write_text('{"ok": true}', encoding="utf-8")
        with self.assertRaises(je.JsonValidationError):
            je.save_json(path, {"bad": object()})
        self.assertEqual(path.read_text(encoding="utf-8"), '{"ok": true}')

    def test_safe_save_makes_timestamped_backup_that_is_never_overwritten(self):
        path = self.tmp / "save.json"
        path.write_text('{"v": 1}', encoding="utf-8")
        backups = self.tmp / "backups"
        first = je.safe_save_json_text(path, '{"v": 2}', backup_root=backups)
        second = je.safe_save_json_text(path, '{"v": 3}', backup_root=backups)
        self.assertNotEqual(first["backup"], second["backup"])
        self.assertEqual(json.loads(first["backup"].read_text(encoding="utf-8")), {"v": 1})
        self.assertEqual(json.loads(second["backup"].read_text(encoding="utf-8")), {"v": 2})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"v": 3})
        self.assertTrue(first["backup"].name.endswith(".bak"))

    def test_safe_save_rejects_invalid_json_and_creates_no_backup(self):
        path = self.tmp / "save.json"
        path.write_text('{"v": 1}', encoding="utf-8")
        backups = self.tmp / "backups"
        with self.assertRaises(je.JsonValidationError):
            je.safe_save_json_text(path, '{"v": }', backup_root=backups)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"v": 1}')
        self.assertFalse(backups.exists() and any(backups.iterdir()))

    def test_find_and_replace(self):
        text = 'Name: Alpha\nname: alpha\nOther: Alpha'
        matches = je.find_matches(text, "alpha")
        self.assertEqual(len(matches), 3)
        self.assertEqual((matches[0]["line"], matches[0]["column"]), (1, 7))
        self.assertEqual(len(je.find_matches(text, "alpha", case_sensitive=True)), 1)
        regex = je.find_matches(text, r"Al\w+a", case_sensitive=True, use_regex=True)
        self.assertEqual(len(regex), 2)
        new_text, count = je.replace_all(text, "alpha", "Beta")
        self.assertEqual(count, 3)
        self.assertEqual(new_text, "Name: Beta\nname: Beta\nOther: Beta")
        new_text, count = je.replace_all("a1 b2", r"\d", "#", use_regex=True)
        self.assertEqual((new_text, count), ("a# b#", 2))
        with self.assertRaises(ValueError):
            je.find_matches(text, "(", use_regex=True)
        self.assertEqual(je.find_matches(text, ""), [])

    def test_change_highlighting_and_compare(self):
        old = '{\n  "a": 1,\n  "b": 2\n}'
        new = '{\n  "a": 1,\n  "b": 3,\n  "c": 4\n}'
        self.assertEqual(je.changed_line_numbers(old, new), {3, 4})
        self.assertEqual(je.changed_line_numbers(old, old), set())
        # Large saves must not use a quadratic line diff (the old editor froze here).
        lines = ['{'] + [f'  "k{i}": {i},' for i in range(12000)] + ['}']
        big_old = "\n".join(lines)
        edited = lines.copy()
        edited[3001] = '  "k3000": "edited",'
        edited[9001] = '  "k9000": "edited",'
        big_new = "\n".join(edited)
        self.assertEqual(je.changed_line_numbers(big_old, big_old), set())
        self.assertEqual(je.changed_line_numbers(big_old, big_new), {3002, 9002})
        inserted = lines[:2000] + ['  "inserted": true,'] + lines[2000:]
        self.assertEqual(je.changed_line_numbers(big_old, "\n".join(inserted)), {2001})
        diff = je.unified_text_diff(old, new)
        self.assertIn('-  "b": 2', diff)
        self.assertIn('+  "b": 3', diff)
        same = je.compare_texts(old, '{"b":2,"a":1}')
        self.assertTrue(same["identical"])
        self.assertTrue(same["json_valid"])
        changed = je.compare_texts(old, new)
        self.assertFalse(changed["identical"])
        self.assertIn("Different JSON data", changed["summary"])
        invalid = je.compare_texts(old, "{oops")
        self.assertFalse(invalid["json_valid"])
        a = self.tmp / "a.json"
        b = self.tmp / "b.json"
        a.write_text(old, encoding="utf-8")
        b.write_text(new, encoding="utf-8")
        files = je.compare_files(a, b)
        self.assertFalse(files["identical"])
        self.assertEqual(files["a"], str(a))

    def test_tree_rows_order_and_limit(self):
        value = {"a": {"b": [1, 2]}, "c": True}
        rows, truncated = je.tree_rows(value)
        self.assertFalse(truncated)
        self.assertEqual(rows[0]["path"], "$")
        self.assertEqual(rows[0]["type"], "object")
        paths = [r["path"] for r in rows]
        self.assertEqual(paths, ["$", "$.a", "$.a.b", "$.a.b[0]", "$.a.b[1]", "$.c"])
        self.assertEqual(rows[3]["parent"], "$.a.b")
        self.assertEqual(rows[-1]["type"], "boolean")
        limited, truncated = je.tree_rows(value, max_rows=3)
        self.assertEqual(len(limited), 3)
        self.assertTrue(truncated)


if __name__ == "__main__":
    unittest.main()
