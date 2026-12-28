"""Download a verified copy of a game's Xbox cloud saves. Nothing is uploaded and no lock is taken."""
from datetime import datetime
from pathlib import Path

from ..core import scan_local_saves
from . import backup, discovery, games, native_bridge, workspaces
from .storage import Storage
from .transport import Transport

SCRIPTS = Path(__file__).parent / "windows"


def local_pfn(game):
    """The game's package family name: the saved one, else (for NMS) the installed package, else ''."""
    if game["pfn"]:
        return game["pfn"]
    if game["title_id"] != games.NMS["title_id"]:
        return ""  # built-in presets (Schedule I) carry their own PFN
    package = next((e["package"] for e in scan_local_saves() if "nomanssky" in e["package"].lower()), "")
    if not package:
        return ""
    # An installed package folder is Name_Version_Arch__PublisherId; its package
    # family name (PFN) is Name_PublisherId. Never guess beyond that form.
    parts = package.split("_")
    if len(parts) >= 2 and parts[0] and parts[-1]:
        return parts[0] + "_" + parts[-1]
    return ""


def download(game, out_root, confirm, log):
    """confirm(gamertag) -> bool. Returns (folder, container count), or None if the user declines."""
    game_info = games.activate(game)
    data = Path(out_root) / "xbox-cloud"
    report = {}
    broker = native_bridge.start(None, data_dir=data, scripts_dir=SCRIPTS, log=log)
    try:
        # Used only when Title Hub leaves the PFN out.
        discovery.GTA6_PFN = local_pfn(game_info)
        game = discovery.discover(broker, report)[0]
        gamertag = broker.state.get("gamertag", "")
    finally:
        broker.close()
    if not game_info.get("scid"):
        # Schedule I has no public SCID: bind the rest of this work to the SCID Title Hub gave.
        game_info = {**game_info, "scid": game["target"]["scid"]}
        games.activate(game_info)
    log(discovery.summary(report, gamertag))
    if not report["inHistory"]:
        raise RuntimeError("%s (Title ID %s) is not in this account's Xbox game history. Nothing was downloaded. "
                           "Start the game once on this account and check its privacy settings."
                           % (game_info["name"], game_info["title_id"]))
    log("SCID: " + ("NOT confirmed by Title Hub; using the saved one" if "scid" in report["filled"]
                    else "confirmed by Title Hub"))
    if not confirm(gamertag):
        return None
    broker = native_bridge.start(game["target"], data_dir=data, scripts_dir=SCRIPTS, log=log)
    try:
        storage = Storage(Transport(broker, log=log), native_bridge.NativeIdentity(broker), game["target"])
        folder = data / "downloads" / (workspaces.safe_name(game_info["name"]) + "_" + datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f"))
        result = backup.backup(storage, folder)
        workspaces.create(folder)
    finally:
        broker.close()
    return folder, len(result["containers"])
