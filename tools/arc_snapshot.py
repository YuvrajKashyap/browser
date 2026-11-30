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
    if not isinstance(entries, list) or len(entries) % 2:
        raise ValueError("Incomplete Arc key/value list")
    result = {}
    for key, value in zip(entries[::2], entries[1::2]):
        if not isinstance(key, str) or key in result or not isinstance(value, dict):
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
            items = pairs(container["items"])
            spaces = pairs(container["spaces"])
            summaries.append({"spaces": len(spaces), "items": len(items),
                              "tabs": sum("tab" in item["data"] for item in items.values())})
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Offline Arc workspace folder")
    parser.add_argument("destination", type=Path, help="New private ZIP on an NTFS volume")
    args = parser.parse_args()
    print(json.dumps(snapshot(args.source, args.destination), indent=2))
