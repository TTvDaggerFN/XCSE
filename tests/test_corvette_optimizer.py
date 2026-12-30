"""Tests for Tazmd NMS Corvette Optimizer ship file export/import.

These tests use synthetic saves and synthetic Optimizer files built from the
mapping tables and file layout of the public Tazmd NMS Corvette Optimizer 2.1.1
release. They do not use a real No Man's Sky save, the Windows Optimizer app or
a real game/cloud flow.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from xbox_save_editor import corvette_optimizer as co
from xbox_save_editor import save_editor as se


def _ship_record(name: str, seed: int) -> dict:
    return {
        "NKm": name,
        "NTx": {"93M": f"MODELS/{name}.SCENE.MBIN", "@EL": ["^", seed]},
        ";l5": {"pMa": {"=Tb": 8, "N9>": 10, ":No": []}},
        "FA8": {"=Tb": 5, "N9>": 6, ":No": []},
    }


def _object(object_id: str, timestamp: int, user_data: int, position: list | None = None) -> dict:
    return {
        "r<7": object_id,
        "b1:": timestamp,
        "CVX": user_data,
        "wMC": position if position is not None else [0.0, 0.0, 0.0],
        "wJ0": [0.0, 1.0, 0.0],
        "aNu": [0.0, 0.0, 1.0],
    }


def make_save() -> dict:
    """A synthetic No Man's Sky save with four ship slots in raw game keys."""
    player = {
        "@Cs": [
            _ship_record("Radiant Pillar", 111),
            _ship_record("Old Corvette", 222),
            _ship_record("Shuttle", 333),
            {},
        ],
        "F?0": [
            {
                "h4X": 8, "BpT": 8, "CVX": 0, "NKm": "Radiant Pillar",
                "peI": {"DPp": "PlayerShipBase"},
                "wMC": [1.0, 2.0, 3.0],
                "J=S": "builder-0", "vyN": "Builder Zero", "C0j": "token-0",
                "@ZJ": [
                    _object("^U_PARAGON", 10, 0, [se.RawFloat("1.50e+00"), 2.0, 3.0]),
                    _object("^B_TUR_D", 11, 99, [1.0, 2.0, 3.0]),
                ],
            },
            {
                "h4X": 7, "BpT": 6, "CVX": 1, "NKm": "Old Corvette",
                "peI": {"DPp": "PlayerShipBase"},
                "wMC": [9.0, 8.0, 7.0],
                "J=S": "keep", "vyN": "keeper", "C0j": "token-1",
                "@ZJ": [_object("^OLD_OBJ", 1, 0, [4.0, 5.0, 6.0])],
            },
            {
                "h4X": 8, "CVX": 0, "NKm": "Home",
                "peI": {"DPp": "HomePlanetBase"},
                "wMC": [5.0, 5.0, 5.0],
                "@ZJ": [{"r<7": "^WALL"}],
            },
        ],
    }
    return {
        "F2P": 4231,
        "XTp": "Base",
        "vLc": {"6f=": player},
        "<h0": {"Pk4": "Synthetic Save"},
    }


def make_friendly_save() -> dict:
    """A small synthetic save using readable keys instead of raw game keys."""
    return {
        "BaseContext": {
            "PlayerStateData": {
                "ShipOwnership": [{
                    "Name": "Friendly",
                    "Resource": {"Filename": "MODELS/FRIENDLY.SCENE.MBIN", "Seed": ["^", 7]},
                    "Inventory": {"Slots": []},
                    "FA8": {"Slots": []},
                }],
                "PersistentPlayerBases": [{
                    "UserData": 0,
                    "Name": "Friendly",
                    "BaseType": {"PersistentBaseTypes": "PlayerShipBase"},
                    "BaseVersion": 8,
                    "Position": [1.0, 2.0, 3.0],
                    "Objects": [{"ObjectID": "^F_OLD", "Timestamp": 1}],
                }],
            }
        }
    }


def _all_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _all_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _all_keys(child)


