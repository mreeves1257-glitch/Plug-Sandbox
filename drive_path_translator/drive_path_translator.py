"""Stage an approved Google Drive resource folder under AI_COMP_RESOURCE_BANK.
Read-only Drive access. Requires google-auth and requests at runtime.
"""
from pathlib import Path
import hashlib
import os
import re
import shutil
import tempfile
import threading

_LOCK = threading.Lock()
_FOLDER = "application/vnd.google-apps.folder"
_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def _name(value):
    if not isinstance(value, str) or value in ("", ".", "..") or any(c in value for c in "/\\\0"):
        raise ValueError("Unsafe Drive filename")
    return value


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid Drive ID")
    return value


class DriveReader:
    def __init__(self):
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
        self.session = AuthorizedSession(credentials)

    def children(self, folder):
        folder = _id(folder)
        token = None
        while True:
            params = {"q": f"'{folder}' in parents and trashed = false",
                      "fields": "nextPageToken,files(id,name,mimeType,md5Checksum,size)",
                      "pageSize": 1000}
            if token:
                params["pageToken"] = token
            response = self.session.get("https://www.googleapis.com/drive/v3/files",
                                        params=params, timeout=60)
            response.raise_for_status()
            data = response.json()
            yield from data.get("files", [])
            token = data.get("nextPageToken")
            if not token:
                return

    def download(self, item, target):
        file_id = _id(item["id"])
        with self.session.get(f"https://www.googleapis.com/drive/v3/files/{file_id}",
                              params={"alt": "media"}, stream=True, timeout=120) as response:
            response.raise_for_status()
            digest = hashlib.md5()
            size = 0
            with target.open("wb") as output:
                for chunk in response.iter_content(1024 * 1024):
                    if chunk:
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
        if item.get("size") is not None and size != int(item["size"]):
            raise ValueError("Drive file size mismatch")
        if item.get("md5Checksum") and digest.hexdigest() != item["md5Checksum"]:
            raise ValueError("Drive file checksum mismatch")


def stage_resource(resource_id, folder_id, bank_root, reader=None):
    """Materialize one explicitly mapped folder. Never writes to Drive.
    Returns bank_root/resource_id. Call once per worker start; do not refresh
    while a renderer is using the staged files.
    """
    resource_id = _name(resource_id)
    folder_id = _id(folder_id)
    root = Path(bank_root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / resource_id
    with _LOCK:
        if destination.exists():
            raise FileExistsError("Resource already staged; choose a fresh cache root")
        temporary = Path(tempfile.mkdtemp(prefix=".drive-stage-", dir=root))
        try:
            reader = reader or DriveReader()
            visited = set()
            def visit(folder, local):
                if folder in visited:
                    raise ValueError("Repeated Drive folder")
                visited.add(folder)
                names = set()
                for item in reader.children(folder):
                    name = _name(item["name"])
                    if name in names:
                        raise ValueError("Duplicate Drive filename: " + name)
                    names.add(name)
                    path = local / name
                    mime = item["mimeType"]
                    if mime == _FOLDER:
                        path.mkdir()
                        visit(_id(item["id"]), path)
                    elif mime.startswith("application/vnd.google-apps."):
                        raise ValueError("Unsupported Drive item: " + name)
                    else:
                        reader.download(item, path)
            visit(folder_id, temporary)
            temporary.rename(destination)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
    return destination
