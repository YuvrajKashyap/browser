"""Inventory an offline Chromium user-data directory before Arc migration."""
from contextlib import closing
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile


def count_bookmarks(path):
    roots = json.loads(path.read_bytes())["roots"]
    stack = list(roots.values())
    count = 0
    while stack:
        node = stack.pop()
        if node["type"] == "folder":
            stack.extend(node.get("children", []))
        elif node["type"] == "url":
            count += 1
    return count


def count_history(path):
    # SQLite may create a shared-memory file even for a read-only connection.
    # Query a private copy with its journal so the source remains byte-for-byte intact.
    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory) / path.name
        shutil.copyfile(path, copy)
        for suffix in ("-journal", "-wal"):
            journal = path.with_name(path.name + suffix)
            if journal.is_file():
                shutil.copyfile(journal, copy.with_name(copy.name + suffix))
        with closing(sqlite3.connect(copy)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            counts = {}
            for name, table in (("history_pages", "urls"), ("downloads", "downloads")):
                if table in tables:
                    counts[name] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            return counts


def inspect_profiles(root):
    root = Path(root)
    settings = root / "Local State"
    names = {}
    if settings.is_file():
        names = json.loads(settings.read_bytes()).get("profile", {}).get("info_cache", {})
    report = {}
    for folder in sorted(root.iterdir(), key=lambda entry: entry.name):
        name = folder.name
        if name not in names and not re.fullmatch(r"Default|Profile [0-9]+", name):
            continue
        if not folder.is_dir() or folder.resolve().parent != root.resolve():
            continue
        counts, unreadable = {}, []
        for filename, read in (("Bookmarks", count_bookmarks), ("History", count_history)):
            path = folder / filename
            if not path.is_file():
                continue
            try:
                if filename == "Bookmarks":
                    counts["bookmarks"] = read(path)
                else:
                    counts.update(read(path))
            except (OSError, ValueError, KeyError, TypeError, sqlite3.DatabaseError):
                unreadable.append(filename)
        needs_action = [category for category, filename in (
            ("passwords", "Login Data"), ("site sign-ins", "Network/Cookies"),
            ("extensions", "Extensions"), ("autofill", "Web Data"))
            if (folder / filename).exists()]
        report[name] = {"name": names.get(name, {}).get("name", name), "counts": counts,
                        "requires_user_action": needs_action, "unreadable": unreadable}
    return report
