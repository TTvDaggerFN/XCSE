# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for XCSE - Xbox Cloud Save Editor 24.0.6.

Build on Windows 10/11 x64 with:
    py -m PyInstaller --noconfirm --clean XCSE.spec
Output:
    dist\\XCSE\\XCSE.exe   (one-folder application; keep the whole folder together)
"""
from pathlib import Path

ROOT = Path(SPECPATH).resolve()
NMS = ROOT / "xbox_save_editor" / "nms_cloud"

# Backend modules are loaded by name at run time, so list them explicitly.
NMS_MODULES = [
    "backup", "common", "discovery", "download", "errors", "games", "native_bridge",
    "nmse", "repair", "save_codec", "settlements", "storage", "transport", "upload", "uploads",
    "workspaces",
]
hiddenimports = ["xbox_save_editor.nms_cloud." + name for name in NMS_MODULES] + [
    "xbox_save_editor.save_editor", "xbox_save_editor.json_editor",
    "xbox_save_editor.schedule_one", "xbox_save_editor.corvette_optimizer",
]

a = Analysis(
    # Entry script must use absolute imports only: PyInstaller runs it as a
    # top-level module with no parent package (do not use xbox_save_editor/__main__.py).
    [str(ROOT / "run_xcse.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(NMS / "windows" / "launch_xbox_app_broker.ps1"), "xbox_save_editor/nms_cloud/windows"),
        (str(NMS / "windows" / "native_storage_broker.ps1"), "xbox_save_editor/nms_cloud/windows"),
        (str(NMS / "LICENSE"), "xbox_save_editor/nms_cloud"),
        (str(ROOT / "xbox_save_editor" / "data" / "nms_mapping.json"), "xbox_save_editor/data"),
        (str(ROOT / "xbox_save_editor" / "data" / "NOTICE.txt"), "xbox_save_editor/data"),
        (str(ROOT / "xbox_save_editor" / "data" / "LICENSE-LGPL-3.0.txt"), "xbox_save_editor/data"),
        (str(ROOT / "assets" / "xcse.ico"), "assets"),
        (str(ROOT / "assets" / "xcse_logo.png"), "assets"),
        (str(ROOT / "title_metadata.json"), "."),
        (str(ROOT / "title_metadata.template.json"), "."),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tests", "tools"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="XCSE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "assets" / "xcse.ico"),
    version=str(ROOT / "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="XCSE",
)
