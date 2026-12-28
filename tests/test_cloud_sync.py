"""Tests for cloud status helpers, error messages, redaction and upload conflict handling.

No real Xbox service is contacted. Upload tests use the in-memory fake storage.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xbox_save_editor import app_logging, cloud_sync
from xbox_save_editor.nms_cloud import backup as cloud_backup, common, discovery, errors, games, transport, uploads, workspaces
from xbox_save_editor.nms_cloud.common import ToolError

try:
    from .fake_cloud import FakeStorage, editable_path, make_download
except ImportError:  # direct test discovery inside tests/
    from fake_cloud import FakeStorage, editable_path, make_download

ROOT = Path(__file__).resolve().parents[1]
NEW_DATA = json.dumps({"PlayerStateData": {"SettlementStatesV2": [], "Edited": "upload-test"}}).encode()


class CloudStatusTests(unittest.TestCase):
    def test_backend_status_reports_experimental_cloud_honestly(self):
        status = cloud_sync.inspect_cloud_backend(ROOT)
        self.assertTrue(status["ready"])
        self.assertEqual(status["modules_missing"], [])
        self.assertEqual(status["scripts_missing"], [])
        self.assertEqual(status["download_status"], "experimental")
        self.assertEqual(status["upload_status"], "experimental")
        self.assertTrue(status["upload_conflict_protection"])
        notes = " ".join(status["notes"]).lower()
        self.assertIn("experimental", notes)
        self.assertIn("conflict", notes)
        self.assertEqual(status["scid"], cloud_sync.NMS_SCID)
        self.assertEqual(status["title_id"], "964706972")
        legacy = cloud_sync.inspect_supplied_cloud_sources(ROOT)
        self.assertEqual(legacy["missing_modules"], [])
        self.assertIn("reference_files_present", legacy)

    def test_title_metadata_validation(self):
        good = {"name": "No Man's Sky", "title_id": "964706972",
                "scid": cloud_sync.NMS_SCID, "pfn": "HelloGames.NoMansSky_8wekyb3d8bbwe"}
        self.assertEqual(cloud_sync.validate_title_metadata(good), (True, []))
        ok, problems = cloud_sync.validate_title_metadata({"name": "Other", "title_id": "x", "scid": "no", "pfn": ""})
        self.assertFalse(ok)
        self.assertEqual(len(problems), 4)
        ok, problems = cloud_sync.validate_title_metadata("not a dict")
        self.assertFalse(ok)
        repo_meta, problems = cloud_sync.load_title_metadata(ROOT)
        self.assertIsNone(repo_meta)  # the repo file has no PFN; PFN is read at run time
        self.assertTrue(any("package family name" in p for p in problems))

    def test_target_validation(self):
        self.assertEqual(cloud_sync.validate_target("964706972", cloud_sync.NMS_SCID), [])
        problems = cloud_sync.validate_target("123", "29070100-b936-489a-bce8-5f3bed3c")
        self.assertEqual(len(problems), 2)
        self.assertEqual(len(cloud_sync.validate_target("964706972", "not-a-uuid")), 1)

    def test_describe_error_maps_codes_to_clear_messages(self):
        info = cloud_sync.describe_error(errors.CodedError("xbox_cloud_changed", "etag differs"))
        self.assertEqual(info["code"], "xbox_cloud_changed")
        self.assertIn("Download a fresh copy", info["message"])
        locked = cloud_sync.describe_error(transport.ServiceError("AcquireLock", 409, code="2019"))
        self.assertEqual(locked["code"], "xbox_cloud_locked")
        self.assertIn("locked", locked["message"].lower())
        windows = cloud_sync.describe_error(ToolError("xbox_windows_required"))
        self.assertEqual(windows["code"], "xbox_windows_required")
        self.assertIn("Windows", windows["title"])
        misc = cloud_sync.describe_error(ValueError("plain failure"))
        self.assertEqual(misc["code"], "xbox_cloud_failed")
        self.assertIn("plain failure", misc["detail"])

    def test_log_redaction_removes_tokens_and_identifiers(self):
        secret = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"
        text = ("Authorization: Bearer abc.def.ghi Signature: signedvalue x-xbl-lock-ext: ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/=="
                f" token=supersecreturlsig url?access_token=xyz123 {secret} xuid(2533274891234567)")
        clean = app_logging.redact(text)
        for forbidden in ("abc.def.ghi", "signedvalue", "supersecreturlsig", "xyz123", secret, "2533274891234567"):
            self.assertNotIn(forbidden, clean)
        self.assertIn("[redacted]", clean)
        self.assertEqual(app_logging.redact("normal message 123"), "normal message 123")

    def test_games_store_validates_and_persists(self):
        tmp = Path(tempfile.mkdtemp(prefix="xcse-games-"))
        try:
            with mock.patch.object(games, "FILE", tmp / "games.json"):
                loaded = games.load()
                self.assertEqual([g["title_id"] for g in loaded], ["964706972", "2096160122"])
                self.assertEqual(loaded[0]["title_id"], "964706972")
                self.assertEqual(loaded[1]["name"], "Schedule I")
                self.assertEqual(games.clean({"name": " No Man's Sky ", "title_id": " 964706972 ",
                                              "scid": cloud_sync.NMS_SCID.upper(), "pfn": ""})["scid"], cloud_sync.NMS_SCID)
                for bad in (
                    {"name": "", "title_id": "1", "scid": cloud_sync.NMS_SCID},
                    {"name": "X", "title_id": "abc", "scid": cloud_sync.NMS_SCID},
                    {"name": "X", "title_id": "1", "scid": "zero", "pfn": ""},
                    {"name": "X", "title_id": "1", "scid": "00000000-0000-0000-0000-000000000000", "pfn": ""},
                    {"name": "X", "title_id": "1", "scid": "29070100-b936-489a-bce8-000000000001", "pfn": "bad pfn!"},
                ):
                    with self.assertRaises(ValueError):
                        games.clean(bad)
                added = games.add({"name": "Test Game", "title_id": "123456789",
                                   "scid": "29070100-b936-489a-bce8-000000000001", "pfn": "Pub.Game_abc123"})
                self.assertEqual(added["title_id"], "123456789")
                self.assertEqual([g["title_id"] for g in games.load()],
                                 ["964706972", "2096160122", "123456789"])
                self.assertEqual(games.by_title("123456789")["name"], "Test Game")
                with self.assertRaises(ValueError):
                    games.by_title("999")
                games.add(added)  # same title replaces, does not duplicate
                self.assertEqual(len(games.load()), 3)
                with self.assertRaises(ValueError):
                    games.clean({"name": "Schedule I", "title_id": "2096160122", "scid": "",
                                 "pfn": games.SCHEDULE_I["pfn"]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_schedule_one_builtin_preset_and_titlehub_target(self):
        preset = games.SCHEDULE_I
        self.assertEqual(preset["name"], "Schedule I")
        self.assertEqual(preset["title_id"], "2096160122")
        self.assertEqual(preset["scid"], "")
        self.assertEqual(preset["pfn"], "TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p")
        scid = "11111111-2222-3333-4444-00007cf0dd7a"
        try:
            activated = games.activate(preset)
            self.assertEqual(activated["scid"], "")
            self.assertEqual(common.GTA6_TITLE_ID, "2096160122")
            self.assertEqual(common.GTA6_SCID, "")
            self.assertEqual(common.GTA6_SCID_SUFFIX, "7cf0dd7a")
            self.assertEqual(common.GTA6_PFN, preset["pfn"])
            target = {"name": "Schedule I", "title_id": "2096160122", "scid": scid,
                      "pfn": preset["pfn"]}
            common.require_gta6(target)
            with self.assertRaises(ToolError):
                common.require_gta6({**target, "scid": cloud_sync.NMS_SCID})
            with self.assertRaises(ToolError):
                common.require_gta6({**target, "title_id": "964706972"})
            entry = {"name": "Schedule I", "titleId": "2096160122", "serviceConfigId": scid,
                     "pfn": preset["pfn"]}
            found, filled = discovery.gta6_target(entry, "2533274891234567")
            self.assertEqual(found["title_id"], "2096160122")
            self.assertEqual(found["scid"], scid)
            self.assertEqual(found["pfn"], preset["pfn"])
            self.assertEqual(found["xuid"], "2533274891234567")
            self.assertEqual(filled, [])
            # Without a Title Hub SCID, Schedule I stops with a clear error instead of guessing.
            with self.assertRaises(ToolError):
                discovery.gta6_target({**entry, "serviceConfigId": ""}, "2533274891234567")
            with self.assertRaises(ToolError):
                discovery.gta6_target({**entry, "serviceConfigId": cloud_sync.NMS_SCID},
                                      "2533274891234567")
        finally:
            games.activate(games.NMS)
        self.assertEqual(common.GTA6_TITLE_ID, "964706972")
        self.assertEqual(common.GTA6_SCID_SUFFIX, cloud_sync.NMS_SCID)


class UploadWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-upload-"))
        self.folder, self.storage = make_download(self.tmp)
        self.target = editable_path(self.folder, "data")
        self.original = self.target.read_bytes()
        self.target.write_bytes(NEW_DATA)
        self.run_dir = self.tmp / "xbox-cloud" / "uploads" / "run-test"
        self.plan = uploads.prepare(self.folder, ["Slot0,SavedGame"], "edited", self.run_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _execute(self):
        return uploads.execute(self.storage, self.run_dir, self.run_dir / "after-upload")

    def test_prepare_plan_and_validation(self):
        self.assertEqual(self.plan["mode"], "edited")
        self.assertEqual(len(self.plan["containers"]), 1)
        changes = self.plan["containers"][0]["changes"]
        self.assertEqual([c["name"] for c in changes], ["data"])
        self.assertEqual(changes[0]["size"], len(NEW_DATA))
        plan, source = uploads.validate_plan(self.run_dir)
        self.assertEqual(plan["id"], self.plan["id"])
        self.assertEqual(source["target"]["title_id"], "964706972")
        # Editing the workspace after the preview is refused.
        self.target.write_bytes(self.original + b" ")
        with self.assertRaises(ToolError) as ctx:
            uploads.validate_plan(self.run_dir)
        self.assertIn("changed after preview", str(ctx.exception))

    def test_successful_upload_is_locked_verified_and_backed_up(self):
        journal = self._execute()
        self.assertEqual(journal["outcome"], "verified")
        self.assertTrue(journal["cloud_verified"])
        self.assertEqual(journal["containers"][0]["state"], "verified")
        self.assertEqual(self.storage.current_data(), NEW_DATA)
        self.assertEqual(len(self.storage.updates), 1)
        self.assertTrue(self.storage.lock_held is False)
        self.assertTrue(self.storage.lock_released)
        self.assertTrue(self.storage.lock_released_uploaded)
        # Independent before-upload and after-upload backups exist and verify.
        before = self.run_dir / "before-upload"
        after = Path(journal["after"])
        self.assertEqual(cloud_backup.verify(before)["complete"], True)
        self.assertEqual(cloud_backup.verify(after)["complete"], True)
        self.assertEqual((before / "containers" / "0000" / "atoms" / "0000.bin").read_bytes(), self.original)
        stages = [e["stage"] for e in journal["events"]]
        for required in ("AcquireLock", "IndependentBackupVerified", "UpdateSavedGame", "CloudReadbackVerified", "Complete", "ReleaseLock"):
            self.assertIn(required, stages)
        # The download itself is untouched and still verifies.
        self.assertEqual(cloud_backup.verify(self.folder)["complete"], True)
        self.assertEqual(self.target.read_bytes(), NEW_DATA)
        saved_journal = json.loads((self.run_dir / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual(saved_journal["outcome"], "verified")

    def test_conflict_is_detected_before_any_write(self):
        self.storage.external_change()
        external = self.storage.current_data()
        with self.assertRaises(ToolError) as ctx:
            self._execute()
        self.assertIn("Cloud save changed since download", str(ctx.exception))
        code, _detail = errors.classify(ctx.exception)
        self.assertEqual(code, "xbox_cloud_changed")
        self.assertEqual(self.storage.updates, [])
        self.assertEqual(self.storage.uploaded_atoms, [])
        self.assertEqual(self.storage.current_data(), external)  # cloud data untouched
        self.assertTrue(self.storage.lock_released)  # lock given back after the refusal
        journal = json.loads((self.run_dir / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual(journal["outcome"], "not-written")
        self.assertFalse(journal["cloud_verified"])
        self.assertTrue(any(e["stage"] == "Failed" for e in journal["events"]))

    def test_cloud_lock_held_by_another_device_is_reported(self):
        self.storage.lock_conflict = True
        with self.assertRaises(Exception) as ctx:
            self._execute()
        code, detail = errors.classify(ctx.exception)
        self.assertEqual(code, "xbox_cloud_locked")
        self.assertIn("409", detail)
        self.assertEqual(self.storage.updates, [])
        journal = json.loads((self.run_dir / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual(journal["outcome"], "not-written")

    def test_release_lock_failure_is_recorded_without_losing_verified_upload(self):
        self.storage.release_error = RuntimeError("lock release failed")
        journal = self._execute()
        self.assertEqual(journal["outcome"], "verified")
        self.assertTrue(journal.get("lock_release_failed"))
        self.assertIn("ReleaseLockFailed", [e["stage"] for e in journal["events"]])

    def test_restore_mode_sends_original_files(self):
        # Reset the editable file to the original so only restore mode has work.
        self.target.write_bytes(self.original)
        run2 = self.tmp / "xbox-cloud" / "uploads" / "run-restore"
        uploads.prepare(self.folder, ["Slot0,SavedGame"], "restore", run2)
        journal = uploads.execute(self.storage, run2, run2 / "after-upload")
        self.assertEqual(journal["outcome"], "verified")
        self.assertEqual(self.storage.current_data(), self.original)

    def test_no_changed_files_is_reported(self):
        self.target.write_bytes(self.original)
        with self.assertRaises(ToolError) as ctx:
            uploads.prepare(self.folder, ["Slot0,SavedGame"], "edited", self.tmp / "empty-run")
        self.assertIn("No local changes to upload", str(ctx.exception))

    def test_tampered_plan_is_refused(self):
        plan_path = self.run_dir / "plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan["backup_sha256"] = "0" * 64
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaises(ToolError) as ctx:
            uploads.validate_plan(self.run_dir)
        self.assertIn("Original backup changed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
