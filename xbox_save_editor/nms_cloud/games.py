"""The games the cloud tool knows. One is active at a time, and the broker only reaches that game's storage."""
import json
import os
import re
import uuid
from pathlib import Path

from ..core import APPDATA
from . import common, discovery, native_bridge

SCRIPTS = Path(__file__).parent / "windows"
FILE = APPDATA / "games.json"
NMS = {"name": "No Man's Sky", "title_id": "964706972", "scid": "29070100-b936-489a-bce8-b9af3980429c", "pfn": ""}
# Schedule I (Game Preview): public Title ID and package family name. Its SCID
# is not public, so it is read from Xbox Title Hub at download time.
SCHEDULE_I = {"name": "Schedule I", "title_id": "2096160122", "scid": "",
              "pfn": "TylersVideoGameStudio.ScheduleI_fqd73tm7teh7p"}
BUILTINS = (NMS, SCHEDULE_I)
SCHEDULE_I_SCID_SUFFIX = format(int(SCHEDULE_I["title_id"]), "08x")


def clean(game, *, allow_missing_scid=False):
    """A checked copy of a game record. Raises ValueError with what is wrong."""
    g = {k: str(game.get(k) or "").strip() for k in ("name", "title_id", "scid", "pfn")}
    if not g["name"]:
        raise ValueError("A game name is required.")
    if not re.fullmatch(r"[0-9]{1,10}", g["title_id"]) or not int(g["title_id"]):
        raise ValueError("The Title ID must be a decimal number.")
    if not g["scid"]:
        if not allow_missing_scid:
            raise ValueError("A valid SCID UUID is required.")
    else:
        g["scid"] = str(uuid.UUID(g["scid"]))
        if not int(uuid.UUID(g["scid"])):
            raise ValueError("The SCID cannot be all zeros.")
    if g["pfn"] and not re.fullmatch(r"[A-Za-z0-9.\-]+_[A-Za-z0-9]+", g["pfn"]):
        raise ValueError("That package family name is not valid.")
    return g


def load():
    builtin_ids = {g["title_id"] for g in BUILTINS}
    games = [dict(g) for g in BUILTINS]
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return games
    for item in saved if isinstance(saved, list) else []:
        try:
            g = clean(item)
        except (ValueError, AttributeError):
            continue
        if g["title_id"] not in builtin_ids:
            games.append(g)
    return games


def add(game):
    game = clean(game)
    builtin_ids = {g["title_id"] for g in BUILTINS}
    others = [g for g in load() if g["title_id"] not in builtin_ids and g["title_id"] != game["title_id"]]
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(others + [game], indent=2), encoding="utf-8")
    os.replace(temp, FILE)
    return game


def by_title(title_id):
    game = next((g for g in load() if g["title_id"] == str(title_id)), None)
    if not game:
        raise ValueError("Add this game (Title ID %s) to the app first." % title_id)
    return game


def activate(game):
    """Points discovery, the target check and the broker at this game."""
    allow_missing = (str(game.get("title_id") or "") == SCHEDULE_I["title_id"]
                     and not str(game.get("scid") or "").strip())
    game = clean(game, allow_missing_scid=allow_missing)
    if game["scid"]:
        suffix = game["scid"]                       # the whole known SCID must match
    elif game["title_id"] == SCHEDULE_I["title_id"]:
        suffix = SCHEDULE_I_SCID_SUFFIX             # SCID read from Title Hub must belong to this title
    else:
        suffix = ""
    for module in (common, discovery):
        module.GTA6_TITLE_ID = game["title_id"]
        module.GTA6_SCID = game["scid"]
        module.GTA6_SCID_SUFFIX = suffix
        module.GTA6_NAME = game["name"]
        module.GTA6_PFN = game["pfn"]
    return game


def search(out_root, text, log):
    """Games in the signed-in account's Xbox history whose name contains text."""
    broker = native_bridge.start(None, data_dir=Path(out_root) / "xbox-cloud", scripts_dir=SCRIPTS, log=log)
    try:
        url = discovery.history_url(broker.state["xuid"]) + "?maxItems=1000"
        titles = discovery.ask(broker, url)["titles"]
    finally:
        broker.close()
    wanted = text.strip().casefold()
    return [{"name": str(t.get("name") or ""), "title_id": str(t.get("titleId") or ""),
             "scid": str(t.get("serviceConfigId") or t.get("scid") or ""), "pfn": str(t.get("pfn") or "")}
            for t in titles if isinstance(t, dict) and wanted in str(t.get("name") or "").casefold()]
