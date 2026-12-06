"""Stage an explicitly selected Chromium profile in a fresh offline destination."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from tools.arc_profiles import count_bookmarks


def _stamp(path):
    if path.is_symlink():
        raise ValueError(f"Arc profile file is a symbolic link: {path.name}")
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_size, info.st_mtime_ns, info.st_ino


def stage_chromium_files(source_profile: Path, fresh_user_data: Path):
    target = fresh_user_data / "Default"
    if target.exists():
        raise FileExistsError(target)
    if not source_profile.is_dir():
        raise FileNotFoundError(source_profile)
    names = ("Bookmarks", "History", "History-wal", "History-journal")
    counts = {}
    with tempfile.TemporaryDirectory(dir=fresh_user_data) as directory:
        private = Path(directory)
        copies = private / "source"
        copies.mkdir()
        staged = private / "Default"
        staged.mkdir()
        for attempt in range(3):
            before = {name: _stamp(source_profile / name) for name in names}
            for name, stamp in before.items():
                destination = copies / name
                if stamp is None:
                    destination.unlink(missing_ok=True)
                else:
                    try:
                        shutil.copyfile(source_profile / name, destination)
                    except FileNotFoundError:
                        break
            else:
                if before == {name: _stamp(source_profile / name) for name in names}:
                    break
            if attempt == 2:
                raise OSError("Arc changed its profile during the copy. Retry when it is idle.")
        if (copies / "Bookmarks").exists():
            counts["bookmarks"] = count_bookmarks(copies / "Bookmarks")
            os.replace(copies / "Bookmarks", staged / "Bookmarks")
        if (copies / "History").exists():
            # Recover journals and read SQLite pages only inside the private copy.
            with closing(sqlite3.connect(copies / "History")) as source, closing(
                    sqlite3.connect(staged / "History")) as destination:
                source.execute("PRAGMA trusted_schema=OFF")
                source.backup(destination)
                destination.execute("PRAGMA trusted_schema=OFF")
                destination.execute("PRAGMA journal_mode=DELETE")
                if destination.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("History copy failed SQLite integrity verification")
                tables = {row[0] for row in destination.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if "urls" not in tables:
                    raise ValueError("Unrecognized Chromium history database")
                for category, table in (("history_pages", "urls"), ("visits", "visits"),
                                        ("downloads", "downloads")):
                    if table in tables:
                        counts[category] = destination.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        staged.rename(target)
    return counts
