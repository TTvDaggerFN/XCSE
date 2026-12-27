"""Optional interface smoke test. Runs only where Tkinter and a display exist."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import tkinter as tk
    HAVE_TK = True
except Exception:  # tkinter is not installed in every build environment
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "Tkinter is not available in this environment")
class GuiSmokeTests(unittest.TestCase):
    def setUp(self):
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("No display available for Tk")
        self.tmp = Path(tempfile.mkdtemp(prefix="xcse-gui-"))
        self.patches = [
            mock.patch("xbox_save_editor.core.APPDATA", self.tmp / "AppData"),
            mock.patch("xbox_save_editor.core.SETTINGS", self.tmp / "AppData" / "settings.json"),
            mock.patch("xbox_save_editor.core.PKG_ROOT", self.tmp / "Packages"),
            mock.patch("xbox_save_editor.app_logging.LOG_DIR", self.tmp / "AppData" / "logs"),
            mock.patch("xbox_save_editor.app_logging.LOG_FILE", self.tmp / "AppData" / "logs" / "xcse.log"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_window_builds_with_version_branding_and_pages(self):
        from xbox_save_editor import APP_VERSION
        from xbox_save_editor.gui import App
        app = App()
        try:
            app.withdraw()
            app.update_idletasks()
            self.assertIn("24.0.3", app.title())
            self.assertEqual(set(app.pages), {"dashboard", "saves", "editor", "sync", "nms", "settlement"})
            self.assertEqual(len(app.check_vars), 7)
            app._set_editor_mode("nmse")
            app.update_idletasks()
            self.assertEqual(app._editor_mode, "nmse")
            app._set_editor_mode("graphical")
            assert APP_VERSION == "24.0.3"
        finally:
            app._alive = False
            app.destroy()

    def test_editor_loads_json_and_reports_validation(self):
        from xbox_save_editor.gui import App
        app = App()
        try:
            app.withdraw()
            app.update_idletasks()
            sample = self.tmp / "sample.json"
            sample.write_text('{"PlayerStateData": {"Name": "Test"}}', encoding="utf-8")
            app._load_editor_text('{\n  "PlayerStateData": {\n    "Name": "Test"\n  }\n}', sample)
            app._update_editor_state()
            app.update_idletasks()
            self.assertIn("VALID JSON", app.editor_state.get())
            self.assertIn("sample.json", app.file_label.get())
        finally:
            app._alive = False
            app.destroy()


if __name__ == "__main__":
    unittest.main()
