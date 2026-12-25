"""Tests for the save library: discovery, backup, verification and restore."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xbox_save_editor import core


class SaveLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-core-"))
        self.packages = self.tmp / "Packages"
        self.wgs = self.packages / "HelloGames.NoMansSky_1.0.0.0_x64__8wekyb3d8bbwe" / "SystemAppData" / "wgs"
        self.wgs.mkdir(parents=True)
        (self.wgs / "container.dat").write_bytes(b"original-save-bytes-1")
        (self.wgs / "sub").mkdir()
        (self.wgs / "sub" / "profile.bin").write_bytes(b"\x00\x01\x02profile")
        self.backups = self.tmp / "Backups"
        self.backups.mkdir()
        self.patches = [
            mock.patch.object(core, "PKG_ROOT", self.packages),
            mock.patch.object(core, "APPDATA", self.tmp / "AppData"),
            mock.patch.object(core, "SETTINGS", self.tmp / "AppData" / "settings.json"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- #
    def test_scan_finds_package_with_info_and_filters(self):
        entries = core.scan_local_saves()
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["display"], "HelloGames.NoMansSky")
        self.assertEqual(e["files"], 2)
        self.assertEqual(e["size"], len(b"original-save-bytes-1") + len(b"\x00\x01\x02profile"))
        self.assertIsInstance(e["modified"], object)
        self.assertEqual(core.scan_local_saves("nomanssky")[0]["wgs"], self.wgs)
        self.assertEqual(core.scan_local_saves("zzz-no-match"), [])

    def test_scan_missing_root_is_empty(self):
        with mock.patch.object(core, "PKG_ROOT", self.tmp / "does-not-exist"):
            self.assertEqual(core.scan_local_saves(), [])

    def test_settings_defaults_and_atomic_save(self):
        settings = core.load_settings()
        self.assertEqual(settings["backup_dir"], core.DEFAULT_SETTINGS["backup_dir"])
        core.save_settings({"backup_dir": str(self.backups), "nmse_executable": "C:/x/NMSE.exe"})
        self.assertEqual(core.load_settings()["nmse_executable"], "C:/x/NMSE.exe")
        core.SETTINGS.write_text("{not json", encoding="utf-8")
        self.assertEqual(core.load_settings()["backup_dir"], core.DEFAULT_SETTINGS["backup_dir"])

    # ---------------------------------------------------------------- #
    def test_backup_creates_manifest_and_verifies(self):
        folder = core.backup_store(self.wgs, self.backups)
        self.assertTrue(folder.is_dir())
        self.assertEqual(core.verify_backup(folder), 2)
        manifest = json.loads((folder / core.BACKUP_MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], 2)
        self.assertEqual(manifest["app_version"], "24.0.1")
        self.assertEqual(manifest["source"], str(self.wgs.resolve()))
        self.assertEqual({f["path"] for f in manifest["files"]}, {"container.dat", "sub/profile.bin"})
        for item in manifest["files"]:
            self.assertEqual(core.sha256(folder / core.RAW_DIR / item["path"]), item["sha256"])

    def test_backup_never_overwrites_an_earlier_backup(self):
        first = core.backup_store(self.wgs, self.backups)
        second = core.backup_store(self.wgs, self.backups)
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_dir() and second.is_dir())
        self.assertEqual(core.verify_backup(first), 2)

    def test_backup_refuses_destination_inside_source(self):
        with self.assertRaises(core.BackupError):
            core.backup_store(self.wgs, self.wgs / "backups")
        with self.assertRaises(core.BackupError):
            core.backup_store(self.tmp / "missing", self.backups)

    def test_verify_detects_corruption_and_incomplete_backups(self):
        folder = core.backup_store(self.wgs, self.backups)
        raw_file = folder / core.RAW_DIR / "container.dat"

        def check(expected_fragment):
            with self.assertRaises(core.BackupError) as ctx:
                core.verify_backup(folder)
            self.assertIn(expected_fragment, str(ctx.exception))

        # 1. changed content (same size)
        original = raw_file.read_bytes()
        raw_file.write_bytes(b"X" * len(original))
        check("SHA-256 mismatch")
        raw_file.write_bytes(original)
        self.assertEqual(core.verify_backup(folder), 2)

        # 2. missing file
        raw_file.unlink()
        check("missing file")
        raw_file.write_bytes(original)

        # 3. unlisted extra file
        (folder / core.RAW_DIR / "extra.txt").write_text("x", encoding="utf-8")
        check("unlisted file")
        (folder / core.RAW_DIR / "extra.txt").unlink()

        # 4. manifest traversal entry
        manifest_path = folder / core.BACKUP_MANIFEST
        good_manifest = manifest_path.read_text(encoding="utf-8")
        data = json.loads(good_manifest)
        data["files"].append({"path": "../outside.txt", "size": 1, "sha256": "0" * 64})
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        check("unsafe path")
        manifest_path.write_text(good_manifest, encoding="utf-8")

        # 5. unsupported schema
        data = json.loads(good_manifest)
        data["schema"] = 99
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        check("unsupported schema")
        manifest_path.write_text("{broken", encoding="utf-8")
        check("cannot be read")
        manifest_path.unlink()
        check("manifest")
        # Restore a good backup copy for cleanup sanity.
        self.assertFalse(core.backup_status(folder)["valid"])

    def test_list_backups_reports_valid_and_invalid(self):
        good = core.backup_store(self.wgs, self.backups)
        bad = core.backup_store(self.wgs, self.backups)
        (bad / core.RAW_DIR / "container.dat").write_bytes(b"X" * len(b"original-save-bytes-1"))
        (self.backups / "xbox-cloud").mkdir()
        (self.backups / "xbox-cloud" / "ignored.json").write_text("{}", encoding="utf-8")
        records = core.list_backups(self.backups)
        by_name = {r["name"]: r for r in records}
        self.assertTrue(by_name[good.name]["valid"])
        self.assertFalse(by_name[bad.name]["valid"])
        self.assertIn("SHA-256 mismatch", by_name[bad.name]["error"])
        self.assertNotIn("xbox-cloud", by_name)

    # ---------------------------------------------------------------- #
    def test_restore_replaces_files_and_keeps_safety_backup(self):
        backup = core.backup_store(self.wgs, self.backups)
        # Change the live save: edit one file, delete another, add a new one.
        (self.wgs / "container.dat").write_bytes(b"changed-after-backup")
        (self.wgs / "sub" / "profile.bin").unlink()
        (self.wgs / "new-file.bin").write_bytes(b"new")
        result = core.restore_backup(backup, backup_root=self.backups)
        self.assertEqual(result["files"], 2)
        self.assertEqual((self.wgs / "container.dat").read_bytes(), b"original-save-bytes-1")
        self.assertEqual((self.wgs / "sub" / "profile.bin").read_bytes(), b"\x00\x01\x02profile")
        self.assertFalse((self.wgs / "new-file.bin").exists())
        self.assertTrue(Path(result["safety_backup"]).is_dir())
        self.assertEqual(core.verify_backup(Path(result["safety_backup"])), 2)
        self.assertEqual((Path(result["safety_backup"]) / core.RAW_DIR / "container.dat").read_bytes(), b"changed-after-backup")
        self.assertEqual(list((self.backups / "journals").glob("restore-*.json")), [])
        # No leftover staging or old folders next to the save.
        parent = self.wgs.parent
        self.assertEqual([p.name for p in parent.iterdir() if p.name.startswith(".xcse-") or ".xcse-old-" in p.name], [])

    def test_restore_refuses_unsafe_destination_and_bad_backup(self):
        backup = core.backup_store(self.wgs, self.backups)
        other = self.tmp / "Documents" / "not-a-save"
        other.mkdir(parents=True)
        with self.assertRaises(core.BackupError):
            core.restore_backup(backup, other, backup_root=self.backups)
        self.assertEqual(list(other.iterdir()), [])
        (backup / core.RAW_DIR / "container.dat").write_bytes(b"corrupt")
        with self.assertRaises(core.BackupError):
            core.restore_backup(backup, self.wgs, backup_root=self.backups)
        self.assertEqual((self.wgs / "container.dat").read_bytes(), b"original-save-bytes-1")

    def test_restore_explicit_wgs_destination_creates_folder(self):
        backup = core.backup_store(self.wgs, self.backups)
        target = self.tmp / "Other" / "SystemAppData" / "wgs"
        result = core.restore_backup(backup, target, backup_root=self.backups)
        self.assertEqual(result["safety_backup"], "")
        self.assertEqual((target / "container.dat").read_bytes(), b"original-save-bytes-1")

    def test_recover_interrupted_restore_rolls_back(self):
        dest = self.wgs
        old = dest.with_name(dest.name + ".xcse-old-test")
        staging = dest.with_name(".xcse-restore-staging-test")
        shutil.move(str(dest), str(old))
        staging.mkdir()
        journals = self.backups / "journals"
        journals.mkdir(parents=True)
        (journals / "restore-test.json").write_text(json.dumps({
            "status": "swapping", "destination": str(dest), "old": str(old), "staging": str(staging),
        }), encoding="utf-8")
        messages = core.recover_interrupted_operations(self.backups)
        self.assertTrue(any("Restored the previous save" in m for m in messages))
        self.assertTrue(dest.is_dir())
        self.assertEqual((dest / "container.dat").read_bytes(), b"original-save-bytes-1")
        self.assertFalse(staging.exists())
        self.assertEqual(list(journals.glob("restore-*.json")), [])

    def test_export_zip_contains_backup(self):
        backup = core.backup_store(self.wgs, self.backups)
        out = core.export_store_zip(backup, self.tmp / "export.zip")
        import zipfile
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
        self.assertTrue(any(n.endswith("backup_manifest.json") for n in names))
        self.assertTrue(any(n.endswith("raw_wgs/container.dat") for n in names))
        self.assertEqual(core.human_size(2048), "2 KB")
        self.assertEqual(core.human_size(512), "512 B")


if __name__ == "__main__":
    unittest.main()
