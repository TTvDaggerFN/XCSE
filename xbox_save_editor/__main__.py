"""Application entry point for ``python -m xbox_save_editor`` and XCSE.exe.

The frozen app starts from ``run_xcse.py`` in the project root. This module also
works when it is started directly as a script from the project folder.
"""
from __future__ import annotations

import sys

if __package__ in (None, ""):
    # Direct run: python xbox_save_editor\__main__.py (no parent package).
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from xbox_save_editor import APP_NAME
else:
    from . import APP_NAME


def run() -> int:
    try:
        if __package__ in (None, ""):
            from xbox_save_editor.gui import main
        else:
            from .gui import main
        main()
        return 0
    except Exception as exc:  # keep a trace for a windowed EXE without a console
        try:
            from xbox_save_editor.app_logging import log_event
            log_event(f"Fatal startup error: {type(exc).__name__}: {exc}", name="xcse")
        except Exception:
            pass
        try:
            import tkinter.messagebox as messagebox
            messagebox.showerror(
                f"{APP_NAME} could not start",
                f"{APP_NAME} could not start.\n\n{type(exc).__name__}: {exc}\n\n"
                "See the log under %LOCALAPPDATA%\\XboxSaveEditor\\logs.",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(run())
