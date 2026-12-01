"""Preserve Arc workspace data from a recovery folder for later migration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

FILES = ("StorableSidebar.json", "StorableWindows.json", "StorableSessionRestorationData.json",
         "StorableArchive.json", "StorableArchiveItems.json")


def pairs(entries):
    if not isinstance(entries, list):
        raise ValueError("Incomplete Arc key/value list")
    if entries and all(isinstance(record, dict) for record in entries):
        rows = ((record.get("id"), record) for record in entries)
    else:
        if len(entries) % 2:
            raise ValueError("Incomplete Arc key/value list")
        rows = zip(entries[::2], entries[1::2])
    result = {}
    for key, value in rows:
        if not isinstance(key, str) or not key or key in result or not isinstance(value, dict):
            raise ValueError("Invalid or repeated Arc record")
        result[key] = value
    return result


def snapshot(source, destination):
    if destination.exists():
        raise FileExistsError(destination)
    payload = {name: (source / name).read_bytes() for name in FILES if (source / name).is_file()}
    sidebar = json.loads(payload[FILES[0]])["sidebar"]
    summaries = []
    for container in sidebar["containers"]:
        if "items" in container or "spaces" in container:
            items = pairs(container.get("items", []))
            spaces = pairs(container.get("spaces", []))
            summaries.append({"spaces": len(spaces), "items": len(items),
                              "tabs": sum(isinstance(item.get("data"), dict) and "tab" in item["data"]
                                          for item in items.values())})
    if not summaries:
        raise ValueError("Unrecognized sidebar structure")
    manifest = {"format": 1, "containers": summaries,
                "missing": [name for name in FILES if name not in payload],
                "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}}
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "workspace.zip"
        with ZipFile(staged, "w", ZIP_DEFLATED) as archive:
            for name, data in payload.items():
                archive.writestr(name, data)
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        with ZipFile(staged) as archive:
            for name, expected in manifest["sha256"].items():
                if hashlib.sha256(archive.read(name)).hexdigest() != expected:
                    raise ValueError("Backup verification failed")
        os.link(staged, destination)
    return manifest


def restore(source, destination):
    """Recover the verified source documents into a new offline directory."""
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "recovered"
        staged.mkdir()
        with ZipFile(source) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or set(names) - {*FILES, "manifest.json"}:
                raise ValueError("Unexpected or repeated archive member")
            manifest = json.loads(archive.read("manifest.json"))
            hashes = manifest["sha256"]
            if (manifest.get("format") != 1 or FILES[0] not in hashes
                    or set(hashes) != set(names) - {"manifest.json"}):
                raise ValueError("Invalid workspace manifest")
            for name, expected in hashes.items():
                digest = hashlib.sha256()
                with archive.open(name) as reader, (staged / name).open("xb") as writer:
                    while chunk := reader.read(1024 * 1024):
                        digest.update(chunk)
                        writer.write(chunk)
                if digest.hexdigest() != expected:
                    raise ValueError("Recovery checksum mismatch")
        staged.rename(destination)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Offline Arc workspace folder")
    parser.add_argument("destination", type=Path, help="New private ZIP on an NTFS volume")
    args = parser.parse_args()
    action = restore if args.source.is_file() else snapshot
    print(json.dumps(action(args.source, args.destination), indent=2))
