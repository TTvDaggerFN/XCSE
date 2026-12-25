"""In-memory fake Xbox Connected Storage for tests. No network, no real account."""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path

from xbox_save_editor.nms_cloud import backup as cloud_backup, errors, transport, workspaces

NMS_TARGET = {
    "name": "No Man's Sky",
    "title_id": "964706972",
    "scid": "29070100-b936-489a-bce8-9af3980429c".replace("9af", "b9af"),
    "pfn": "HelloGames.NoMansSky_8wekyb3d8bbwe",
    "xuid": "2533274891234567",
}
NMS_TARGET["scid"] = "29070100-b936-489a-bce8-b9af3980429c"


class FakeAudit:
    def __init__(self):
        self.environment = "microsoft-live"
        self.events = []

    def emit(self, **fields):
        self.events.append(fields)


class FakeHttp:
    def __init__(self):
        self.audit = FakeAudit()
        self.mock = True


class FakeIdentity:
    def __init__(self, xuid):
        self.xuid = xuid
        self.signer = None
        self.token = self

    def validate(self):
        return True

    def authorization_header(self):
        return "NativeBroker-PerRequest-Credentials"


class FakeStorage:
    """Small in-memory Storage stand-in implementing the methods uploads.py uses."""

    def __init__(self, target=None, atoms=None, filename="Slot0,SavedGame", display="Slot 0"):
        self.target = copy.deepcopy(target or NMS_TARGET)
        self.identity = FakeIdentity(self.target["xuid"])
        self.http = FakeHttp()
        self.lock_ext = None
        self.lock_held = False
        self.lock_released = False
        self.lock_released_uploaded = None
        self.lock_conflict = False
        self.release_error = None
        self.updates = []
        self.uploaded_atoms = []
        self._blobs = {}
        self._counter = 0
        self._containers = {}
        initial = atoms or {"data": b'{"PlayerStateData":{"SettlementStatesV2":[]}}', "meta": b'{"version":1}'}
        self._containers[filename] = {"fileName": filename, "displayName": display, "etag": "etag-1", "atoms": {}}
        for name, data in initial.items():
            self._containers[filename]["atoms"][name] = self._new_blob(data)

    def _new_blob(self, data: bytes) -> str:
        self._counter += 1
        ident = str(uuid.uuid5(uuid.NAMESPACE_URL, f"xcse-test-{self._counter}-{len(data)}"))
        self._blobs[ident] = bytes(data)
        return ident

    def list_containers(self):
        containers = [{"fileName": c["fileName"], "displayName": c["displayName"], "etag": c["etag"]}
                      for c in self._containers.values()]
        pages = [{"payload": {"blobs": copy.deepcopy(containers)}, "raw_body_hex": "00"}]
        return containers, pages

    def manifest(self, filename):
        container = self._containers[filename]
        manifest = {"atoms": {name: ident + ",binary" for name, ident in container["atoms"].items()}}
        response = transport.Response(200, {"etag": container["etag"]}, json.dumps(manifest).encode())
        return manifest, response

    def download(self, atom):
        return self._blobs[atom.split(",")[0]]

    def upload_atom(self, atom, data, progress, **kwargs):
        self._blobs[atom] = bytes(data)
        self.uploaded_atoms.append(atom)
        progress("CommitAtom", atom)

    def update(self, container, manifest, etag):
        name = container["fileName"]
        current = self._containers[name]
        if etag != current["etag"]:
            raise transport.ServiceError("UpdateSavedGame", 412, code="precondition")
        current["atoms"] = {a["name"]: a["atom"].split(",")[0] for a in _atoms_list(manifest)}
        current["etag"] = f"etag-{int(current['etag'].split('-')[-1]) + 1}"
        self.updates.append({"name": name, "etag": etag, "atoms": dict(current["atoms"])})

    def acquire_lock(self):
        if self.lock_conflict:
            self.lock_ext = None
            raise transport.ServiceError("AcquireLock", 409, code="2019", description="The requested context is locked by another client")
        self.lock_ext = "fake-lock-id"
        self.lock_held = True
        return {"ok": True}

    def release_lock(self, uploaded=False):
        self.lock_released_uploaded = uploaded
        if self.release_error:
            raise self.release_error
        self.lock_held = False
        self.lock_released = True
        self.lock_ext = None

    def release_leftover(self):
        return None

    # Test helpers -------------------------------------------------------
    def external_change(self, filename="Slot0,SavedGame", new_data=b'{"changed":"on another device"}', etag="etag-999"):
        container = self._containers[filename]
        container["atoms"]["data"] = self._new_blob(new_data)
        container["etag"] = etag

    def current_data(self, filename="Slot0,SavedGame", atom_name="data") -> bytes:
        return self._blobs[self._containers[filename]["atoms"][atom_name]]


def _atoms_list(manifest):
    raw = manifest.get("atoms", manifest.get("Atoms"))
    if isinstance(raw, dict):
        return [{"name": name, "atom": atom} for name, atom in raw.items()]
    return raw


def make_download(tmp_path: Path, *, storage: FakeStorage | None = None, name: str = "No Man's Sky_test") -> tuple[Path, FakeStorage]:
    """Create a real, verified cloud download folder with an editable workspace."""
    storage = storage or FakeStorage()
    folder = Path(tmp_path) / "xbox-cloud" / "downloads" / name
    result = cloud_backup.backup(storage, folder)
    workspaces.create(folder)
    assert cloud_backup.verify(folder) == result
    return folder, storage


def editable_path(folder: Path, atom_name: str = "data") -> Path:
    workspace, _backup = workspaces.load(folder)
    for container in workspace["containers"]:
        for item in container["files"]:
            if item["name"] == atom_name:
                return Path(folder) / item["path"]
    raise AssertionError("atom not found: " + atom_name)
