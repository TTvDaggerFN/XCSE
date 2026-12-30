"""Release consistency checks for version 24.0.7 metadata, assets and build files."""
from __future__ import annotations

import re
import struct
import tomllib
import unittest
from pathlib import Path

from xbox_save_editor import (APP_COPYRIGHT, APP_NAME, APP_PUBLISHER, APP_SHORT_NAME,
                              APP_VERSION, __version__)

ROOT = Path(__file__).resolve().parents[1]
VERSION = "24.0.7"
PRODUCT = "XCSE - Xbox Cloud Save Editor"
PUBLISHER = "Dagger Development Team"
COPYRIGHT = "\u00a9 2026 Dagger Development Team"


class VersionMetadataTests(unittest.TestCase):
    def test_package_constants(self):
        self.assertEqual(APP_VERSION, VERSION)
        self.assertEqual(__version__, VERSION)
        self.assertEqual(APP_NAME, PRODUCT)
        self.assertEqual(APP_SHORT_NAME, "XCSE")
        self.assertEqual(APP_PUBLISHER, PUBLISHER)
        self.assertEqual(APP_COPYRIGHT, COPYRIGHT)

    def test_pyproject_metadata(self):
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["version"], VERSION)
        self.assertEqual(project["name"], "xcse")
        self.assertEqual(project["authors"], [{"name": PUBLISHER}])
        self.assertIn("XCSE - Xbox Cloud Save Editor", project["description"])
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["requires-python"], ">=3.10")
        self.assertEqual(project["gui-scripts"]["xcse"], "xbox_save_editor.__main__:run")

    def test_version_info_resource(self):
        text = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        for needed in (
            "filevers=(24, 0, 7, 0)",
            "prodvers=(24, 0, 7, 0)",
            "StringStruct('CompanyName', 'Dagger Development Team')",
            "StringStruct('FileDescription', 'XCSE - Xbox Cloud Save Editor')",
            "StringStruct('FileVersion', '24.0.7.0')",
            "StringStruct('InternalName', 'XCSE')",
            "StringStruct('LegalCopyright', '\\u00a9 2026 Dagger Development Team')",
            "StringStruct('OriginalFilename', 'XCSE.exe')",
            "StringStruct('ProductName', 'XCSE - Xbox Cloud Save Editor')",
            "StringStruct('ProductVersion', '24.0.7')",
            "VarStruct('Translation', [1033, 1200])",
        ):
            self.assertIn(needed, text)
        # The file must stay ASCII so PyInstaller reads it the same way on every system.
        text.encode("ascii")

    def test_installer_script(self):
        raw = (ROOT / "installer" / "XCSE.iss").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "installer script must be UTF-8 with BOM for Inno Setup")
        text = raw.decode("utf-8-sig")
        for needed in (
            '#define MyAppVersion "24.0.7"',
            '#define MyAppPublisher "Dagger Development Team"',
            '#define MyAppCopyright "\u00a9 2026 Dagger Development Team"',
            '#define MyAppName "XCSE - Xbox Cloud Save Editor"',
            "OutputBaseFilename=XCSE_v24.0.7_Setup",
            "VersionInfoVersion=24.0.7.0",
            "VersionInfoProductVersion={#MyAppVersion}",
            "AppCopyright={#MyAppCopyright}",
            "SetupIconFile=..\\assets\\xcse.ico",
            "Source: \"..\\dist\\XCSE\\*\"",
            "Source: \"..\\README.md\"",
            "Source: \"..\\CHANGELOG.md\"",
            "Source: \"..\\TESTING_REPORT.md\"",
            "Source: \"..\\xbox_save_editor\\nms_cloud\\LICENSE\"",
            "Source: \"..\\xbox_save_editor\\data\\NOTICE.txt\"",
            "Source: \"..\\xbox_save_editor\\data\\LICENSE-LGPL-3.0.txt\"",
            "Name: \"desktopicon\"",
            "Tasks: desktopicon",
            "{autoprograms}\\XCSE",
            "UninstallDisplayIcon={app}\\XCSE.exe",
            "ArchitecturesInstallIn64BitMode=x64",
            "MinVersion=10.0",
            "LicenseFile=..\\xbox_save_editor\\nms_cloud\\LICENSE",
        ):
            self.assertIn(needed, text)
        for old in ("1.0.0", "OutputBaseFilename=XCSE-Setup\n"):
            self.assertNotIn(old, text)
        for required_file in ("README.md", "CHANGELOG.md", "TESTING_REPORT.md",
                              "xbox_save_editor/nms_cloud/LICENSE",
                              "xbox_save_editor/data/nms_mapping.json",
                              "xbox_save_editor/data/NOTICE.txt",
                              "xbox_save_editor/data/LICENSE-LGPL-3.0.txt",
                              "xbox_save_editor/nms_cloud/windows/native_storage_broker.ps1"):
            self.assertTrue((ROOT / required_file).exists(), required_file)

    def test_pyinstaller_spec(self):
        text = (ROOT / "XCSE.spec").read_text(encoding="utf-8")
        for needed in (
            'name="XCSE"',
            "console=False",
            "version=str(ROOT / \"version_info.txt\")",
            "icon=str(ROOT / \"assets\" / \"xcse.ico\")",
            "\"settlements\"", "\"nmse\"", "\"games\"", "\"download\"", "\"upload\"",
            "\"uploads\"", "\"storage\"", "\"transport\"", "\"errors\"", "\"native_bridge\"",
            "\"discovery\"", "\"backup\"", "\"workspaces\"", "\"common\"", "\"repair\"",
            "\"save_codec\"", "xbox_save_editor.save_editor", "xbox_save_editor.json_editor",
            "xbox_save_editor.corvette_optimizer",
            "nms_mapping.json", "NOTICE.txt", "LICENSE-LGPL-3.0.txt",
            "launch_xbox_app_broker.ps1", "native_storage_broker.ps1",
            "upx=False",
            '[str(ROOT / "run_xcse.py")]',
        ):
            self.assertIn(needed, text)
        self.assertNotIn("XboxSaveEditor", text)
        self.assertNotIn("xbox_save_editor.schedule_one", text)
        self.assertNotIn("upx=True", text)

    def test_build_scripts(self):
        exe_bat = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
        installer_bat = (ROOT / "build_windows_installer.bat").read_text(encoding="utf-8")
        run_bat = (ROOT / "run_windows.bat").read_text(encoding="utf-8")
        self.assertIn("24.0.7", exe_bat)
        self.assertIn("XCSE.spec", exe_bat)
        self.assertIn("dist\\XCSE\\XCSE.exe", exe_bat)
        self.assertIn("import tkinter", exe_bat)
        self.assertNotIn("XboxSaveEditor", exe_bat)
        self.assertIn("24.0.7", installer_bat)
        self.assertIn("XCSE.spec", installer_bat)
        self.assertIn("installer\\XCSE.iss", installer_bat)
        self.assertIn("XCSE_v24.0.7_Setup.exe", installer_bat)
        self.assertIn("dist\\XCSE\\XCSE.exe", installer_bat)
        self.assertIn("ISCC", installer_bat)
        self.assertIn("import tkinter", installer_bat)
        self.assertIn("py -m xbox_save_editor", run_bat)
        self.assertIn("pyinstaller>=6.10,<7", (ROOT / "requirements-build.txt").read_text(encoding="utf-8"))

    def test_documents_mention_current_version(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Version 24.0.7", readme)
        self.assertIn(PRODUCT, readme)
        self.assertIn(PUBLISHER, readme)
        self.assertIn("2026 Dagger Development Team", readme)
        self.assertIn("experimental", readme.lower())
        self.assertIn("EXE and installer were **not** compiled", readme)
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## [24.0.7]", changelog)
        self.assertIn(PUBLISHER, changelog)
        self.assertIn(COPYRIGHT, changelog)
        build_doc = (ROOT / "WINDOWS_BUILD_README.md").read_text(encoding="utf-8")
        self.assertIn("24.0.7", build_doc)
        self.assertIn("Output\\XCSE_v24.0.7_Setup.exe", build_doc)
        report = (ROOT / "TESTING_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("24.0.7", report)
        self.assertIn(PUBLISHER, report)

    def test_gui_uses_version_branding(self):
        gui = (ROOT / "xbox_save_editor" / "gui.py").read_text(encoding="utf-8")
        self.assertIn("f\"VERSION {APP_VERSION}\"", gui)
        self.assertIn("APP_PUBLISHER", gui)
        self.assertIn("APP_COPYRIGHT", gui)
        self.assertIn("APP_VERSION", gui)
        self.assertIn("CLOUD: EXPERIMENTAL", gui)
        main = (ROOT / "xbox_save_editor" / "__main__.py").read_text(encoding="utf-8")
        self.assertIn("from . import APP_NAME", main)


class AssetTests(unittest.TestCase):
    def test_icon_contains_expected_sizes(self):
        raw = (ROOT / "assets" / "xcse.ico").read_bytes()
        reserved, kind, count = struct.unpack("<HHH", raw[:6])
        self.assertEqual((reserved, kind), (0, 1))
        self.assertEqual(count, 5)
        sizes = []
        for index in range(count):
            width, height, _colors, _res, planes, bpp, length, offset = struct.unpack(
                "<BBBBHHII", raw[6 + 16 * index:22 + 16 * index])
            width = width or 256
            height = height or 256
            sizes.append(width)
            self.assertEqual(width, height)
            self.assertEqual((planes, bpp), (1, 32))
            blob = raw[offset:offset + length]
            self.assertEqual(blob[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", blob[16:24]), (width, height))
        self.assertEqual(sorted(sizes), [16, 32, 48, 64, 256])

    def test_logo_png_is_256(self):
        blob = (ROOT / "assets" / "xcse_logo.png").read_bytes()
        self.assertEqual(blob[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", blob[16:24]), (256, 256))

    def test_icon_generator_is_present(self):
        text = (ROOT / "tools" / "make_icon.py").read_text(encoding="utf-8")
        self.assertIn("assets", text)
        self.assertIn("xcse.ico", text)
        self.assertIn("zlib", text)
        self.assertIn("Not a Microsoft logo", text)


if __name__ == "__main__":
    unittest.main()