class CorvetteMapTests(unittest.TestCase):
    def test_mapper_tables_and_reverse_maps(self):
        self.assertEqual(len(co.MAPPER), 57)
        self.assertEqual(len(co.MAPPER_SO), 60)
        self.assertEqual(co.MAPPER["@ZJ"], "Objects")
        self.assertEqual(co.MAPPER["CVX"], "UserData")
        self.assertEqual(co.MAPPER_REVERSE["Objects"], "@ZJ")
        self.assertEqual(co.MAPPER_REVERSE["UserData"], "CVX")
        self.assertEqual(co.MAPPER_SO["FA8"], "FA8")
        self.assertEqual(co.MAPPER_SO["NKm"], "Name")
        self.assertEqual(co.MAPPER_SO_REVERSE["Seed"], "@EL")
        self.assertEqual(co.MAPPER_SO_REVERSE["Position"], "Ps4")
        self.assertEqual(co.MAPPER_SO_REVERSE["Location"], "YTa")
        self.assertEqual(co.MAPPER_SO["@ui"], "Seed")
        self.assertEqual(co.MAPPER_SO[">fW"], "Location")

    def test_mapping_helpers_map_raw_and_readable_trees(self):
        raw_base = {"@ZJ": [{"r<7": "X", "CVX": 1}]}
        mapped = co.map_to_optimizer(raw_base)
        self.assertEqual(mapped, {"Objects": [{"ObjectID": "X", "UserData": 1}]})
        self.assertEqual(co.map_to_raw(mapped), raw_base)
        self.assertEqual(co.map_to_raw({"ObjectID": "X", "Unknown": 5}), {"r<7": "X", "Unknown": 5})
        self.assertEqual(co.map_ship_to_optimizer({"NKm": "A", "FA8": []}), {"Name": "A", "FA8": []})
        self.assertEqual(co.map_ship_to_raw({"Name": "A", "FA8": []}), {"NKm": "A", "FA8": []})
        self.assertEqual(co.safe_file_name('A/B:C*?"<>|'), "A_B_C______")
        self.assertEqual(co.safe_file_name("  ...  "), "Corvette")


