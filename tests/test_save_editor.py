"""Tests for the built-in graphical save model (save_editor)."""
from __future__ import annotations

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from xbox_save_editor import save_editor as se
from xbox_save_editor.json_editor import JsonValidationError
from xbox_save_editor.nms_cloud import save_codec


def make_save():
    """A small synthetic save using the obfuscated No Man's Sky keys."""
    player = {
        "wGS": 12345,
        "7QL": 500,
        "kN;": 25,
        "idA": "Normal",
        "fSZ": 100,
        "kLc": se.RawFloat("1.50e+02"),
        "NKm": "Traveler",
        "@Cs": [
            {"NKm": "Radiant Pillar", "qK9": 111},
            {},
        ],
        "SuJ": [{"NKm": "Multi-Tool"}],
        "GQA": [{"3?K": {"f5Q": "lid-1", "K7E": "uid-1", "V?:": "usn-1"}}],
        ";l5": {
            ":No": [
                {"b2n": "FUEL1", "1o9": 10},
                {},
            ]
        },
        "ExtraField": {"nested": 5},
    }
    return {
        "F2P": 4231,
        "XTp": "Base",
        "vLc": {"6f=": player},
        "<h0": {"Pk4": "Test Save", "Lg8": 3600},
    }


class DocumentTests(unittest.TestCase):
    def test_raw_float_text_is_preserved(self):
        text = '{"f": 0.30000000000000004, "g": 1.50e+02, "i": 42, "nested": [1.0, 2]}'
        root = se.parse_document(text)
        self.assertIsInstance(root["f"], se.RawFloat)
        self.assertEqual(se.dump_document(root, indent=None),
                         '{"f":0.30000000000000004,"g":1.50e+02,"i":42,"nested":[1.0,2]}')
        formatted = se.format_document(text, indent=2)
        self.assertIn('  "g": 1.50e+02', formatted)
        self.assertTrue(formatted.endswith("\n"))

    def test_strict_json_rejects_duplicates_constants_and_trailing_data(self):
        for bad in ('{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}', '{"a": 1} extra', ""):
            with self.subTest(bad=bad):
                with self.assertRaises(JsonValidationError):
                    se.parse_document(bad)
        with self.assertRaises(JsonValidationError):
            se.format_document('{"a": 1, "a": 2}')

    def test_pointer_helpers_escape_tokens(self):
        root = {"a/b": {"c~d": [10, 20]}, "": 3}
        p = se.join_pointer("", "a/b")
        self.assertEqual(p, "/a~1b")
        p2 = se.join_pointer(p, "c~d")
        self.assertEqual(p2, "/a~1b/c~0d")
        p3 = se.join_pointer(p2, 1)
        self.assertEqual(p3, "/a~1b/c~0d/1")
        self.assertEqual(se.pointer_get(root, p3), 20)
        self.assertEqual(se.pointer_get(root, "/"), 3)
        self.assertEqual(se.split_pointer(p3), ["a/b", "c~d", "1"])
        updated = se.pointer_set(root, p3, 99)
        self.assertEqual(se.pointer_get(updated, p3), 99)
        with self.assertRaises(se.FieldEditError):
            se.pointer_get(root, "/missing")

    def test_key_map_uses_bundled_mapping_data(self):
        mapping = se.default_key_map()
        self.assertGreater(len(mapping.forward), 1000)
        self.assertEqual(mapping.friendly("6f="), "PlayerStateData")
        self.assertEqual(mapping.friendly("wGS"), "Units")
        self.assertEqual(mapping.friendly("7QL"), "Nanites")
        self.assertEqual(mapping.friendly("kN;"), "Specials")
        self.assertIn("6f=", mapping.keys_for("PlayerStateData"))
        mapping_path = Path(se.MAPPING_FILE)
        self.assertTrue(mapping_path.is_file())
        self.assertTrue((mapping_path.parent / "NOTICE.txt").is_file())
        self.assertTrue((mapping_path.parent / "LICENSE-LGPL-3.0.txt").is_file())


