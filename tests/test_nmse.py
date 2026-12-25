"""Tests for the NMSE export/compare/import workflow, using disposable downloads."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from xbox_save_editor.nms_cloud import backup as cloud_backup, nmse, workspaces
from xbox_save_editor.nms_cloud.common import ToolError

try:
    from .fake_cloud import FakeStorage, NMS_TARGET, editable_path, make_download
except ImportError:  # direct test discovery inside tests/
    from fake_cloud import FakeStorage, NMS_TARGET, editable_path, make_download


class NmseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-nmse-"))
        self.folder, self.storage = make_download(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _nmse_file(self, relative="Slot0/data") -> Path:
        return self.folder / "nmse" / relative

    def test_export_layout_and_refuses_overwrite(self):
        out = nmse.export(self.folder)
        self.assertEqual(out, (self.folder / "nmse").resolve())
        self.assertEqual(self._nmse_file("Slot0/data").read_bytes(), self.storage.current_data())
        self.assertTrue(self._nmse_file("Slot0/meta").is_file())
        with self.assertRaises(ToolError) as ctx:
            nmse.export(self.folder)
        self.assertIn("already exported", str(ctx.exception))

    def test_export_refuses_other_games(self):
        target = dict(NMS_TARGET, name="Another Game", title_id="123456789",
                      scid="29070100-b936-489a-bce8-000000000001", pfn="Publisher.Game_abc123def456")
        folder, _ = make_download(self.tmp, storage=FakeStorage(target=target), name="other")
        with self.assertRaises(ToolError) as ctx:
            nmse.export(folder)
        self.assertIn("only edits No Man's Sky", str(ctx.exception))

    def test_export_requires_nmse_first(self):
        with self.assertRaises(ToolError) as ctx:
            nmse.compare(self.folder)
        self.assertIn("Export this download", str(ctx.exception))

    def test_unmodified_import_changes_nothing(self):
        nmse.export(self.folder)
        report = nmse.compare(self.folder)
        self.assertEqual(report["changed"], [])
        self.assertEqual(report["missing"], [])
        self.assertFalse(report["can_import"])
        self.assertEqual(nmse.import_edits(self.folder), [])
        self.assertFalse((self.folder / "nmse-backups").exists())

    def test_valid_edit_import_creates_backup_and_updates_editable_file(self):
        nmse.export(self.folder)
        target = editable_path(self.folder, "data")
        original = target.read_bytes()
        meta_target = editable_path(self.folder, "meta")
        meta_original = meta_target.read_bytes()
        edited = json.dumps({"PlayerStateData": {"SettlementStatesV2": [], "Marker": "nmse-edit"}}).encode()
        self._nmse_file("Slot0/data").write_bytes(edited)

        report = nmse.compare(self.folder)
        self.assertEqual(report["changed"], ["Slot0/data"])
        self.assertTrue(report["can_import"])
        data_entry = next(f for f in report["files"] if f["relative"] == "Slot0/data")
        self.assertTrue(data_entry["valid_json"])
        self.assertEqual(data_entry["edited_size"], len(edited))
        self.assertIn("changed", nmse.render_compare_text(report).lower())

        result = nmse.import_edits_detailed(self.folder)
        self.assertEqual(result["changed"], ["Slot0/data"])
        self.assertEqual(target.read_bytes(), edited)
        self.assertEqual(meta_target.read_bytes(), meta_original)  # unmodified file untouched
        backup_dir = Path(result["backup"])
        self.assertTrue(backup_dir.is_dir())
        self.assertEqual((backup_dir / "Slot0" / "data").read_bytes(), original)
        manifest = json.loads((backup_dir / "backup_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["files"][0]["relative"], "Slot0/data")
        self.assertEqual(manifest["files"][0]["sha256"], __import__("hashlib").sha256(original).hexdigest())
        # Original cloud backup remains fully verified and unchanged.
        self.assertEqual(cloud_backup.verify(self.folder)["complete"], True)
        self.assertEqual(self.storage.current_data(), original)
        # A second import has nothing left to do.
        self.assertEqual(nmse.import_edits(self.folder), [])

    def test_malformed_json_is_refused_before_any_write(self):
        nmse.export(self.folder)
        target = editable_path(self.folder, "data")
        original = target.read_bytes()
        self._nmse_file("Slot0/data").write_text('{"PlayerStateData": ', encoding="utf-8")
        report = nmse.compare(self.folder)
        self.assertEqual(len(report["invalid_json"]), 1)
        self.assertFalse(report["can_import"])
        with self.assertRaises(ToolError) as ctx:
            nmse.import_edits_detailed(self.folder)
        self.assertIn("not valid JSON", str(ctx.exception))
        self.assertIn("Nothing was imported", str(ctx.exception))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual([p.name for p in (self.folder / "nmse").glob("*")], ["Slot0"])
        self.assertFalse((self.folder / "nmse-backups").exists())

    def test_duplicate_json_keys_are_refused(self):
        nmse.export(self.folder)
        target = editable_path(self.folder, "data")
        original = target.read_bytes()
        self._nmse_file("Slot0/data").write_text('{"a": 1, "a": 2}', encoding="utf-8")
        with self.assertRaises(ToolError) as ctx:
            nmse.import_edits(self.folder)
        self.assertIn("Duplicate JSON key", str(ctx.exception))
        self.assertEqual(target.read_bytes(), original)

    def test_missing_file_is_detected_and_import_stops(self):
        nmse.export(self.folder)
        target = editable_path(self.folder, "data")
        self._nmse_file("Slot0/data").write_text('{"valid": true}', encoding="utf-8")
        self._nmse_file("Slot0/meta").unlink()
        report = nmse.compare(self.folder)
        self.assertEqual(report["missing"], ["Slot0/meta"])
        self.assertFalse(report["can_import"])
        with self.assertRaises(ToolError) as ctx:
            nmse.import_edits(self.folder)
        self.assertIn("missing", str(ctx.exception))
        self.assertNotEqual(target.read_bytes(), b'{"valid": true}')

    def test_binary_change_is_allowed_but_not_json_checked(self):
        nmse.export(self.folder)
        meta_target = editable_path(self.folder, "meta")
        self._nmse_file("Slot0/meta").write_bytes(b"\x00\x01BINARY")
        report = nmse.compare(self.folder)
        entry = next(f for f in report["files"] if f["relative"] == "Slot0/meta")
        self.assertTrue(entry["changed"])
        self.assertIsNone(entry["valid_json"])
        changed = nmse.import_edits(self.folder)
        self.assertEqual(changed, ["Slot0/meta"])
        self.assertEqual(meta_target.read_bytes(), b"\x00\x01BINARY")

    def test_workspace_integrity_is_checked(self):
        nmse.export(self.folder)
        workspace = json.loads((self.folder / "workspace.json").read_text(encoding="utf-8"))
        workspace["containers"][0]["files"][0]["path"] = "../../outside/data"
        (self.folder / "workspace.json").write_text(json.dumps(workspace), encoding="utf-8")
        with self.assertRaises(ToolError):
            nmse.compare(self.folder)

    def test_nmse_detection_and_validation(self):
        fake_dir = self.tmp / "NMSE"
        fake_dir.mkdir()
        exe = fake_dir / "NMSE.exe"
        exe.write_bytes(b"MZ" + b"\x00" * 100)
        found = nmse.detect_nmse([str(exe)])
        self.assertIn(exe, found)
        ok, message = nmse.validate_executable(exe)
        self.assertTrue(ok)
        self.assertIn("looks valid", message)
        missing_ok, missing_message = nmse.validate_executable(fake_dir / "missing.exe")
        self.assertFalse(missing_ok)
        self.assertIn("does not exist", missing_message)
        other = fake_dir / "editor.exe"
        other.write_bytes(b"MZ")
        ok, message = nmse.validate_executable(other)
        self.assertTrue(ok)
        self.assertIn("does not contain", message)
        empty = fake_dir / "NMSE-empty.exe"
        empty.write_bytes(b"")
        self.assertFalse(nmse.validate_executable(empty)[0])


if __name__ == "__main__":
    unittest.main()
