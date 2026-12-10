"""Optional local Windows profile migration. No plaintext or remote exports."""
import base64
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time


def eligible(source):
    from tools.arc_migrate import default_arc_folder
    local = default_arc_folder()
    return bool(os.name == "nt" and local and source == local == local.resolve())


def private_destination():
    import uuid
    root = Path(os.environ["LOCALAPPDATA"]) / "Browsr/Workspaces"
    if root.resolve() != root or root.drive.startswith("\\\\"):
        raise ValueError("Choose a local Windows account without redirected workspace folders.")
    root.mkdir(parents=True, exist_ok=True)
    return root / ("Arc-" + uuid.uuid4().hex[:12])


@contextmanager
def _read_guard(path):
    if os.name != "nt":
        yield
        return
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    # Share reads only. An active writer must close before staging can begin.
    handle = create(str(path), 0x80000000, 1, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ValueError("Quit Arc completely and retry the site import.")
    try:
        yield
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def stage_sites(profile, target):
    """Only called inside the new private staging tree after interactive consent."""
    store = profile / "Network/Cookies"
    state = profile.parent / "Local State"
    if (target / "Local State").exists() or (target / "Default/Network").exists():
        raise ValueError("Site data requires a fresh profile.")
    if any(p.resolve() != p for p in (store, state, target)):
        raise ValueError("Linked site data is not supported.")
    if not store.exists():
        return {"copied": 0, "skipped": 0}
    with _read_guard(store), _read_guard(state):
        return _copy_closed(store, state, target)


def _copy_closed(store, state, target):

    def snapshot():
        for suffix in ("-wal", "-journal", "-shm"):
            journal = Path(str(store) + suffix)
            if journal.exists() and journal.stat().st_size:
                raise ValueError("Quit Arc completely and retry the site import.")
        return [(s.st_ino, s.st_size, s.st_mtime_ns) for s in (store.stat(), state.stat())]

    before = snapshot()
    wrapped = json.loads(state.read_bytes()).get("os_crypt", {}).get("encrypted_key", "")
    compatible = (isinstance(wrapped, str) and len(wrapped) < 16384 and
                  base64.b64decode(wrapped, validate=True).startswith(b"DPAPI"))
    with closing(sqlite3.connect(store.as_uri()+"?mode=ro&immutable=1", uri=True)) as source:
        source.execute("PRAGMA trusted_schema=OFF")
        if set(source.execute("SELECT type,name FROM sqlite_master WHERE type!='index'")) != {
                ("table", "cookies"), ("table", "meta")}:
            raise ValueError("Unsupported Arc cookie store. Import without site data.")
        total = source.execute("SELECT count(*) FROM cookies").fetchone()[0]
        if not compatible or not total:
            return {"copied": 0, "skipped": total}
        now = time.time_ns() // 1000 + 11644473600000000
        keep = ("value='' AND typeof(encrypted_value)='blob' AND substr(encrypted_value,1,3)=x'763130' "
                "AND length(encrypted_value)>31 AND is_persistent=1 AND expires_utc>?")
        count = source.execute("SELECT count(*) FROM cookies WHERE " + keep, (now,)).fetchone()[0]
        if not count:
            return {"copied": 0, "skipped": total}
        with closing(sqlite3.connect(":memory:")) as filtered:
            source.backup(filtered)
            filtered.execute("PRAGMA trusted_schema=OFF")
            filtered.execute("PRAGMA secure_delete=ON")
            filtered.execute("DELETE FROM cookies WHERE NOT coalesce((" + keep + "),0)", (now,))
            filtered.commit()
            filtered.execute("VACUUM")
            if snapshot() != before or filtered.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Arc site data changed or failed verification. Quit Arc and retry.")
            network = target / "Default/Network"
            network.mkdir(parents=True)
            with closing(sqlite3.connect(network / "Cookies")) as out:
                filtered.backup(out)
    # Keep the existing Windows protection intact. Never unwrap or log the key.
    with (target / "Local State").open("x", encoding="utf-8") as out:
        json.dump({"os_crypt": {"encrypted_key": wrapped}}, out)
    return {"copied": count, "skipped": total-count}