class SectionTests(unittest.TestCase):
    def setUp(self):
        self.root = make_save()
        self.mapping = se.default_key_map()

    def test_active_player_and_common_state(self):
        ptr, player = se.find_active_player(self.root, self.mapping)
        self.assertEqual(ptr, "/vLc/6f=")
        self.assertIs(player, self.root["vLc"]["6f="])
        common_ptr, common = se.find_common_state(self.root, self.mapping)
        self.assertEqual(common_ptr, "/<h0")
        self.assertEqual(common["Pk4"], "Test Save")
        self.assertTrue(se.detect_save_kind(self.root, self.mapping))
        self.assertFalse(se.detect_save_kind({"unrelated": 1}, self.mapping))

    def test_expedition_active_context_is_used(self):
        root = copy.deepcopy(self.root)
        root["XTp"] = "Expedition"
        root["2YS"] = {"6f=": {"wGS": 7}}
        ptr, player = se.find_active_player(root, self.mapping)
        self.assertEqual(ptr, "/2YS/6f=")
        self.assertEqual(player["wGS"], 7)

    def test_events_sections_list(self):
        sections = se.events_sections(self.root, self.mapping)
        ids = [s["id"] for s in sections]
        self.assertEqual(ids[:2], ["overview", "player"])
        self.assertIn("starships", ids)
        self.assertIn("multitools", ids)
        self.assertIn("settlements", ids)
        self.assertIn("inventories", ids)
        self.assertEqual(ids[-1], "all")
        starships = next(s for s in sections if s["id"] == "starships")
        self.assertEqual(len(starships["records"]["records"]), 2)
        self.assertIn("Radiant Pillar", starships["records"]["records"][0]["label"])
        self.assertIn("empty", starships["records"]["records"][1]["label"])

    def test_overview_fields(self):
        specs = se.overview_fields(self.root, self.mapping)
        by_label = {s["label"]: s for s in specs}
        self.assertEqual(by_label["Version"]["kind"], "int")
        self.assertEqual(by_label["SaveName"]["kind"], "string")
        self.assertEqual(by_label["SaveName"]["display"], "Test Save")
        self.assertEqual(by_label["TotalPlayTime"]["pointer"], "/<h0/Lg8")
        self.assertEqual(by_label["GameMode"]["display"], "Normal")

    def test_player_fields_include_currencies(self):
        specs = se.player_fields(self.root, self.mapping)
        labels = [s["label"] for s in specs]
        for expected in ("Units", "Nanites", "Health", "Shield"):
            self.assertIn(expected, labels)
        self.assertTrue(any(label.startswith("Quicksilver") for label in labels))
        units = next(s for s in specs if s["friendly"] == "Units")
        self.assertEqual(units["kind"], "currency")
        self.assertEqual(units["display"], "12345")
        shield = next(s for s in specs if s["friendly"] == "Shield")
        self.assertEqual(shield["kind"], "float")
        self.assertEqual(shield["display"], "1.50e+02")

    def test_currency_edit_converts_to_signed_storage(self):
        specs = se.player_fields(self.root, self.mapping)
        units = next(s for s in specs if s["friendly"] == "Units")
        updated, changes = se.apply_field_specs(self.root, [units], ["4,000,000,000"])
        self.assertEqual(len(changes), 1)
        self.assertEqual(se.pointer_get(updated, units["pointer"]), -294967296)
        self.assertEqual(se.dump_document(updated, indent=None).count("-294967296"), 1)
        refreshed = next(s for s in se.player_fields(updated, self.mapping) if s["friendly"] == "Units")
        self.assertEqual(refreshed["display"], "4000000000")
        with self.assertRaises(se.FieldEditError):
            se.apply_field_specs(self.root, [units], ["4294967296"])
        with self.assertRaises(se.FieldEditError):
            se.apply_field_specs(self.root, [units], ["-5"])
        with self.assertRaises(se.FieldEditError):
            se.apply_field_specs(self.root, [units], ["abc"])

    def test_apply_field_specs_validates_all_before_changing(self):
        specs = ([s for s in se.player_fields(self.root, self.mapping) if s["friendly"] == "Units"]
                 + [s for s in se.player_fields(self.root, self.mapping) if s["friendly"] == "Nanites"])
        with self.assertRaises(se.FieldEditError):
            se.apply_field_specs(self.root, specs, ["1", "not-a-number"])
        self.assertEqual(self.root["vLc"]["6f="]["wGS"], 12345)
        self.assertEqual(len(se.apply_field_specs(self.root, specs, ["12345", "500"])[1]), 0)

    def test_float_edit_keeps_exact_text_and_is_json_safe(self):
        root = {"v": 1.25}
        spec = se.make_field_spec(root["v"], "/v", "Value")
        updated, changes = se.apply_field_specs(root, [spec], ["2.500"])
        self.assertEqual(len(changes), 1)
        self.assertEqual(se.dump_document(updated, indent=None), '{"v":2.500}')
        for bad in ("1.", ".5", "01", "NaN", "inf", "1e9999"):
            with self.subTest(bad=bad):
                with self.assertRaises(se.FieldEditError):
                    se.apply_field_specs(root, [spec], [bad])
        # Unedited RawFloat text survives formatting and dumping.
        raw = '{"v": 1.2500}'
        parsed = se.parse_document(raw)
        self.assertEqual(se.format_document(raw), '{\n  "v": 1.2500\n}\n')

    def test_record_lists_and_inventories(self):
        records = {item["id"]: item for item in se.record_lists(self.root, self.mapping)}
        self.assertEqual(records["starships"]["records"][0]["pointer"], "/vLc/6f=/@Cs/0")
        self.assertEqual(records["settlements"]["pointer"], "/vLc/6f=/GQA")
        inventories = se.inventory_lists(self.root, self.mapping)
        self.assertEqual(len(inventories), 1)
        inv = inventories[0]
        self.assertEqual(inv["title"], "Inventory")
        self.assertEqual(inv["pointer"], "/vLc/6f=/;l5")
        self.assertEqual(len(inv["slots"]), 2)
        self.assertIn("FUEL1", se.slot_label(self.mapping, inv["slots"][0], 0))
        self.assertIn("empty", se.slot_label(self.mapping, inv["slots"][1], 1))
        fields = se.inventory_fields(inv, 0, self.mapping)
        pointers = {f["pointer"] for f in fields}
        self.assertIn("/vLc/6f=/;l5/:No/0/b2n", pointers)
        self.assertIn("/vLc/6f=/;l5/:No/0/1o9", pointers)
        amount = next(f for f in fields if f["pointer"].endswith("/1o9"))
        self.assertEqual(amount["display"], "10")

    def test_summarize_document(self):
        text = se.summarize_document(self.root, self.mapping, {"label": "Test container", "size": 99})
        self.assertIn("No Man's Sky save layout: yes", text)
        self.assertIn("Units: 12,345", text)
        self.assertIn("Starships: 2 record(s)", text)
        self.assertIn("Inventory (2 slots)", text)
        plain = se.summarize_document({"hello": "world"}, self.mapping)
        self.assertIn("No Man's Sky save layout: not detected", plain)


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.root = make_save()
        self.mapping = se.default_key_map()

    def _rows(self, root=None):
        rows, _truncated = se.iter_nodes(root if root is not None else self.root, self.mapping)
        return {row["pointer"]: row for row in rows}

    def test_tree_rows_use_readable_labels(self):
        rows = self._rows()
        self.assertEqual(rows[""]["key"], "Root")
        self.assertEqual(rows["/vLc/6f="]["label"], "PlayerStateData")
        self.assertEqual(rows["/vLc/6f=/wGS"]["label"], "Units")
        self.assertEqual(rows["/vLc/6f="]["type"], "object")
        self.assertEqual(rows["/vLc/6f=/@Cs"]["type"], "array")
        self.assertEqual(rows["/vLc/6f=/@Cs/0"]["label"], "[0]")

    def test_set_node_value_keeps_type(self):
        rows = self._rows()
        units_ptr = next(p for p, r in rows.items() if r["label"] == "Units")
        root, value = se.set_node_value(self.root, units_ptr, "777")
        self.assertEqual(value, 777)
        self.assertEqual(se.pointer_get(root, units_ptr), 777)
        float_root = se.parse_document('{"kLc": 1.50e+02}')
        self.assertEqual(se.node_editor_text(float_root["kLc"]), "1.50e+02")
        root2, _value = se.set_node_value(float_root, "/kLc", "3.250")
        self.assertEqual(se.dump_document(root2, indent=None), '{"kLc":3.250}')
        bool_root = se.parse_document('{"flag": false}')
        root3, _ = se.set_node_value(bool_root, "/flag", "true")
        self.assertIs(root3["flag"], True)
        with self.assertRaises(se.FieldEditError):
            se.set_node_value(bool_root, "/flag", "yes")

    def test_set_node_value_rejects_bad_text(self):
        with self.assertRaises(se.FieldEditError):
            se.set_node_value(self.root, "/vLc/6f=/wGS", "not a number")
        with self.assertRaises(se.FieldEditError):
            se.set_node_value(self.root, "/vLc/6f=/@Cs", "{}")
        with self.assertRaises(se.FieldEditError):
            se.set_node_value(self.root, "/missing", "1")

    def test_rename_add_and_delete(self):
        root, new_ptr = se.rename_node_key(self.root, "/vLc/6f=/ExtraField", "RenamedField")
        self.assertEqual(new_ptr, "/vLc/6f=/RenamedField")
        self.assertIn("RenamedField", root["vLc"]["6f="])
        self.assertNotIn("ExtraField", root["vLc"]["6f="])
        with self.assertRaises(se.FieldEditError):
            se.rename_node_key(root, "/vLc/6f=/RenamedField", "wGS")
        with self.assertRaises(se.FieldEditError):
            se.rename_node_key(root, "", "root")
        root2, child_ptr = se.add_child_node(root, "/vLc/6f=/RenamedField", "added", '{"x": [1, 2]}')
        self.assertEqual(child_ptr, "/vLc/6f=/RenamedField/added")
        self.assertEqual(root2["vLc"]["6f="]["RenamedField"]["added"], {"x": [1, 2]})
        root3, list_ptr = se.add_child_node(root2, "/vLc/6f=/@Cs", "", "{}")
        self.assertEqual(list_ptr, "/vLc/6f=/@Cs/2")
        self.assertEqual(len(root3["vLc"]["6f="]["@Cs"]), 3)
        with self.assertRaises(se.FieldEditError):
            se.add_child_node(root, "/vLc/6f=/wGS", "x", "1")
        with self.assertRaises(se.FieldEditError):
            se.add_child_node(root, "/vLc/6f=/GQA/0", "3?K", "1")
        root4 = se.delete_node(root3, "/vLc/6f=/@Cs/2")
        self.assertEqual(len(root4["vLc"]["6f="]["@Cs"]), 2)
        with self.assertRaises(se.FieldEditError):
            se.delete_node(root4, "")
        with self.assertRaises(se.FieldEditError):
            se.add_child_node(root, "/vLc/6f=/RenamedField", "bad", "{broken")
        self.assertEqual(se.iter_nodes(root[0] if isinstance(root, tuple) else root)[0][0]["pointer"], "")


class SaveFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-editor-"))
        self.root = make_save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_roundtrip_saves_for_all_formats(self):
        cases = [
            ("hgsv2", "slot.hg", "latin-1", True),
            ("nms_lz4", "data", "latin-1", True),
            ("raw_lz4", "block.hg", "latin-1", True),
            ("plain", "plain.dat", "latin-1", True),
            ("json", "save.json", "utf-8", False),
        ]
        for fmt, name, encoding, had_nul in cases:
            with self.subTest(fmt=fmt):
                path = self.tmp / name
                meta = {"format": fmt, "encoding": encoding, "had_nul": had_nul, "label": fmt}
                original_text = se.dump_document(self.root, indent=None)
                path.write_bytes(save_codec.encode_blob(original_text, meta))
                original_bytes = path.read_bytes()
                info = se.read_save_file(path)
                self.assertEqual(info["format"], fmt)
                self.assertEqual(se.parse_document(info["text"])["F2P"], 4231)
                edited_root = se.parse_document(info["text"])
                edited_root["vLc"]["6f="]["wGS"] = 999999
                edited_text = se.dump_document(edited_root, indent=2)
                backup_root = self.tmp / ("backup-" + fmt)
                result = se.save_text_file(path, edited_text, info["meta"], backup_root=backup_root)
                self.assertTrue(result["written"])
                self.assertFalse(result["unchanged"])
                self.assertTrue(Path(result["backup"]).is_file())
                self.assertEqual(Path(result["backup"]).read_bytes(), original_bytes)
                self.assertEqual(Path(result["backup"]).parent, backup_root)
                reread = save_codec.decode_file(path)
                self.assertEqual(reread["format"], fmt)
                self.assertEqual(se.parse_document(reread["text"])["vLc"]["6f="]["wGS"], 999999)
                if fmt == "json":
                    self.assertTrue(path.read_text(encoding="utf-8").startswith("{\n  "))
                else:
                    self.assertEqual(len(path.read_bytes()), result["bytes"])
                backups_before = sorted(backup_root.iterdir())
                again = se.save_text_file(path, edited_text, info["meta"], backup_root=backup_root)
                self.assertFalse(again["written"])
                self.assertTrue(again["unchanged"])
                self.assertEqual(sorted(backup_root.iterdir()), backups_before)
                info_after = se.read_save_file(path)
                self.assertEqual(info_after["format"], fmt)
                self.assertEqual(se.parse_document(info_after["text"])["vLc"]["6f="]["wGS"], 999999)

    def test_invalid_json_is_rejected_and_original_is_kept(self):
        path = self.tmp / "data"
        meta = {"format": "nms_lz4", "encoding": "latin-1", "had_nul": True, "label": "nms"}
        path.write_bytes(save_codec.encode_blob(se.dump_document(self.root, indent=None), meta))
        original = path.read_bytes()
        backup_root = self.tmp / "bak"
        with self.assertRaises(JsonValidationError):
            se.save_text_file(path, '{"broken":', meta, backup_root=backup_root)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(backup_root.exists())
        with self.assertRaises(JsonValidationError):
            se.save_text_file(path, '{"a": 1, "a": 2}', meta, backup_root=backup_root)
        self.assertEqual(path.read_bytes(), original)

    def test_encoding_error_keeps_original(self):
        path = self.tmp / "slot.hg"
        meta = {"format": "hgsv2", "encoding": "latin-1", "had_nul": True, "label": "x"}
        path.write_bytes(save_codec.encode_blob(se.dump_document(self.root, indent=None), meta))
        original = path.read_bytes()
        with self.assertRaises(save_codec.SaveFormatError):
            se.save_text_file(path, '{"name":"\U0001f680"}', meta, backup_root=self.tmp / "bak")
        self.assertEqual(path.read_bytes(), original)

    def test_new_file_save_and_guess_meta(self):
        path = self.tmp / "new_save.hg"
        result = se.save_text_file(path, se.dump_document(self.root, indent=2), None)
        self.assertTrue(result["written"])
        self.assertIsNone(result["backup"])
        info = se.read_save_file(path)
        self.assertEqual(info["format"], "nms_lz4")
        self.assertEqual(se.parse_document(info["text"])["F2P"], 4231)
        json_path = self.tmp / "new.json"
        result = se.save_text_file(json_path, se.dump_document(self.root, indent=None), None)
        self.assertEqual(result["meta"]["format"], "json")
        self.assertEqual(se.read_save_file(json_path)["format"], "json")
        self.assertTrue((self.tmp / "new.json").read_text(encoding="utf-8").startswith("{\n  "))

    def test_read_save_file_rejects_non_json_payload(self):
        path = self.tmp / "bad.hg"
        path.write_bytes(save_codec.encode_blob("not json at all", {"format": "hgsv2"}))
        with self.assertRaises(save_codec.SaveFormatError):
            se.read_save_file(path)


if __name__ == "__main__":
    unittest.main()
