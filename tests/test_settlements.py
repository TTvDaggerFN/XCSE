"""Tests for Settlement Repair & Recovery diagnostics and guarded owner repair."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xbox_save_editor.nms_cloud import repair, settlements

IDENTITY = {"LID": "lid-player-1", "UID": "uid-player-1", "USN": "DaggerPlayer", "PTK": "XB"}


def make_save():
    return {
        "Platform": "Xbox",
        "CommonStateData": {
            "UsedDiscoveryOwnersV2": [dict(IDENTITY)],
            "SaveName": "Disposable Test Save",
        },
        "PlayerStateData": {
            "SettlementStateRingBufferIndexV2": 0,
            "SettlementStatesV2": [
                {  # 0: owned by the player (matches)
                    "UniqueId": "S-001", "Name": "Alpha Base", "SeedValue": 111,
                    "Owner": {"LID": "lid-player-1", "UID": "uid-player-1", "USN": "DaggerPlayer",
                              "PTK": "XB", "TS": 1700000000},
                    "Stats": [1, 2, 3, 4, 5, 6, 7, 8], "BuildingStates": [0] * 48, "Population": 12,
                },
                {  # 1: stale/conflicting owner (repair target)
                    "UniqueId": "S-002", "Name": "Beta Base", "SeedValue": 222,
                    "Owner": {"LID": "old-lid", "UID": "old-uid", "USN": "OldName", "PTK": "XB", "TS": 1600000000},
                    "Stats": [9, 9, 9, 9, 9, 9, 9, 9], "Population": 5,
                },
                {  # 2: no Owner object at all
                    "UniqueId": "S-003", "Name": "Gamma Empty", "SeedValue": 333, "Stats": [0] * 8,
                },
                {  # 3: duplicate UniqueId + repeated seed + conflicting owner
                    "UniqueId": "S-001", "Name": "Alpha Base stale copy", "SeedValue": 111,
                    "Owner": {"LID": "other-lid", "UID": "other-uid", "USN": "OtherName", "PTK": "XB", "TS": 1500000000},
                    "Stats": [1, 2, 3, 4, 5, 6, 7, 8],
                },
            ],
            "SettlementHistory": [{"SeedValue": 111}, {"SeedValue": 222}, {"SeedValue": 999}],
        },
        "UnknownTopLevel": {"keep": [1, 2, 3], "note": "\u03bb"},
    }


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-settlement-"))
        self.folder = self.tmp / "decoded"
        self.folder.mkdir()
        self.path = self.folder / "save.json"
        self.data = make_save()
        self.path.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")
        self.original_bytes = self.path.read_bytes()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _targets(self):
        return settlements.inspect_targets(self.path)

    # ---------------------------------------------------------------- #
    # Diagnostics
    # ---------------------------------------------------------------- #
    def test_scan_folder_finds_identities_settlements_and_diagnostics(self):
        report = settlements.scan_folder(self.folder)
        self.assertEqual(report["files_scanned"], 1)
        self.assertEqual(report["invalid_files"], 0)
        self.assertEqual(len(report["player_identities"]), 1)
        ident = report["player_identities"][0]
        self.assertEqual((ident["UID"], ident["USN"], ident["PTK"]), ("uid-player-1", "DaggerPlayer", "XB"))
        self.assertEqual(len(report["settlements"]), 4)
        by_name = {s["name"]: s for s in report["settlements"]}
        self.assertEqual(by_name["Alpha Base"]["status"], "matches_player")
        self.assertTrue(by_name["Alpha Base"]["matches_player"])
        self.assertEqual(by_name["Beta Base"]["status"], "owner_not_matched")
        self.assertEqual(by_name["Gamma Empty"]["status"], "no_owner_object")
        self.assertEqual(by_name["Alpha Base stale copy"]["status"], "owner_not_matched")
        codes = {d["code"] for d in report["diagnostics"]}
        self.assertIn("duplicate_settlement_unique_id", codes)
        self.assertIn("repeated_settlement_seed", codes)
        self.assertIn("conflicting_settlement_ownership", codes)
        self.assertIn("history_without_settlement", codes)
        self.assertIn("settlement_without_owner", codes)
        self.assertIn("owner_not_in_player_identities", codes)
        self.assertFalse(report["repair_policy"]["automatic_edits"])
        self.assertFalse(report["repair_policy"]["deletes_settlement_records"])
        self.assertEqual(report["status"], "attention")
        text = settlements.render_text(report)
        self.assertIn("Beta Base", text)
        self.assertIn("NO SAVE VALUES WERE CHANGED", text)
        self.assertIn("S-001", text)
        # Report export writes valid JSON.
        out = settlements.write_report(report, self.tmp / "report.json")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["schema"], 2)
        # Inspection changed nothing.
        self.assertEqual(self.path.read_bytes(), self.original_bytes)

    def test_inspect_file_flags_invalid_json(self):
        bad = self.folder / "broken.json"
        bad.write_text('{"PlayerStateData": {"SettlementStatesV2": [}', encoding="utf-8")
        result = settlements.inspect_file(bad)
        self.assertEqual(result["status"], "invalid")
        self.assertIn("Invalid JSON", result["error"])
        dup = self.folder / "duplicate.json"
        dup.write_text('{"a": 1, "a": 2}', encoding="utf-8")
        self.assertEqual(settlements.inspect_file(dup)["status"], "invalid")
        self.assertIn("Duplicate JSON key", settlements.inspect_file(dup)["error"])

    def test_ring_buffer_index_out_of_range_is_reported(self):
        self.data["PlayerStateData"]["SettlementStateRingBufferIndexV2"] = 500
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        report = settlements.scan_folder(self.folder)
        self.assertIn("ring_buffer_index_out_of_range", {d["code"] for d in report["diagnostics"]})

    def test_manual_save_without_player_identity_is_unverified(self):
        self.data["CommonStateData"]["UsedDiscoveryOwnersV2"] = []
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        report = settlements.scan_folder(self.folder)
        self.assertEqual(len(report["player_identities"]), 0)
        statuses = {s["status"] for s in report["settlements"] if s["owner_present"] and s["owner"]}
        self.assertIn("unverified_no_player_identity", statuses)

    # ---------------------------------------------------------------- #
    # Preview
    # ---------------------------------------------------------------- #
    def test_preview_updates_only_existing_owner_fields(self):
        targets = self._targets()
        self.assertEqual(targets["file_sha256"], hashlib.sha256(self.original_bytes).hexdigest())
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        identity = {k: targets["identities"][0][k] for k in ("LID", "UID", "USN", "PTK")}
        preview = settlements.repair_preview(self.path, beta["list_path"], beta["index"], identity,
                                              expected_sha256=targets["file_sha256"], identity_source="save")
        self.assertTrue(preview["changed"])
        changed_fields = [c["field"] for c in preview["changes"]]
        self.assertEqual(changed_fields, ["LID", "UID", "USN"])  # PTK already XB; TS untouched
        self.assertEqual(preview["after"]["TS"], 1600000000)
        self.assertEqual(preview["owner_status_before"], "owner_not_matched")
        self.assertEqual(preview["owner_status_after"], "matches_player")
        self.assertTrue(preview["matches_player_after"])
        self.assertTrue(preview["verifiable"])
        self.assertTrue(any("overwritten" in w for w in preview["warnings"]))
        self.assertEqual(self.path.read_bytes(), self.original_bytes)  # preview writes nothing

    def test_preview_can_update_timestamp_only_when_asked(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        identity = {"LID": "old-lid", "UID": "old-uid", "USN": "OldName", "PTK": "XB"}
        preview = settlements.repair_preview(self.path, beta["list_path"], beta["index"], identity,
                                              update_timestamp=1700000999, identity_source="manual")
        self.assertEqual([c["field"] for c in preview["changes"]], ["TS"])
        self.assertEqual(preview["after"]["TS"], 1700000999)

    def test_preview_never_invents_missing_owner_or_fields(self):
        targets = self._targets()
        gamma = next(c for c in targets["settlements"] if c["name"] == "Gamma Empty")
        with self.assertRaises(settlements.SettlementError) as ctx:
            settlements.repair_preview(self.path, gamma["list_path"], gamma["index"], IDENTITY)
        self.assertIn("no existing Owner object", str(ctx.exception))
        # Owner with only LID and TS: UID/USN/PTK must not be added.
        data = make_save()
        data["PlayerStateData"]["SettlementStatesV2"][1]["Owner"] = {"LID": "old", "TS": 123}
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        self._assert_partial_owner_rule()

    def _assert_partial_owner_rule(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        preview = settlements.repair_preview(self.path, beta["list_path"], beta["index"], IDENTITY)
        self.assertEqual([c["field"] for c in preview["changes"]], ["LID"])
        self.assertEqual(set(preview["after"].keys()), {"LID", "TS"})
        self.assertEqual(preview["after"]["LID"], "lid-player-1")
        self.assertEqual(preview["after"]["TS"], 123)
        self.assertNotIn("UID", preview["after"])

    def test_preview_refuses_owner_without_identifier_fields(self):
        data = make_save()
        data["PlayerStateData"]["SettlementStatesV2"][1]["Owner"] = {"TS": 5}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        with self.assertRaises(settlements.SettlementError) as ctx:
            settlements.repair_preview(self.path, beta["list_path"], beta["index"], IDENTITY)
        self.assertIn("no LID, UID or USN field", str(ctx.exception))

    def test_preview_detects_file_changed_since_inspection(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        self.path.write_text(self.path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaises(settlements.SettlementError) as ctx:
            settlements.repair_preview(self.path, beta["list_path"], beta["index"], IDENTITY,
                                       expected_sha256=targets["file_sha256"])
        self.assertIn("changed since the inspection", str(ctx.exception))

    # ---------------------------------------------------------------- #
    # Apply, backup, rollback
    # ---------------------------------------------------------------- #
    def test_apply_requires_confirmation_and_overwrite_consent(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        with self.assertRaises(settlements.SettlementError):
            settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY)
        with self.assertRaises(settlements.SettlementError):
            settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY, confirmed=True)
        self.assertEqual(self.path.read_bytes(), self.original_bytes)
        self.assertEqual(list(self.folder.glob("*backup*")), [])

    def test_apply_repair_backup_atomic_and_whole_document_validation(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        identity = {k: targets["identities"][0][k] for k in ("LID", "UID", "USN", "PTK")}
        result = settlements.apply_repair(
            self.path, beta["list_path"], beta["index"], identity,
            expected_sha256=targets["file_sha256"], confirm_overwrite=True, confirmed=True, identity_source="save",
        )
        self.assertTrue(result["changed"])
        self.assertTrue(result["post_validation"]["ok"])
        self.assertTrue(result["post_validation"]["only_target_owner_changed"])
        self.assertEqual(result["post_validation"]["owner_status_after"], "matches_player")
        backup = Path(result["backup"])
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_bytes(), self.original_bytes)  # exact original kept
        self.assertIn(".xcse-settlement-backup-", backup.name)
        after = json.loads(self.path.read_text(encoding="utf-8"))
        # Only Owner of record 1 changed; every other value is identical.
        expected = copy.deepcopy(self.data)
        expected["PlayerStateData"]["SettlementStatesV2"][1]["Owner"] = {
            "LID": "lid-player-1", "UID": "uid-player-1", "USN": "DaggerPlayer", "PTK": "XB", "TS": 1600000000,
        }
        self.assertEqual(after, expected)
        self.assertEqual(result["after"]["TS"], 1600000000)
        self.assertEqual(after["UnknownTopLevel"], self.data["UnknownTopLevel"])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), result["file_sha256_after"])
        # Formatting style (indented) was preserved.
        self.assertIn("\n  \"PlayerStateData\"", self.path.read_text(encoding="utf-8"))
        # No temp files left behind.
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_apply_twice_is_a_no_op_and_never_overwrites_backups(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        first = settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY,
                                         confirm_overwrite=True, confirmed=True, identity_source="manual")
        self.assertTrue(first["changed"])
        backup_sha = hashlib.sha256(Path(first["backup"]).read_bytes()).hexdigest()
        second = settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY,
                                          confirm_overwrite=True, confirmed=True, identity_source="manual")
        self.assertFalse(second["changed"])
        self.assertEqual(second["backup"], "")
        self.assertEqual(hashlib.sha256(Path(first["backup"]).read_bytes()).hexdigest(), backup_sha)
        self.assertEqual(len(list(self.folder.glob("*.xcse-settlement-backup-*"))), 1)

    def test_repair_wrapper_is_conservative_about_overwrite_and_ts(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        with self.assertRaises(settlements.SettlementError):
            settlements.repair_existing_owner(self.path, beta["list_path"], beta["index"],
                                              lid="lid-player-1", uid="uid-player-1", usn="DaggerPlayer",
                                              platform="XB", overwrite_existing=False)
        self.assertEqual(self.path.read_bytes(), self.original_bytes)
        result = settlements.repair_existing_owner(self.path, beta["list_path"], beta["index"],
                                                   lid="lid-player-1", uid="uid-player-1", usn="DaggerPlayer",
                                                   platform="XB", overwrite_existing=True)
        self.assertTrue(result["changed"])
        self.assertEqual(result["after"]["TS"], 1600000000)  # timestamp 0 means "leave unchanged"
        self.assertEqual(result["path"].endswith(".Owner"), True)

    def test_rollback_when_post_repair_validation_fails(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        fake_eval = {"status": "owner_not_matched", "matches_player": False, "identity_path": "",
                     "matched_fields": [], "matched_paths": [], "blank": False, "notes": []}
        with mock.patch.object(settlements, "evaluate_owner", return_value=fake_eval):
            with self.assertRaises(settlements.SettlementError) as ctx:
                settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY,
                                         confirm_overwrite=True, confirmed=True, identity_source="save")
        self.assertIn("original file was restored", str(ctx.exception))
        self.assertEqual(self.path.read_bytes(), self.original_bytes)
        backups = list(self.folder.glob("*.xcse-settlement-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), self.original_bytes)

    def test_compare_backup_and_restore(self):
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        result = settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY,
                                          confirm_overwrite=True, confirmed=True, identity_source="manual")
        backup = Path(result["backup"])
        comparison = settlements.compare_with_backup(backup, self.path)
        self.assertFalse(comparison["identical"])
        paths = {d["path"] for d in comparison["diff"]}
        self.assertIn("$.PlayerStateData.SettlementStatesV2[1].Owner.LID", paths)
        self.assertTrue(all(d["path"].startswith("$.PlayerStateData.SettlementStatesV2[1].Owner") for d in comparison["diff"]))
        restored = settlements.restore_from_backup(backup, self.path)
        self.assertEqual(self.path.read_bytes(), self.original_bytes)
        self.assertTrue(Path(restored["previous_copy"]).is_file())

    def test_invalid_identities_are_rejected(self):
        for bad in ({}, {"LID": "  "}, {"UID": "x" * 300}, {"UID": "bad\x00value"}, {"UID": "u", "TS": -5}):
            with self.assertRaises(settlements.SettlementError):
                settlements.normalize_identity(bad)
        with self.assertRaises(settlements.SettlementError):
            settlements.build_owner_patch({"UID": "a"}, {"USN": "   "})

    def test_repair_refuses_invalid_json_without_changes(self):
        self.path.write_text('{"broken": ', encoding="utf-8")
        before = self.path.read_bytes()
        with self.assertRaises(settlements.SettlementError):
            settlements.repair_preview(self.path, "$.PlayerStateData.SettlementStatesV2", 1, IDENTITY)
        report = settlements.scan_folder(self.folder)
        self.assertEqual(report["invalid_files"], 1)
        self.assertEqual(report["files"][0]["status"], "invalid")
        empty = self.tmp / "empty-folder"
        empty.mkdir()
        with self.assertRaises(settlements.SettlementError):
            settlements.scan_folder(empty)
        self.assertEqual(self.path.read_bytes(), before)

    def test_compact_json_style_is_preserved(self):
        compact = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
        self.path.write_text(compact, encoding="utf-8")
        targets = self._targets()
        beta = next(c for c in targets["settlements"] if c["name"] == "Beta Base")
        settlements.apply_repair(self.path, beta["list_path"], beta["index"], IDENTITY,
                                 confirm_overwrite=True, confirmed=True, identity_source="manual")
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("\n", text)
        self.assertEqual(json.loads(text)["PlayerStateData"]["SettlementStatesV2"][1]["Owner"]["USN"], "DaggerPlayer")


class NmsDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-repair-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_repair_scan_reports_without_changes(self):
        save = self.tmp / "save.json"
        save.write_text(json.dumps(make_save()), encoding="utf-8")
        before = save.read_bytes()
        report = repair.scan_folder(self.tmp)
        self.assertEqual(report["files_scanned"], 1)
        self.assertEqual(report["valid_files"], 1)
        self.assertEqual(report["invalid_files"], 0)
        categories = report["files"][0]["categories"]
        self.assertIn("settlement", categories)
        self.assertIn("No save data was modified", repair.render_text(report))
        self.assertEqual(save.read_bytes(), before)
        out = repair.write_report(report, self.tmp / "diag.json")
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["files_scanned"], 1)

    def test_repair_scan_flags_invalid_and_duplicate_keys(self):
        (self.tmp / "bad.json").write_text('{"a": 1, "a": 2}', encoding="utf-8")
        (self.tmp / "broken.json").write_text("{", encoding="utf-8")
        report = repair.scan_folder(self.tmp)
        self.assertEqual(report["invalid_files"], 2)
        codes = {f["code"] for r in report["files"] for f in r["findings"]}
        self.assertIn("duplicate_json_key", codes)
        self.assertIn("unreadable_json", codes)


if __name__ == "__main__":
    unittest.main()
