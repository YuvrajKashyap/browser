"""Read Arc's cached sidebar icons by item ID without contacting any sites."""
import base64
import hashlib
import struct


def add_sidebar_icons(tabs, directory):
    remaining = 4 * 1024 * 1024
    for tab in tabs:
        # Arc names each file with the MD5 of the case-sensitive item identity.
        name = hashlib.md5(tab["source"].encode(), usedforsecurity=False).hexdigest()
        try:
            with (directory / name).open("rb") as source:
                png = source.read(min(256 * 1024, remaining) + 1)
        except (FileNotFoundError, PermissionError, IsADirectoryError):
            continue
        if len(png) > min(256 * 1024, remaining) or len(png) < 33:
            continue
        if not png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
            continue
        width, height = struct.unpack_from(">II", png, 16)
        if not (1 <= width <= 512 and 1 <= height <= 512):
            continue
        tab["favicon"] = {"png": base64.b64encode(png).decode("ascii"), "width": width, "height": height}
        remaining -= len(png)
        if not remaining:
            break
