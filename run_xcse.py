"""Frozen-app entry point for XCSE - Xbox Cloud Save Editor 24.0.1.

PyInstaller runs its entry script as a top-level module named ``__main__`` with no
parent package, so relative imports fail there. The spec therefore starts from
this small launcher, which uses absolute imports only. Do not start the frozen
app from ``xbox_save_editor\\__main__.py``: that file uses package-relative imports.
"""
from __future__ import annotations

import sys

from xbox_save_editor.__main__ import run

if __name__ == "__main__":
    sys.exit(run())
