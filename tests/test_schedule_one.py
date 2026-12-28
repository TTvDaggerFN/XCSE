"""Tests for built-in Schedule I save support (JSON files and local discovery)."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from xbox_save_editor import save_editor as se
from xbox_save_editor import schedule_one as s1


def money_data(online=100.0, networth=1501.0, lifetime=50.0, weekly=25.0):
    return {
        "DataType": "MoneyData",
        "DataVersion": 0,
        "GameVersion": "0.3.3f14",
        "OnlineBalance": online,
        "Networth": networth,
        "LifetimeEarnings": lifetime,
        "WeeklyDepositSum": weekly,
    }


def rank_data():
    return {
        "DataType": "RankData",
        "DataVersion": 0,
        "GameVersion": "0.3.3f14",
        "Rank": 0,
        "Tier": 1,
        "XP": 0,
        "TotalXP": 1000,
    }


def time_data():
    return {
        "DataType": "TimeData",
        "DataVersion": 0,
        "GameVersion": "0.3.3f14",
        "TimeOfDay": 728,
        "ElapsedDays": 3,
        "Playtime": 18,
    }


def game_data():
    return {
        "DataType": "GameData",
        "DataVersion": 0,
        "GameVersion": "0.3.3f14",
        "OrganisationName": "Goods Co",
        "Seed": 497841509,
        "Settings": {"ConsoleEnabled": False},
    }


def metadata_data():
    stamp = {"DataType": "DateTimeData", "DataVersion": 0, "GameVersion": "0.3.3f14",
             "Year": 2025, "Month": 4, "Day": 3, "Hour": 13, "Minute": 44, "Second": 33}
    return {
        "DataType": "MetaData",
        "DataVersion": 0,
        "GameVersion": "0.3.3f14",
        "CreationDate": dict(stamp),
        "LastPlayedDate": dict(stamp),
        "CreationVersion": "0.3.3f14",
        "LastSaveVersion": "0.3.3f14",
        "PlayTutorial": False,
    }


def inventory_data(cash=0.0, as_strings=True):
    items = [
        {"DataType": "ItemData", "DataVersion": 0, "GameVersion": "0.3.3f14", "ID": "", "Quantity": 0},
        {"DataType": "CashData", "DataVersion": 0, "GameVersion": "0.3.3f14", "ID": "cash",
         "Quantity": 1, "CashBalance": cash},
    ]
    if as_strings:
        items = [json.dumps(item, separators=(",", ":")) for item in items]
    return {"Items": items}


def write_json(path: Path, data: dict, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":")) if compact else json.dumps(data, indent=4)
    path.write_text(text + "\n", encoding="utf-8")


class LocalSaveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-schedule-one-"))
        self.saves = self.tmp / "Saves"
        self.account = self.saves / "76561198044349284"
        self.slot1 = self.account / "SaveGame_1"
        self.slot2 = self.account / "SaveGame_2"
        write_json(self.slot1 / "Game.json", game_data())
        write_json(self.slot1 / "Money.json", money_data())
        write_json(self.slot1 / "Rank.json", rank_data())
        write_json(self.slot1 / "Time.json", time_data())
        write_json(self.slot1 / "Metadata.json", metadata_data())
        write_json(self.slot1 / "Law.json", {"DataType": "LawData", "DataVersion": 0,
                                             "GameVersion": "0.3.3f14", "LawLevel": 1})
        write_json(self.slot1 / "Players" / "Player_0" / "Inventory.json", inventory_data(42.5))
        write_json(self.slot1 / "Players" / "Player_0" / "Player.json",
                   {"DataType": "PlayerData", "DataVersion": 0, "GameVersion": "0.3.3f14",
                    "IntroCompleted": True})
        second = game_data()
        second["OrganisationName"] = "Second Org"
        second["GameVersion"] = "0.4.0f1"
        write_json(self.slot2 / "Game.json", second)
        write_json(self.slot2 / "Money.json", money_data(online=5.0))
        self.bad_slot = self.account / "SaveGame_6"
        write_json(self.bad_slot / "Game.json", game_data())
        self.empty_slot = self.account / "NotASave"
        self.empty_slot.mkdir(parents=True)
        os.utime(self.slot1 / "Game.json", (1_700_000_000, 1_700_000_000))
        os.utime(self.slot1 / "Metadata.json", (1_700_000_000, 1_700_000_000))
        os.utime(self.slot2 / "Game.json", (1_700_100_000, 1_700_100_000))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_find_local_saves_and_describe(self):
        saves = s1.find_local_saves(self.saves)
        self.assertEqual([s["name"] for s in saves], ["SaveGame_2", "SaveGame_1"])
        by_name = {s["name"]: s for s in saves}
        self.assertEqual(by_name["SaveGame_1"]["organisation"], "Goods Co")
        self.assertEqual(by_name["SaveGame_1"]["game_version"], "0.3.3f14")
        self.assertEqual(by_name["SaveGame_1"]["slot"], 1)
        self.assertEqual(by_name["SaveGame_1"]["account"], "76561198044349284")
        self.assertEqual(by_name["SaveGame_1"]["files"], 8)
        self.assertEqual(s1.find_local_saves(self.slot1)[0]["path"], self.slot1)
        self.assertEqual(s1.find_local_saves(self.tmp / "missing"), [])
        label = s1.describe_slot(by_name["SaveGame_1"])
        self.assertIn("SaveGame_1", label)
        self.assertIn("Goods Co", label)
        self.assertIn("v0.3.3f14", label)
        self.assertIn("JSON file(s)", label)

    def test_slot_folder_and_file_choices(self):
        self.assertEqual(s1.slot_folder(self.slot1), self.slot1)
        self.assertIsNone(s1.slot_folder(self.account))
        self.assertIsNone(s1.slot_folder(self.empty_slot))
        choices = s1.file_choices(self.slot1)
        labels = [c["label"] for c in choices]
        self.assertEqual(labels[:7], ["Money.json", "Rank.json", "Time.json", "Game.json",
                                      "Players/Player_0/Inventory.json", "Players/Player_0/Player.json",
                                      "Metadata.json"])
        self.assertIn("Law.json", labels)
        self.assertTrue(all(c["path"].is_file() for c in choices))
        self.assertTrue(all(c["path"].is_relative_to(self.slot1) for c in choices))

    def test_save_root_uses_override(self):
        old = os.environ.get("XCSE_SCHEDULE_ONE_SAVE_ROOT")
        try:
            os.environ["XCSE_SCHEDULE_ONE_SAVE_ROOT"] = str(self.saves)
            self.assertEqual(s1.save_root(), self.saves)
        finally:
            if old is None:
                os.environ.pop("XCSE_SCHEDULE_ONE_SAVE_ROOT", None)
            else:
                os.environ["XCSE_SCHEDULE_ONE_SAVE_ROOT"] = old


class DocumentTests(unittest.TestCase):
    def test_detect_document_and_file_kind(self):
        self.assertTrue(s1.detect_document(money_data()))
        self.assertTrue(s1.detect_document(rank_data()))
        self.assertTrue(s1.detect_document(time_data()))
        self.assertTrue(s1.detect_document(game_data()))
        self.assertTrue(s1.detect_document(metadata_data()))
        self.assertTrue(s1.detect_document({"DataType": "BusinessData", "DataVersion": 0,
                                            "GameVersion": "0.4.0f1", "PropertyCode": "x"}))
        self.assertTrue(s1.detect_document({"DataType": "CustomType", "DataVersion": 0,
                                            "GameVersion": "0.4.0f1"},
                                           self.tmp_slot_path()))
        self.assertFalse(s1.detect_document({"PlayerStateData": {"Units": 1}}))
        self.assertFalse(s1.detect_document({"hello": "world"}))
        self.assertFalse(s1.detect_document([1, 2, 3]))
        self.assertEqual(s1.file_kind(money_data()), "money")
        self.assertEqual(s1.file_kind(rank_data()), "rank")
        self.assertEqual(s1.file_kind(time_data()), "time")
        self.assertEqual(s1.file_kind(game_data()), "game")
        self.assertEqual(s1.file_kind(metadata_data()), "metadata")
        self.assertEqual(s1.file_kind(inventory_data()), "inventory")
        self.assertEqual(s1.file_kind({"DataType": "BusinessData"}), "other")
        self.assertEqual(s1.file_kind({"Items": []}, "Players/Player_0/Inventory.json"), "inventory")

    @staticmethod
    def tmp_slot_path() -> str:
        return "/tmp/Saves/76561198044349284/SaveGame_3/Objects/abc/Data.json"

    def test_money_sections_and_apply(self):
        root = se.parse_document(json.dumps(money_data(), indent=4))
        sections = s1.sections(root, "Money.json")
        self.assertEqual([s["id"] for s in sections], ["overview", "all"])
        self.assertEqual(sections[0]["title"], "Money")
        specs = s1.section_fields("overview", root, "Money.json")
        by_label = {spec["label"]: spec for spec in specs}
        self.assertIn("Bank balance (OnlineBalance)", by_label)
        self.assertIn("Net worth (Networth)", by_label)
        self.assertEqual(by_label["Bank balance (OnlineBalance)"]["kind"], "float")
        self.assertEqual(by_label["Bank balance (OnlineBalance)"]["display"], "100.0")
        self.assertEqual(s1.section_fields("all", root, "Money.json"), [])
        bank = by_label["Bank balance (OnlineBalance)"]
        worth = by_label["Net worth (Networth)"]
        updated, changes = s1.apply_fields(root, [bank, worth], ["2500.5", "900"])
        self.assertEqual(len(changes), 2)
        self.assertEqual(se.pointer_get(updated, "/OnlineBalance"), 2500.5)
        self.assertEqual(se.pointer_get(updated, "/Networth"), 900)
        self.assertEqual(root["OnlineBalance"], 100.0)       # original document untouched
        self.assertEqual(root["Networth"], 1501.0)
        text = se.dump_document(updated, indent=None)
        self.assertEqual(list(se.parse_document(text).keys()),
                         ["DataType", "DataVersion", "GameVersion", "OnlineBalance",
                          "Networth", "LifetimeEarnings", "WeeklyDepositSum"])
        self.assertIn('"OnlineBalance":2500.5', text)
        self.assertIn('"Networth":900', text)
        again, no_changes = s1.apply_fields(updated, s1.section_fields("overview", updated, "Money.json"),
                                            ["2500.5", "900", "50.0", "25.0"])
        self.assertEqual(no_changes, [])
        self.assertEqual(again["OnlineBalance"], 2500.5)

    def test_invalid_edit_does_not_change_original(self):
        root = se.parse_document(json.dumps(money_data(), indent=4))
        specs = s1.section_fields("overview", root, "Money.json")
        with self.assertRaises(se.FieldEditError):
            s1.apply_fields(root, specs, ["not-a-number", "900", "50.0", "25.0"])
        self.assertEqual(root["OnlineBalance"], 100.0)
        self.assertEqual(root["Networth"], 1501.0)
        with self.assertRaises(se.FieldEditError):
            s1.apply_fields(root, specs[:1], [])
        with self.assertRaises(se.FieldEditError):
            s1.apply_fields(root, specs[:1], ["1.0", "extra"])

    def test_rank_time_game_and_metadata_fields(self):
        rank = rank_data()
        labels = [s["label"] for s in s1.section_fields("overview", rank, "Rank.json")]
        self.assertEqual(labels[:4], ["Rank (Rank)", "Tier (Tier)", "XP in current tier (XP)",
                                      "Total XP (TotalXP)"])
        rank_specs = s1.section_fields("overview", rank, "Rank.json")
        updated, changes = s1.apply_fields(rank, rank_specs, ["12", "1", "0", "5000"])
        self.assertEqual(len(changes), 2)
        self.assertEqual(updated["Rank"], 12)
        self.assertEqual(updated["TotalXP"], 5000)

        time_labels = [s["label"] for s in s1.section_fields("overview", time_data(), "Time.json")]
        self.assertEqual(time_labels, ["Time of day, HHMM (TimeOfDay)", "Elapsed days (ElapsedDays)",
                                       "Play time in seconds (Playtime)"])

        game = game_data()
        game_labels = [s["label"] for s in s1.section_fields("overview", game, "Game.json")]
        self.assertIn("Organisation name (OrganisationName)", game_labels)
        self.assertIn("Seed (Seed)", game_labels)
        self.assertIn("Settings.ConsoleEnabled", game_labels)
        specs = s1.section_fields("overview", game, "Game.json")
        values = []
        for spec in specs:
            if spec["label"] == "Organisation name (OrganisationName)":
                values.append("New Org")
            elif spec["label"] == "Seed (Seed)":
                values.append("497841509")
            elif spec["label"] == "Settings.ConsoleEnabled":
                values.append(True)
            else:
                values.append(spec["display"])
        updated_game, game_changes = s1.apply_fields(game, specs, values)
        self.assertEqual(len(game_changes), 2)
        self.assertEqual(updated_game["OrganisationName"], "New Org")
        self.assertIs(updated_game["Settings"]["ConsoleEnabled"], True)
        self.assertEqual(game["OrganisationName"], "Goods Co")

        meta_labels = [s["label"] for s in s1.section_fields("overview", metadata_data(), "Metadata.json")]
        for expected in ("Last save version (LastSaveVersion)", "Creation version (CreationVersion)",
                         "Play tutorial (PlayTutorial)", "CreationDate.Year", "LastPlayedDate.Second"):
            self.assertIn(expected, meta_labels)

    def test_player_cash_in_json_string_entries(self):
        root = se.parse_document(json.dumps(inventory_data(cash=0.0), indent=4))
        specs = s1.section_fields("overview", root, "Players/Player_0/Inventory.json")
        cash = next(spec for spec in specs if spec["label"] == "Cash on hand (CashBalance)")
        self.assertEqual(cash["embedded_item"], 1)
        self.assertEqual(cash["embedded_field"], "CashBalance")
        self.assertEqual(cash["kind"], "float")
        self.assertEqual(cash["display"], "0.0")
        updated, changes = s1.apply_fields(root, [cash], ["1234.5"])
        self.assertEqual(len(changes), 1)
        self.assertIsInstance(root["Items"][1], str)
        self.assertEqual(json.loads(root["Items"][1])["CashBalance"], 0.0)   # original untouched
        self.assertIsInstance(updated["Items"][1], str)
        item = se.parse_document(updated["Items"][1])
        self.assertEqual(item["DataType"], "CashData")
        self.assertEqual(item["ID"], "cash")
        self.assertEqual(item["Quantity"], 1)
        self.assertEqual(item["CashBalance"], 1234.5)
        self.assertEqual(list(item.keys()), ["DataType", "DataVersion", "GameVersion", "ID",
                                             "Quantity", "CashBalance"])
        self.assertEqual(updated["Items"][0], root["Items"][0])
        new_specs = s1.section_fields("overview", updated, "Players/Player_0/Inventory.json")
        new_cash = next(spec for spec in new_specs if spec["label"] == "Cash on hand (CashBalance)")
        self.assertEqual(new_cash["display"], "1234.5")
        self.assertEqual(s1.apply_fields(updated, [new_cash], ["1234.5"])[1], [])
        with self.assertRaises(se.FieldEditError):
            s1.apply_fields(updated, [new_cash], ["not-a-number"])
        self.assertEqual(json.loads(updated["Items"][1])["CashBalance"], 1234.5)

    def test_player_cash_in_object_entries_and_missing_cash(self):
        root = se.parse_document(json.dumps(inventory_data(cash=5.0, as_strings=False), indent=4))
        specs = s1.section_fields("overview", root, "Players/Player_0/Inventory.json")
        cash = next(spec for spec in specs if spec["label"] == "Cash on hand (CashBalance)")
        self.assertEqual(cash["kind"], "float")
        updated, changes = s1.apply_fields(root, [cash], ["77.25"])
        self.assertEqual(len(changes), 1)
        self.assertIsInstance(root["Items"][1], dict)
        self.assertEqual(root["Items"][1]["CashBalance"], 5.0)
        self.assertEqual(updated["Items"][1]["CashBalance"], 77.25)
        self.assertEqual(updated["Items"][1]["DataType"], "CashData")
        empty = {"Items": [json.dumps({"DataType": "ItemData", "GameVersion": "0.3.3f14",
                                       "ID": "", "Quantity": 0})]}
        self.assertEqual(s1.section_fields("overview", empty, "Inventory.json"), [])
        self.assertIsNone(s1.cash_field({"Items": ["not json"]}))

    def test_other_schedule_one_file_sections(self):
        root = {"DataType": "BusinessData", "DataVersion": 0, "GameVersion": "0.4.0f1",
                "PropertyCode": "carwash", "IsOwned": True, "SwitchStates": [True, False],
                "Nested": {"Value": 12}}
        sections = s1.sections(root, "Business.json")
        self.assertEqual(sections[0]["title"], "Save values")
        specs = s1.section_fields("overview", root, "Business.json")
        by_label = {spec["label"]: spec for spec in specs}
        self.assertEqual(by_label["PropertyCode"]["kind"], "string")
        self.assertEqual(by_label["IsOwned"]["kind"], "bool")
        self.assertEqual(by_label["Nested.Value"]["display"], "12")
        self.assertNotIn("DataType", by_label)
        self.assertIn("All values", s1.section_note("other"))

    def test_summarize_document_includes_schedule_one_details(self):
        text = se.summarize_document(se.parse_document(json.dumps(money_data(), indent=4)),
                                     meta={"label": "Schedule I JSON", "size": 321})
        self.assertIn("Schedule I save layout: yes", text)
        self.assertIn("Schedule I data type: MoneyData", text)
        self.assertIn("Game version: 0.3.3f14", text)
        self.assertIn("Bank balance (OnlineBalance): 100", text)
        self.assertIn("Net worth (Networth): 1,501", text)
        self.assertNotIn("have no readable No Man's Sky or Schedule I", text)
        inv = se.summarize_document(se.parse_document(json.dumps(inventory_data(cash=42.5), indent=4)))
        self.assertIn("Cash on hand (CashBalance): 42.5", inv)
        self.assertIn("Inventory item slots: 2", inv)
        rank = se.summarize_document(rank_data())
        self.assertIn("TotalXP: 1,000", rank)

    def test_save_roundtrip_makes_backup_and_verifies(self):
        tmp = Path(tempfile.mkdtemp(prefix="xcse-schedule-save-"))
        try:
            path = tmp / "SaveGame_1" / "Money.json"
            write_json(path, money_data())
            original = path.read_bytes()
            info = se.read_save_file(path)
            self.assertEqual(info["format"], "json")
            root = se.parse_document(info["text"])
            specs = s1.section_fields("overview", root, path)
            updated, changes = s1.apply_fields(root, specs, ["9999.5", "1501.0", "50.0", "25.0"])
            self.assertEqual(len(changes), 1)
            backup_root = tmp / "editor-backups"
            result = se.save_text_file(path, se.dump_document(updated, indent=2) + "\n",
                                       info["meta"], backup_root=backup_root)
            self.assertTrue(result["written"])
            self.assertFalse(result["unchanged"])
            self.assertEqual(Path(result["backup"]).read_bytes(), original)
            self.assertEqual(Path(result["backup"]).parent, backup_root)
            saved = se.parse_document(se.read_save_file(path)["text"])
            self.assertEqual(saved["OnlineBalance"], 9999.5)
            self.assertEqual(saved["DataType"], "MoneyData")
            backups = sorted(backup_root.iterdir())
            again = se.save_text_file(path, se.dump_document(saved, indent=2) + "\n",
                                      info["meta"], backup_root=backup_root)
            self.assertFalse(again["written"])
            self.assertTrue(again["unchanged"])
            self.assertEqual(sorted(backup_root.iterdir()), backups)
            with self.assertRaises(se.FieldEditError):
                s1.apply_fields(saved, s1.section_fields("overview", saved, path), ["broken", "1501.0", "50.0", "25.0"])
            self.assertEqual(se.read_save_file(path)["text"] and se.parse_document(se.read_save_file(path)["text"])["OnlineBalance"], 9999.5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
