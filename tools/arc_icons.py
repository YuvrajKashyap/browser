"""Read Arc's cached sidebar icons by item ID without contacting any sites."""
import base64
import hashlib
import struct


ICON_DIRECTORY = "SidebarItemsFaviconCache"
MAX_ICON_BYTES = 256 * 1024
MAX_CACHE_BYTES = 4 * 1024 * 1024


def cached_icons(identities, directory, byte_budget=MAX_CACHE_BYTES):
    remaining = byte_budget
    for identity in dict.fromkeys(identities):
        name = hashlib.md5(identity.encode(), usedforsecurity=False).hexdigest()
        try:
            with (directory / name).open("rb") as source:
                png = source.read(min(MAX_ICON_BYTES, remaining) + 1)
        except (FileNotFoundError, PermissionError, IsADirectoryError):
            continue
        if len(png) > min(MAX_ICON_BYTES, remaining) or len(png) < 33:
            continue
        if not png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
            continue
        width, height = struct.unpack_from(">II", png, 16)
        if not (1 <= width <= 512 and 1 <= height <= 512):
            continue
        yield identity, name, png, width, height
        remaining -= len(png)
        if not remaining:
            break


def add_sidebar_icons(tabs, directory):
    icons = {identity: {"png": base64.b64encode(png).decode("ascii"),
                        "width": width, "height": height}
             for identity, _, png, width, height in
             cached_icons((tab["source"] for tab in tabs), directory)}
    for tab in tabs:
        if tab["source"] in icons:
            tab["favicon"] = icons[tab["source"]]
