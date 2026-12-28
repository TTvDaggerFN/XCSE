"""Send a download's edited files back, or restore that download's original files."""
from datetime import datetime
from pathlib import Path

from . import games, native_bridge, uploads, workspaces
from .storage import Storage
from .transport import Transport

SCRIPTS = Path(__file__).parent / "windows"


def upload(folder, mode, out_root, confirm, log):
    """mode is "edited" or "restore". confirm(summary) -> bool. Returns the journal, or None if declined."""
    folder, data = Path(folder), Path(out_root) / "xbox-cloud"
    _, original = workspaces.load(folder)
    game = games.by_title(original["target"]["title_id"])
    if not game.get("scid") and original["target"].get("scid"):
        # Schedule I: use the SCID this download came from, not a fresh lookup.
        game = {**game, "scid": original["target"]["scid"]}
    games.activate(game)
    saves = workspaces.describe(folder)
    names = [s["name"] for s in saves if mode == "restore" or s["changed"]]
    if not names:
        raise RuntimeError("No files under 'editable' have changed. Nothing to upload.")
    run = data / "uploads" / datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    uploads.prepare(folder, names, mode, run)
    lines = ["%s: %s (%d -> %d bytes)" % (s["displayName"], f["name"], f["originalSize"], f["size"])
             for s in saves for f in s["files"] if mode == "edited" and f["changed"]]
    what = "\n".join(lines) or "Restore the original files of %d save(s)" % len(names)
    if not confirm(original["target"]["name"] + "\n" + what):
        return None
    target = original["target"]
    broker = native_bridge.start(target, data_dir=data, scripts_dir=SCRIPTS, log=log)
    try:
        storage = Storage(Transport(broker, log=log), native_bridge.NativeIdentity(broker), target,
                          lock_file=data / "locks.json")
        journal = uploads.execute(storage, run, run / "after-upload")
    except Exception:
        log("Upload did not finish. See journal.json and before-upload in %s" % run)
        raise
    finally:
        broker.close()
    return journal
