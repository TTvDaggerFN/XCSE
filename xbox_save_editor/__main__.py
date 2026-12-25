"""Application entry point for ``python -m xbox_save_editor`` and XCSE.exe."""
from __future__ import annotations

import sys

from . import APP_NAME


def run() -> int:
    try:
        from .gui import main
        main()
        return 0
    except Exception as exc:  # keep a trace for a windowed EXE without a console
        try:
            from .app_logging import log_event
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
