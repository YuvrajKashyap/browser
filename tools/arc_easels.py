"""Preserve a user-selected Easel export intact, without rendering its pages."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import tempfile
from zipfile import ZipFile


@dataclass
class Collection:
    archive: Path
    checksum: str
    entries: list
    pages: list


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def preview_easels(source, scratch):
    archive = scratch / "Arc Easels.zip"
    with source.open("rb") as original, archive.open("xb") as copy:
        shutil.copyfileobj(original, copy)
    fingerprint = checksum(archive)
    if checksum(source) != fingerprint:
        raise ValueError("The Easel export changed during preview. Select it again.")
    entries, pages = [], []
    paths = {}
    with ZipFile(archive) as bundle:
        for member in bundle.infolist():
            name = member.orig_filename
            parts = name.removesuffix("/").split("/")
            if ("\\" in name or any(not part or part[-1] in ". " or PureWindowsPath(part).is_reserved()
                    or any(ord(c) < 32 or c in '<>:"|?*' for c in part) for part in parts)):
                raise ValueError("The Easel ZIP contains an unsafe Windows file name.")
            kind = stat.S_IFMT(member.external_attr >> 16)
            if member.flag_bits & 1 or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError("The Easel ZIP contains encrypted entries or links.")
            key = tuple(part.casefold() for part in parts)
            if key in paths:
                raise ValueError("The Easel ZIP contains duplicate paths.")
            paths[key] = member.is_dir()
            if member.is_dir():
                continue
            entries.append({"path": name, "bytes": member.file_size})
            if name.lower().endswith((".html", ".htm")):
                pages.append(name)
        if any(paths.get(key[:end]) is False for key in paths for end in range(1, len(key))):
            raise ValueError("The Easel ZIP contains overlapping file and folder paths.")
    if not pages:
        raise ValueError("Choose an Arc Easels ZIP containing exported HTML pages.")
    return Collection(archive, fingerprint, entries, pages)


def save_easels(collection, destination):
    if os.path.lexists(destination):
        raise FileExistsError("Choose a new folder for the Easel collection.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staged = Path(temporary) / "collection"
        staged.mkdir()
        archive = staged / "Arc Easels.zip"
        shutil.copyfile(collection.archive, archive)
        if checksum(archive) != collection.checksum:
            raise ValueError("The Easel archive differs from its preview.")
        inventory = {"archive": archive.name, "sha256": collection.checksum, "pages": collection.pages,
                     "files": collection.entries}
        (staged / "Inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
        staged.rename(destination)
    return destination / archive.name
