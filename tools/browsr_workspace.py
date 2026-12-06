"""Export or restore one closed Windows Browsr profile into a fresh user-data root."""
import argparse
from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import struct
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from tools.arc_history_transfer import stage_chromium_files
from tools.arc_profiles import count_bookmarks

SESSION = re.compile(r"Sessions/(Session|Tabs)_[0-9]{1,19}\Z")
PROFILE = re.compile(r"(Default|Profile [0-9]+)\Z")
FORMAT = "browsr-workspace-v1"
FIXED = {"Preferences", "Bookmarks", "History", "background.jpg"}


def _plain(path):
    """Forbid links, junctions and other reparse points in selected paths."""
    for entry in (path, *path.parents):
        if not os.path.lexists(entry):
            continue
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Expected a plain path: {entry}")


@contextmanager
def _closed_profile(user_data):
    # Chromium's Windows ProcessSingleton owns <user-data>/lockfile for the
    # lifetime of the browser. CREATE_NEW leaves even a stale file untouched.
    # Exclusive sharing also prevents a new browser from starting mid-copy.
    if os.name != "nt":
        raise OSError("Offline export requires the Windows Browsr profile lock.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    lock = user_data / "lockfile"
    handle = create(str(lock), 0x00010000 | 0x40000000, 0, None, 1,
                    0x04000000 | 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        if error in (5, 32, 80, 183):
            raise OSError("Close Browsr completely. The profile lock is occupied or inaccessible.")
        raise ctypes.WinError(error)
    try:
        yield
    finally:
        close(handle)


def _preferences(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid Preferences document")
    # Chromium stores dotted preference names as nested JSON dictionaries.
    selected = {"session": {"restore_on_startup": 1}}
    browsr = value.get("browsr", {})
    if not isinstance(browsr, dict):
        raise ValueError("Invalid Browsr preferences")
    for family, keys in (("spaces", ("catalog", "themes")), ("pins", ("catalog",)), ("favorites", ("home_icons",)),
                         ("sidebar", ("folder_rows", "folder_expanded"))):
        group = browsr.get(family, {})
        if not isinstance(group, dict):
            raise ValueError("Invalid shared Browsr catalog")
        for key in keys:
            if key not in group:
                continue
            if not isinstance(group[key], dict):
                raise ValueError("Invalid shared Browsr catalog")
            selected.setdefault("browsr", {}).setdefault(family, {})[key] = group[key]
    home = browsr.get("home", {})
    if not isinstance(home, dict):
        raise ValueError("Invalid home preferences")
    if "artwork_palette" in home:
        palette = home["artwork_palette"]
        # Nine painted palettes followed by Meadow in system, day and night modes.
        if type(palette) is not int or not 0 <= palette <= 11:
            raise ValueError("Invalid home artwork selection")
        selected.setdefault("browsr", {})["home"] = {"artwork_palette": palette}
    ntp = value.get("ntp", {})
    if (isinstance(ntp, dict) and ntp.get("custom_background_local_to_device") is True
            and not ntp.get("custom_background_local_to_device_id")):
        selected["ntp"] = {"custom_background_local_to_device": True}
        if "override_photo" in home:
            if type(home["override_photo"]) is not bool:
                raise ValueError("Invalid photo display preference")
            selected.setdefault("browsr", {}).setdefault("home", {})["override_photo"] = home["override_photo"]
    archive = browsr.get("archive", {})
    if not isinstance(archive, dict):
        raise ValueError("Invalid archive preferences")
    if "inactive_hours" in archive:
        hours = archive["inactive_hours"]
        if type(hours) is not int or hours not in (0, 12, 24, 168, 720):
            raise ValueError("Invalid automatic archive interval")
        selected.setdefault("browsr", {})["archive"] = {"inactive_hours": hours}
    rail = value.get("vertical_tabs", {})
    if not isinstance(rail, dict):
        raise ValueError("Invalid sidebar preferences")
    for key, expected in (("enabled", bool), ("expand_on_hover", bool),
                          ("collapsed_state", bool), ("uncollapsed_width", int)):
        if key in rail:
            if type(rail[key]) is not expected:
                raise ValueError("Invalid sidebar preference")
            selected.setdefault("vertical_tabs", {})[key] = rail[key]
    return selected


def _session(path):
    with path.open("rb") as data:
        if data.read(8) != b"SNSS\x03\x00\x00\x00":
            raise ValueError("Unsupported or encrypted native session format")
        marker = False
        while length := data.read(2):
            if len(length) != 2:
                raise ValueError("Truncated native session length")
            size, = struct.unpack("<H", length)
            command = data.read(size)
            if not size or len(command) != size:
                raise ValueError("Truncated native session command")
            marker |= command[0] == 255
        return marker


def _journal_shape(path, version):
    # Chromium writes a 16-bit clear length and a 32-bit ciphertext length.
    # Check the record boundaries without decoding any encrypted payload.
    _plain(path)
    width = 2 if version == 3 else 4
    lengths = hashlib.sha256()
    end = path.stat().st_size
    with path.open("rb") as stream:
        if stream.read(8) != b"SNSS" + struct.pack("<I", version):
            raise ValueError("Unrecognized session journal format")
        while stream.tell() < end:
            raw = stream.read(width)
            length = int.from_bytes(raw, "little")
            # Windows OSCrypt v10 uses a 3-byte prefix, a 12-byte nonce
            # and a 16-byte tag for each encrypted command.
            plain_length = length if version == 3 else length - 31
            if len(raw) != width or not 0 < plain_length <= 65535 or length > end - stream.tell():
                raise ValueError("Incomplete or unsupported session journal")
            lengths.update(struct.pack("<H", plain_length))
            if version == 5:
                if stream.read(3) not in (b"v10", b"v20"):
                    raise ValueError("Unsupported Windows session encryption format")
                length -= 3
            stream.seek(length, os.SEEK_CUR)
    return lengths.digest()


def _session_paths(profile):
    for name in ("Sessions", "Sessions_Encrypted"):
        _plain(profile / name)
    encrypted = profile / "Sessions_Encrypted"
    sessions = profile / "Sessions"
    if not sessions.is_dir():
        raise ValueError("No native Browsr session directory")
    paths = {}
    for entry in sessions.iterdir():
        name = "Sessions/" + entry.name
        if SESSION.fullmatch(name):
            _plain(entry)
            paths[name] = entry
    if not any(name.startswith("Sessions/Session_") for name in paths):
        raise ValueError("No native Browsr window session to restore")
    if encrypted.is_dir():
        for kind in ("Session", "Tabs"):
            twins = sorted(encrypted.glob(kind + "_*"), key=lambda p: p.name)
            if not twins:
                continue
            clear = sorted((p for p in paths.values() if p.name.startswith(kind + "_")), key=lambda p: p.name)
            if len(twins) != len(clear) or any(
                _journal_shape(a, 3) != _journal_shape(b, 5) for a, b in zip(clear, twins)
            ):
                raise ValueError("The encrypted session has no matching portable journal")
    return paths


def _stamp(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return (info.st_ino, info.st_size, info.st_mtime_ns)


def _digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def _members(archive):
    infos = archive.infolist()
    names = {i.filename for i in infos}
    if (len(names) != len(infos) or "manifest.json" not in names or
            any(i.orig_filename != i.filename or stat.S_ISLNK(i.external_attr >> 16) or
                i.filename not in FIXED | {"manifest.json"} and not SESSION.fullmatch(i.filename)
                for i in infos)):
        raise ValueError("Unexpected or repeated workspace archive member")
    if archive.getinfo("manifest.json").file_size > 1024 * 1024:
        raise ValueError("Workspace manifest is too large")
    manifest = json.loads(archive.read("manifest.json"))
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ValueError("Unsupported workspace archive")
    hashes = manifest.get("sha256")
    names.remove("manifest.json")
    if (not isinstance(hashes, dict) or set(hashes) != names or "Preferences" not in names
            or not any(n.startswith("Sessions/Session_") for n in names)
            or any(not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v)
                   for v in hashes.values())):
        raise ValueError("Invalid workspace manifest")
    return hashes


def _new_destination(path):
    path = Path(path).absolute()
    _plain(path)
    if os.path.lexists(path):
        raise FileExistsError(path)
    if not path.parent.is_dir():
        raise FileNotFoundError(path.parent)
    return path


def export_workspace(user_data, destination, profile="Default", history=False):
    root = Path(user_data).absolute()
    destination = _new_destination(destination)
    if not PROFILE.fullmatch(profile):
        raise ValueError("Choose Default or a numbered Chromium profile")
    source = root / profile
    _plain(source)
    if not source.is_dir():
        raise FileNotFoundError(source)
    if destination.is_relative_to(root):
        raise ValueError("Save the backup outside the browser user-data directory")
    with _closed_profile(root), tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        work = Path(temp)
        sessions = _session_paths(source)
        watched = list(sessions.values()) + [source / "Preferences", source / "Bookmarks", source / "background.jpg"]
        if history:
            watched += [source / s for s in ("History", "History-wal", "History-journal")]
        for path in watched:
            _plain(path)
        before = {p: _stamp(p) for p in watched}
        ready = False
        for name, path in sessions.items():
            if _session(path) and name.startswith("Sessions/Session_"):
                ready = True
        if not ready:
            raise ValueError("No native session contains Chromium's completed initial-state marker")
        prefs = work / "Preferences"
        selected = _preferences(json.loads((source / "Preferences").read_bytes()))
        prefs.write_text(json.dumps(selected), encoding="utf-8")
        files = {**sessions, "Preferences": prefs}
        if "ntp" in selected:
            if not (source / "background.jpg").is_file():
                raise ValueError("The selected local wallpaper is missing from the profile")
            files["background.jpg"] = source / "background.jpg"
        if (source / "Bookmarks").is_file():
            count_bookmarks(source / "Bookmarks")
            files["Bookmarks"] = source / "Bookmarks"
        if history and (source / "History").exists():
            # The helper does journal recovery and SQLite backup in a private copy.
            stage_chromium_files(source, work)
            files["History"] = work / "Default/History"
        hashes = {name: _digest(path) for name, path in files.items()}
        staged = work / "workspace.zip"
        with ZipFile(staged, "x", ZIP_DEFLATED) as archive:
            for name, path in files.items():
                archive.write(path, name)
            archive.writestr("manifest.json", json.dumps({"format": FORMAT, "sha256": hashes}))
        with ZipFile(staged) as archive:
            for name, expected in _members(archive).items():
                with archive.open(name) as member:
                    if hashlib.file_digest(member, "sha256").hexdigest() != expected:
                        raise ValueError("Workspace verification failed")
        if sessions != _session_paths(source) or before != {p: _stamp(p) for p in watched}:
            raise OSError("Profile files changed while exporting. Close Browsr and retry.")
        # Windows rename publishes on the same volume and fails if another
        # writer claimed the destination. Works on removable exFAT as well.
        staged.rename(destination)
    return hashes


def restore_workspace(source, destination):
    if os.name != "nt":
        raise OSError("Restore requires Windows.")
    source = Path(source).absolute()
    _plain(source)
    destination = _new_destination(destination)
    with ZipFile(source) as archive, tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        hashes = _members(archive)
        needed = sum(archive.getinfo(n).file_size for n in hashes)
        if needed > shutil.disk_usage(destination.parent).free:
            raise OSError("The selected destination does not have enough free space")
        root = Path(temp) / "restored"
        profile = root / "Default"
        (profile / "Sessions").mkdir(parents=True)
        ready = False
        for name, expected in hashes.items():
            file = profile / name
            with archive.open(name) as reader, file.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
            if _digest(file) != expected:
                raise ValueError("Workspace recovery checksum mismatch")
            if SESSION.fullmatch(name):
                if _session(file) and name.startswith("Sessions/Session_"):
                    ready = True
            elif name == "Preferences":
                prefs = json.loads(file.read_bytes())
                if ("ntp" in prefs) != ("background.jpg" in hashes):
                    raise ValueError("The wallpaper and its setting must be restored together")
                if prefs != _preferences(prefs):
                    raise ValueError("Preferences contain fields outside the workspace format")
            elif name == "Bookmarks":
                count_bookmarks(file)
            elif name == "History":
                with closing(sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                    db.execute("PRAGMA trusted_schema=OFF")
                    pages = db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='urls'")
                    if not pages.fetchone() or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise ValueError("Invalid restored history database")
        if not ready:
            raise ValueError("No complete native session in archive")
        root.rename(destination)
    return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    export = actions.add_parser("export")
    export.add_argument("user_data", type=Path)
    export.add_argument("destination", type=Path)
    export.add_argument("--profile", default="Default")
    export.add_argument("--history", action="store_true")
    restore = actions.add_parser("restore")
    restore.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "export":
            files = export_workspace(args.user_data, args.destination, args.profile, args.history)
        else:
            files = restore_workspace(args.archive, args.destination)
    except (BadZipFile, OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{args.action.capitalize()} complete. Verified {len(files)} workspace files.")


if __name__ == "__main__":
    main()