class ShipSlotTests(unittest.TestCase):
    def test_ship_slots_match_corvette_bases_and_names(self):
        root = make_save()
        slots = co.ship_slots(root)
        self.assertEqual(len(slots), 4)
        self.assertEqual(slots[0]["name"], "Radiant Pillar")
        self.assertTrue(slots[0]["has_corvette_base"])
        self.assertEqual(slots[0]["base_index"], 0)
        self.assertEqual(slots[0]["base_type"], "PlayerShipBase")
        self.assertEqual(slots[0]["object_count"], 2)
        self.assertEqual(slots[0]["pointer"], "/vLc/6f=/@Cs/0")
        self.assertEqual(slots[0]["base_pointer"], "/vLc/6f=/F?0/0")
        self.assertIn("Corvette build", slots[0]["label"])
        self.assertEqual(slots[1]["name"], "Old Corvette")
        self.assertEqual(slots[1]["base_index"], 1)
        self.assertEqual(slots[1]["object_count"], 1)
        self.assertTrue(slots[1]["has_corvette_base"])
        self.assertTrue(slots[2]["has_ship"])
        self.assertFalse(slots[2]["has_base"])
        self.assertFalse(slots[2]["has_corvette_base"])
        self.assertIsNone(slots[2]["base_index"])
        self.assertIn("no Corvette build", slots[2]["label"])
        self.assertFalse(slots[3]["has_ship"])
        self.assertFalse(slots[3]["has_base"])
        self.assertEqual(slots[3]["label"], "#4: (empty slot)")

    def test_ship_slots_on_friendly_keys_and_non_nms_document(self):
        slots = co.ship_slots(make_friendly_save())
        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0]["name"], "Friendly")
        self.assertTrue(slots[0]["has_corvette_base"])
        self.assertEqual(slots[0]["object_count"], 1)
        self.assertEqual(slots[0]["pointer"], "/BaseContext/PlayerStateData/ShipOwnership/0")
        self.assertEqual(slots[0]["base_pointer"], "/BaseContext/PlayerStateData/PersistentPlayerBases/0")
        self.assertEqual(co.ship_slots({}), [])


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.root = make_save()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_nmscorv_layout_and_mapping(self):
        target = self.dir / "Radiant.nmscorv"
        result = co.export_ship(self.root, 0, target)
        self.assertEqual(result["format"], "nmscorv")
        self.assertEqual(result["ship_slot"], 1)
        self.assertEqual(result["ship_name"], "Radiant Pillar")
        self.assertEqual(result["object_count"], 2)
        self.assertTrue(result["written"])
        self.assertFalse(result["unchanged"])
        self.assertIsNone(result["backup"])
        text = target.read_text(encoding="utf-8")
        self.assertIn("1.50e+00", text, "RawFloat text must be preserved in the export")
        doc = se.parse_document(text)
        self.assertEqual(list(doc.keys()),
                         ["Ship", "Base", "CharacterCustomisationData", "UsesLegacyColours"])
        self.assertIs(doc["UsesLegacyColours"], False)
        self.assertEqual(doc["CharacterCustomisationData"], co.CHARACTER_CUSTOMISATION_DATA)

        ship = doc["Ship"]
        self.assertEqual(ship["Name"], "Radiant Pillar")
        self.assertIn("VehicleCargo", ship)
        self.assertNotIn("FA8", ship)
        self.assertIn("Resource", ship)
        self.assertIn("Inventory", ship)
        self.assertEqual(ship["Resource"]["Filename"], "MODELS/Radiant Pillar.SCENE.MBIN")
        self.assertNotIn("NKm", ship)
        self.assertNotIn("NTx", ship)
        self.assertNotIn(";l5", ship)

        base = doc["Base"]
        self.assertEqual(base["Name"], "Radiant Pillar")
        self.assertEqual(base["UserData"], 0)
        self.assertEqual(base["BaseType"], {"PersistentBaseTypes": "PlayerShipBase"})
        self.assertEqual(base["Objects"][0]["ObjectID"], "^U_PARAGON")
        self.assertEqual(base["Objects"][0]["Timestamp"], 10)
        self.assertEqual(base["Objects"][1]["UserData"], 99)
        for key in _all_keys(ship):
            self.assertNotIn(key, co._MAPPER_SO_RAW_ONLY)
        for key in _all_keys(base):
            self.assertNotIn(key, co._MAPPER_RAW_ONLY)

    def test_export_nmsship_zip_entries(self):
        target = self.dir / "Radiant.nmsship"
        result = co.export_ship(self.root, 0, target)
        self.assertEqual(result["format"], "nmsship")
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(set(archive.namelist()), {"objects.json", "so.json", "ccd.json"})
            objects = se.parse_document(archive.read("objects.json").decode("utf-8-sig"))
            so = se.parse_document(archive.read("so.json").decode("utf-8-sig"))
            ccd = se.parse_document(archive.read("ccd.json").decode("utf-8-sig"))
        self.assertEqual(len(objects), 2)
        self.assertEqual(objects[0]["ObjectID"], "^U_PARAGON")
        self.assertEqual(so["Name"], "Radiant Pillar")
        self.assertIn("FA8", so)
        self.assertNotIn("VehicleCargo", so)
        self.assertIn("Inventory", so)
        for key in _all_keys(objects):
            self.assertNotIn(key, co._MAPPER_RAW_ONLY)
        for key in _all_keys(so):
            self.assertNotIn(key, co._MAPPER_SO_RAW_ONLY)
        self.assertEqual(ccd, co.CHARACTER_CUSTOMISATION_DATA)

    def test_export_so_ship_ownership_only(self):
        target = self.dir / "Shuttle.so"
        result = co.export_ship(self.root, 2, target)
        self.assertEqual(result["format"], "so")
        self.assertEqual(result["ship_name"], "Shuttle")
        doc = se.parse_document(target.read_text(encoding="utf-8"))
        self.assertEqual(doc["Name"], "Shuttle")
        self.assertIn("Inventory", doc)
        self.assertIn("FA8", doc)
        self.assertNotIn("Objects", doc)
        self.assertNotIn("VehicleCargo", doc)
        self.assertNotIn("NKm", doc)
        for key in _all_keys(doc):
            self.assertNotIn(key, co._MAPPER_SO_RAW_ONLY)

    def test_export_non_corvette_and_empty_slot_refusals(self):
        with self.assertRaises(co.CorvetteError):
            co.export_ship(self.root, 2, self.dir / "Shuttle.nmscorv")
        with self.assertRaises(co.CorvetteError):
            co.export_ship(self.root, 2, self.dir / "Shuttle.nmsship")
        with self.assertRaises(co.CorvetteError):
            co.export_ship(self.root, 3, self.dir / "Empty.so")
        with self.assertRaises(co.CorvetteError):
            co.export_ship(self.root, 0, self.dir / "Radiant.json")
        for bad in (-1, 4, True, "0"):
            with self.assertRaises(co.CorvetteError):
                co.export_ship(self.root, bad, self.dir / "Bad.so")
        with self.assertRaises(co.CorvetteError):
            co.export_ship({"F2P": 1}, 0, self.dir / "Bad.so")
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_export_backs_up_existing_target_and_skips_identical_rewrite(self):
        target = self.dir / "Radiant.nmscorv"
        target.write_bytes(b"old export")
        backup_root = self.dir / "backups"
        result = co.export_ship(self.root, 0, target, backup_root=backup_root)
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        backup = Path(result["backup"])
        self.assertEqual(backup.parent, backup_root)
        self.assertEqual(backup.read_bytes(), b"old export")
        exported_bytes = target.read_bytes()
        self.assertTrue(exported_bytes.startswith(b"{"))
        again = co.export_ship(self.root, 0, target, backup_root=backup_root)
        self.assertFalse(again["written"])
        self.assertTrue(again["unchanged"])
        self.assertIsNone(again["backup"])
        self.assertEqual(target.read_bytes(), exported_bytes)
        self.assertEqual(len(list(backup_root.iterdir())), 1)


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.root = make_save()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_nmscorv_from_nmscorv_and_json_extension(self):
        target = self.dir / "Radiant.nmscorv"
        co.export_ship(self.root, 0, target)
        incoming = co.load_ship_file(target)
        self.assertEqual(incoming["format"], "nmscorv")
        self.assertEqual(incoming["name"], "Radiant Pillar")
        self.assertNotIn("VehicleCargo", incoming["ship"])
        self.assertIn("FA8", incoming["ship"])
        self.assertEqual(len(incoming["objects"]), 2)
        self.assertEqual(incoming["objects"][0]["ObjectID"], "^U_PARAGON")
        self.assertFalse(incoming["ship_raw"])
        self.assertFalse(incoming["objects_raw"])
        self.assertEqual(incoming["uses_legacy_colours"], False)
        renamed = self.dir / "Radiant-lib.json"
        renamed.write_bytes(target.read_bytes())
        self.assertEqual(co.load_ship_file(renamed)["format"], "nmscorv")

    def test_load_objects_array_full_base_so_and_nmsship(self):
        raw_objects = self.dir / "objects-array.json"
        raw_objects.write_text(json.dumps([{"ObjectID": "X", "Position": [1.0, 2.0, 3.0]}]), encoding="utf-8")
        incoming = co.load_ship_file(raw_objects)
        self.assertEqual(incoming["format"], "objects")
        self.assertEqual(incoming["objects"], [{"ObjectID": "X", "Position": [1.0, 2.0, 3.0]}])
        self.assertEqual(incoming["name"], "")

        single = self.dir / "single-object.json"
        single.write_text(json.dumps({"ObjectID": "Y", "Timestamp": 5}), encoding="utf-8")
        incoming_single = co.load_ship_file(single)
        self.assertEqual(incoming_single["format"], "objects")
        self.assertEqual(incoming_single["objects"], [{"ObjectID": "Y", "Timestamp": 5}])

        full_base = self.dir / "full-base.json"
        full_base.write_text(json.dumps({
            "BaseVersion": 8, "BaseType": {"PersistentBaseTypes": "PlayerShipBase"},
            "Name": "Base Name", "Objects": [{"ObjectID": "Z"}],
        }), encoding="utf-8")
        incoming_base = co.load_ship_file(full_base)
        self.assertEqual(incoming_base["format"], "full_base")
        self.assertEqual(incoming_base["name"], "Base Name")
        self.assertEqual(incoming_base["objects"], [{"ObjectID": "Z"}])

        so_path = self.dir / "Shuttle.so"
        co.export_ship(self.root, 2, so_path)
        incoming_so = co.load_ship_file(so_path)
        self.assertEqual(incoming_so["format"], "so")
        self.assertEqual(incoming_so["name"], "Shuttle")
        self.assertIsNone(incoming_so["objects"])
        self.assertTrue(incoming_so["ship"])

        nmsship_path = self.dir / "Radiant.nmsship"
        co.export_ship(self.root, 0, nmsship_path)
        incoming_zip = co.load_ship_file(nmsship_path)
        self.assertEqual(incoming_zip["format"], "nmsship")
        self.assertEqual(incoming_zip["name"], "Radiant Pillar")
        self.assertEqual(len(incoming_zip["objects"]), 2)
        self.assertEqual(incoming_zip["ship"]["Name"], "Radiant Pillar")
        self.assertIsNone(incoming_zip["base"])

    def test_load_nmsship_without_so_json_and_raw_keys(self):
        package = self.dir / "objects-only.nmsship"
        with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("objects.json", json.dumps([{"r<7": "^RAW", "wMC": [1.0, 2.0, 3.0]}]))
        incoming = co.load_ship_file(package)
        self.assertEqual(incoming["format"], "nmsship")
        self.assertIsNone(incoming["ship"])
        self.assertEqual(incoming["name"], "")
        self.assertTrue(incoming["objects_raw"])
        self.assertEqual(incoming["objects"][0]["r<7"], "^RAW")

    def test_load_rejects_bad_files_with_clear_errors(self):
        missing = self.dir / "missing.nmscorv"
        with self.assertRaisesRegex(co.CorvetteError, "Cannot read ship file"):
            co.load_ship_file(missing)

        empty = self.dir / "empty.json"
        empty.write_bytes(b"")
        with self.assertRaisesRegex(co.CorvetteError, "empty"):
            co.load_ship_file(empty)

        bad_json = self.dir / "bad.json"
        bad_json.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(co.CorvetteError, "Invalid JSON"):
            co.load_ship_file(bad_json)

        not_zip = self.dir / "fake.nmsship"
        not_zip.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(co.CorvetteError, "not a ZIP"):
            co.load_ship_file(not_zip)

        no_objects = self.dir / "no-objects.nmsship"
        with zipfile.ZipFile(no_objects, "w") as archive:
            archive.writestr("so.json", "{}")
        with self.assertRaisesRegex(co.CorvetteError, "objects.json not found"):
            co.load_ship_file(no_objects)

        bad_objects = self.dir / "bad-objects.nmsship"
        with zipfile.ZipFile(bad_objects, "w") as archive:
            archive.writestr("objects.json", "{\"Objects\": \"not a list\"}")
        with self.assertRaises(co.CorvetteError):
            co.load_ship_file(bad_objects)

        bad_so = self.dir / "bad-so.nmsship"
        with zipfile.ZipFile(bad_so, "w") as archive:
            archive.writestr("objects.json", "[]")
            archive.writestr("so.json", "[]")
        with self.assertRaises(co.CorvetteError):
            co.load_ship_file(bad_so)

        bad_nmscorv = self.dir / "bad.nmscorv"
        bad_nmscorv.write_text(json.dumps({"Ship": {}, "Base": {}}), encoding="utf-8")
        with self.assertRaisesRegex(co.CorvetteError, "Base.Objects"):
            co.load_ship_file(bad_nmscorv)

        unknown = self.dir / "unknown.json"
        unknown.write_text(json.dumps({"Something": 1}), encoding="utf-8")
        with self.assertRaisesRegex(co.CorvetteError, "Unsupported ship file"):
            co.load_ship_file(unknown)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.root = make_save()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_nmscorv_replaces_build_and_ownership_and_preserves_target_base(self):
        target = self.dir / "Radiant.nmscorv"
        co.export_ship(self.root, 0, target)
        before = copy.deepcopy(self.root)
        updated, info = co.import_ship_file(self.root, 1, target)
        self.assertEqual(self.root, before, "the input save must not be mutated")
        self.assertEqual(info["format"], "nmscorv")
        self.assertEqual(info["ship_slot"], 2)
        self.assertEqual(info["ship_name"], "Radiant Pillar")
        self.assertTrue(info["objects_replaced"])
        self.assertEqual(info["object_count"], 2)
        self.assertTrue(info["ownership_replaced"])
        self.assertTrue(info["base_name_updated"])

        player = updated["vLc"]["6f="]
        ships = player["@Cs"]
        bases = player["F?0"]
        self.assertEqual(len(bases), 3)
        self.assertEqual(len(ships), 4)
        # Target ownership is replaced with raw-key ship data.
        self.assertEqual(ships[1]["NKm"], "Radiant Pillar")
        self.assertEqual(ships[1]["NTx"]["93M"], "MODELS/Radiant Pillar.SCENE.MBIN")
        self.assertEqual(ships[1]["NTx"]["@EL"], ["^", 111])
        self.assertIn(";l5", ships[1])
        self.assertIn("FA8", ships[1])
        for key in _all_keys(ships[1]):
            self.assertNotIn(key, {"Name", "Resource", "Inventory", "InventoryLayout"})
        # Target base keeps UserData, type, position and metadata; objects and name change.
        base = bases[1]
        self.assertEqual(base["CVX"], 1)
        self.assertEqual(base["peI"], {"DPp": "PlayerShipBase"})
        self.assertEqual(base["wMC"], [9.0, 8.0, 7.0])
        self.assertEqual(base["h4X"], 7)
        self.assertEqual(base["BpT"], 6)
        self.assertEqual(base["J=S"], "keep")
        self.assertEqual(base["vyN"], "keeper")
        self.assertEqual(base["C0j"], "token-1")
        self.assertEqual(base["NKm"], "Radiant Pillar")
        self.assertEqual(len(base["@ZJ"]), 2)
        self.assertEqual([item["r<7"] for item in base["@ZJ"]], ["^U_PARAGON", "^B_TUR_D"])
        self.assertEqual(base["@ZJ"][0]["CVX"], 0)
        self.assertEqual(base["@ZJ"][1]["CVX"], 99)
        for key in _all_keys(base):
            self.assertNotIn(key, {"Name", "ObjectID", "Timestamp", "Position", "Up", "At",
                                   "UserData", "Objects", "BaseType", "PersistentBaseTypes"})
        # Other slots and bases are unchanged.
        self.assertEqual(ships[0], before["vLc"]["6f="]["@Cs"][0])
        self.assertEqual(bases[0], before["vLc"]["6f="]["F?0"][0])
        self.assertEqual(bases[2], before["vLc"]["6f="]["F?0"][2])

    def test_import_nmsship_replaces_build_and_ownership(self):
        target = self.dir / "Radiant.nmsship"
        co.export_ship(self.root, 0, target)
        updated, info = co.import_ship_file(self.root, 1, target)
        self.assertTrue(info["objects_replaced"])
        self.assertTrue(info["ownership_replaced"])
        self.assertEqual(info["ship_name"], "Radiant Pillar")
        player = updated["vLc"]["6f="]
        self.assertEqual(player["@Cs"][1]["NKm"], "Radiant Pillar")
        self.assertIn(";l5", player["@Cs"][1])
        self.assertEqual(player["F?0"][1]["CVX"], 1)
        self.assertEqual(player["F?0"][1]["NKm"], "Radiant Pillar")
        self.assertEqual(len(player["F?0"][1]["@ZJ"]), 2)
        self.assertEqual(player["F?0"][1]["@ZJ"][0]["r<7"], "^U_PARAGON")

    def test_import_nmscorv_name_default_uses_file_stem(self):
        source = self.dir / "Radiant.nmscorv"
        co.export_ship(self.root, 0, source)
        doc = se.parse_document(source.read_text(encoding="utf-8"))
        doc["Ship"]["Name"] = "Default"
        doc["Base"]["Name"] = "Default"
        renamed = self.dir / "My Ship.nmscorv"
        renamed.write_text(se.dump_document(doc, indent=2) + "\n", encoding="utf-8")
        updated, info = co.import_ship_file(self.root, 1, renamed)
        self.assertEqual(info["ship_name"], "My Ship")
        player = updated["vLc"]["6f="]
        self.assertEqual(player["@Cs"][1]["NKm"], "My Ship")
        self.assertEqual(player["F?0"][1]["NKm"], "My Ship")

    def test_import_so_replaces_ownership_only_and_preserves_name(self):
        so_path = self.dir / "Radiant.so"
        co.export_ship(self.root, 0, so_path)
        before_bases = copy.deepcopy(self.root["vLc"]["6f="]["F?0"])
        updated, info = co.import_ship_file(self.root, 2, so_path)
        self.assertEqual(info["format"], "so")
        self.assertFalse(info["objects_replaced"])
        self.assertIsNone(info["object_count"])
        self.assertTrue(info["ownership_replaced"])
        self.assertEqual(info["ship_name"], "Shuttle")
        player = updated["vLc"]["6f="]
        self.assertEqual(player["@Cs"][2]["NKm"], "Shuttle")
        self.assertEqual(player["@Cs"][2]["NTx"]["93M"], "MODELS/Radiant Pillar.SCENE.MBIN")
        self.assertIn(";l5", player["@Cs"][2])
        for key in _all_keys(player["@Cs"][2]):
            self.assertNotIn(key, {"Name", "Resource", "Inventory", "InventoryLayout"})
        self.assertEqual(player["F?0"], before_bases)
        self.assertTrue(any("ownership only" in warning for warning in info["warnings"]))

        shuttle_so = self.dir / "Shuttle.so"
        co.export_ship(self.root, 2, shuttle_so)
        updated_empty, info_empty = co.import_ship_file(self.root, 3, shuttle_so)
        self.assertEqual(info_empty["ship_name"], "Shuttle")
        self.assertTrue(info_empty["ownership_replaced"])
        self.assertFalse(info_empty["objects_replaced"])
        self.assertEqual(updated_empty["vLc"]["6f="]["@Cs"][3]["NKm"], "Shuttle")

    def test_import_objects_json_replaces_objects_only(self):
        objects_path = self.dir / "new-objects.json"
        objects_path.write_text(json.dumps([
            {"ObjectID": "^X_TEST", "Timestamp": 42, "Position": [1.25, 2.0, 3.0], "UserData": 0}
        ]), encoding="utf-8")
        before_ships = copy.deepcopy(self.root["vLc"]["6f="]["@Cs"])
        updated, info = co.import_ship_file(self.root, 0, objects_path)
        self.assertEqual(info["format"], "objects")
        self.assertTrue(info["objects_replaced"])
        self.assertEqual(info["object_count"], 1)
        self.assertFalse(info["ownership_replaced"])
        self.assertFalse(info["base_name_updated"])
        player = updated["vLc"]["6f="]
        self.assertEqual(player["@Cs"], before_ships)
        base = player["F?0"][0]
        self.assertEqual(base["CVX"], 0)
        self.assertEqual(base["NKm"], "Radiant Pillar")
        self.assertEqual(base["wMC"], [1.0, 2.0, 3.0])
        self.assertEqual(base["@ZJ"], [{
            "r<7": "^X_TEST", "b1:": 42, "CVX": 0,
            "wMC": [1.25, 2.0, 3.0],
        }])
        for key in _all_keys(base["@ZJ"]):
            self.assertNotIn(key, {"ObjectID", "Timestamp", "Position", "UserData"})

        raw_path = self.dir / "raw-objects.json"
        raw_path.write_text(json.dumps([{"r<7": "^RAW_OBJ", "Custom": 1}]), encoding="utf-8")
        updated_raw, info_raw = co.import_ship_file(self.root, 0, raw_path)
        self.assertEqual(updated_raw["vLc"]["6f="]["F?0"][0]["@ZJ"], [{"r<7": "^RAW_OBJ", "Custom": 1}])
        self.assertTrue(info_raw["objects_replaced"])

    def test_import_full_base_objects_preserves_target_base_metadata(self):
        full_base = self.dir / "full-base.json"
        full_base.write_text(json.dumps({
            "BaseVersion": 99,
            "BaseType": {"PersistentBaseTypes": "PlayerShipBase"},
            "Name": "From Base",
            "UserData": 99,
            "Objects": [{"ObjectID": "^BASE_OBJ", "Position": [0.0, 0.0, 0.0]}],
        }), encoding="utf-8")
        updated, info = co.import_ship_file(self.root, 1, full_base)
        self.assertEqual(info["format"], "full_base")
        self.assertTrue(info["objects_replaced"])
        self.assertTrue(info["base_name_updated"])
        self.assertFalse(info["ownership_replaced"])
        base = updated["vLc"]["6f="]["F?0"][1]
        self.assertEqual(base["CVX"], 1)
        self.assertEqual(base["h4X"], 7)
        self.assertEqual(base["BpT"], 6)
        self.assertEqual(base["wMC"], [9.0, 8.0, 7.0])
        self.assertEqual(base["NKm"], "From Base")
        self.assertEqual(base["@ZJ"], [{"r<7": "^BASE_OBJ", "wMC": [0.0, 0.0, 0.0]}])

    def test_import_into_friendly_keys_keeps_readable_keys(self):
        source = self.dir / "Radiant.nmscorv"
        co.export_ship(self.root, 0, source)
        friendly = make_friendly_save()
        updated, info = co.import_ship_file(friendly, 0, source)
        self.assertEqual(info["ship_name"], "Radiant Pillar")
        self.assertTrue(info["objects_replaced"])
        self.assertTrue(info["ownership_replaced"])
        player = updated["BaseContext"]["PlayerStateData"]
        ownership = player["ShipOwnership"][0]
        base = player["PersistentPlayerBases"][0]
        self.assertEqual(ownership["Name"], "Radiant Pillar")
        self.assertEqual(ownership["Resource"]["Filename"], "MODELS/Radiant Pillar.SCENE.MBIN")
        self.assertIn("FA8", ownership)
        self.assertIn("Inventory", ownership)
        self.assertEqual(base["UserData"], 0)
        self.assertEqual(base["BaseVersion"], 8)
        self.assertEqual(base["Position"], [1.0, 2.0, 3.0])
        self.assertEqual(base["Name"], "Radiant Pillar")
        self.assertEqual(base["BaseType"], {"PersistentBaseTypes": "PlayerShipBase"})
        self.assertEqual([item["ObjectID"] for item in base["Objects"]], ["^U_PARAGON", "^B_TUR_D"])
        for key in _all_keys(ownership):
            self.assertNotIn(key, co._MAPPER_SO_RAW_ONLY)
        for key in _all_keys(base):
            self.assertNotIn(key, co._MAPPER_RAW_ONLY)

    def test_import_refusals_and_errors(self):
        source = self.dir / "Radiant.nmscorv"
        co.export_ship(self.root, 0, source)
        before = copy.deepcopy(self.root)
        with self.assertRaisesRegex(co.CorvetteError, "no Corvette build"):
            co.import_ship_file(self.root, 2, source)
        with self.assertRaisesRegex(co.CorvetteError, "no Corvette build"):
            co.import_ship_file(self.root, 3, source)
        self.assertEqual(self.root, before)
        with self.assertRaises(co.CorvetteError):
            co.import_ship_file(self.root, -1, source)
        with self.assertRaises(co.CorvetteError):
            co.import_ship_file(self.root, 4, source)
        with self.assertRaises(co.CorvetteError):
            co.import_ship_file({"F2P": 1}, 0, source)
        objects_path = self.dir / "objects.json"
        objects_path.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(co.CorvetteError, "no Corvette build"):
            co.import_ship_file(self.root, 2, objects_path)
        with self.assertRaises(co.CorvetteError):
            co.apply_ship_import(self.root, 0, {"format": "objects", "objects": None, "ship": None})
        with self.assertRaises(co.CorvetteError):
            co.apply_ship_import(self.root, 0, {"format": "objects", "objects": "bad"})


if __name__ == "__main__":
    unittest.main()
