"""Prepare one Arc profile's Spaces and web tabs for a fresh Browsr workspace."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
import uuid

from tools.arc_import import inspect_workspace
from tools.arc_snapshot import snapshot


def web_url(value):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in ("http", "https") and bool(url.hostname)
    except ValueError:
        return False


def appearance(entry):
    info = entry.get("appearance") or {}
    if not isinstance(info, dict):
        return "", -12688804
    icon = info.get("iconType")
    icon = icon.get("icon") if isinstance(icon, dict) else ""
    color = info
    for key in ("windowTheme", "primaryColorPalette", "midTone"):
        color = color.get(key, {}) if isinstance(color, dict) else {}
    channels = [color.get(k) if isinstance(color, dict) else None for k in ("red", "green", "blue")]
    rgb = -12688804
    if all(isinstance(c, (int, float)) and math.isfinite(c) and 0 <= c <= 1 for c in channels):
        red, green, blue = (round(255 * c) for c in channels)
        rgb = ((red << 16) | (green << 8) | blue) - (1 << 24)
    return icon if isinstance(icon, str) else "", rgb


def build_transfer(workspace, selected_space=None):
    by_id = {space["id"]: space for space in workspace["spaces"]}
    if selected_space is None:
        if not by_id:
            raise ValueError("No source Spaces found")
        selected_space = next(iter(by_id))
        if any(s["profile"] != by_id[selected_space]["profile"] for s in by_id.values()):
            choices = ", ".join(f"{s['title'] or 'Unnamed Space'} ({s['id']})"
                                for s in by_id.values())
            raise ValueError("Choose a source profile with --space. Available Spaces: " + choices)
    if selected_space not in by_id:
        raise ValueError("Unknown source Space ID")
    profile = by_id[selected_space]["profile"]
    spaces, tabs, held = [], [], {}
    items = workspace["items"]
    seen = set()

    def collect(root, kind, space):
        stack = [root]
        while stack:
            identity = stack.pop()
            if identity in seen:
                continue
            seen.add(identity)
            item = items.get(identity)
            if item is None:
                held[identity] = "missing source record"
                continue
            if item["kind"] == "tab":
                home = item.get("home")
                if web_url(home):
                    tabs.append({"source": identity, "space": space, "kind": kind,
                                 "url": home, "home": home if kind != "today" else "",
                                 "title": item.get("title") or item.get("savedTitle") or home})
                else:
                    held[identity] = "missing or unsupported web address"
            elif identity != root and item["kind"] != "itemContainer":
                held[identity] = "container preserved in source backup"
            stack.extend(reversed(item["children"]))

    for entry in by_id.values():
        if entry["profile"] != profile:
            continue
        token = uuid.uuid5(uuid.NAMESPACE_URL, "browsr:arc:space:" + entry["id"]).hex.upper()
        icon, color = appearance(entry)
        spaces.append({"source": entry["id"], "id": token, "name": entry.get("title") or "",
                       "icon": icon, "color": color})
    focus = next((w["space"] for w in workspace["windows"]
                  if any(s["source"] == w["space"] for s in spaces)), selected_space)
    active = next(s["id"] for s in spaces if s["source"] == focus)
    for root in workspace["favorites"]:
        if root["kind"] == profile:
            collect(root["item"], "favorite", active)
    for space in spaces:
        for root in by_id[space["source"]]["roots"]:
            tag = root["kind"]
            if isinstance(tag, dict) and len(tag) == 1:
                tag = next(iter(tag))
            if tag not in ("pinned", "unpinned"):
                held[root["item"]] = "unrecognized Space section"
                continue
            collect(root["item"], "pin" if tag == "pinned" else "today", space["id"])
    sidebar = {}
    window = next((w for w in workspace["windows"] if w["space"] == focus), {})
    width = window.get("sidebarWidth")
    if isinstance(width, (float, int)) and math.isfinite(width) and width > 0:
        sidebar["width"] = round(width)
    mode = window.get("sidebarMode")
    if mode in ("anchored", "unanchored"):
        sidebar["collapsed"] = mode == "unanchored"
    return {"version": 1, "spaces": spaces, "active": active, "tabs": tabs, "sidebar": sidebar,
            "held": held, "archive_count_in_backup": len(workspace["archive"])}


def write_transfer(path, result):
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / "transfer"
        staged.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        os.link(staged, path)


def prepare_profile(source, destination, selected_space):
    def read(name):
        path = source / name
        return json.loads(path.read_bytes()) if path.exists() else None

    if destination.exists():
        raise FileExistsError(destination)
    workspace = inspect_workspace(read("StorableSidebar.json"), read("StorableArchiveItems.json"),
                                  read("StorableWindows.json"))
    result = build_transfer(workspace, selected_space)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        profile = Path(temp) / "profile"
        profile.mkdir()
        snapshot(source, profile / "Arc workspace.zip")
        write_transfer(profile / "Browsr import.json", result)
        # On Windows rename refuses a destination created concurrently.
        profile.rename(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("new_profile", type=Path)
    parser.add_argument("--space", help="Source Space ID identifying its profile")
    args = parser.parse_args()
    data = prepare_profile(args.source, args.new_profile, args.space)
    print(json.dumps({key: len(data[key]) for key in ("spaces", "tabs", "held")}))
