"""Prepare one Arc profile's Spaces and web tabs for a fresh Browsr workspace."""
import argparse
import json
import math
import os
import re
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
import uuid

from tools.arc_appearance import frame_color, frame_intensity, frame_opacity
from tools.arc_import import inspect_workspace
from tools.arc_icons import add_sidebar_icons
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
    icon_info = info.get("iconType")
    icon = ""
    if isinstance(icon_info, dict):
        icon = icon_info.get("emoji_v2") or icon_info.get("icon") or ""
        scalar = icon_info.get("emoji")
        if not icon and type(scalar) is int and 0 < scalar <= 0x10FFFF and not 0xD800 <= scalar <= 0xDFFF:
            icon = chr(scalar)
        if icon == "planet":
            icon = "🌍"
    return icon if isinstance(icon, str) else "", frame_color(info.get("windowTheme"))


def archive_transfer(records, spaces, profile):
    entries, status = [], {}
    one_profile = all(space["profile"] == profile for space in spaces.values())
    for record in records:
        identity = record["id"]
        origin = record.get("source")
        space = origin.get("space") if isinstance(origin, dict) else None
        if isinstance(space, dict):
            space = space.get("_0")
        space = space if isinstance(space, str) else None
        owner = spaces.get(space)
        if owner and owner["profile"] != profile:
            status[identity] = "other_profile"
            continue
        if not owner and not one_profile:
            status[identity] = "unassigned"
            continue
        item = record["item"]
        source_url = item.get("home")
        if source_url == "about:blank" or web_url(source_url):
            url = source_url
        elif isinstance(source_url, str) and re.fullmatch(
                r"arc://(history/|extensions/(?:\?id=[a-p]{32})?)", source_url):
            url = "chrome:" + source_url[len("arc:"):]
        else:
            status[identity] = "held"
            continue
        status[identity] = "archive"
        entries.append({"source": identity, "url": url, "space": space,
                        "title": item.get("title") or item.get("savedTitle") or url,
                        "archivedAt": record.get("archivedAt"), "reason": record.get("reason")})
        if source_url != url:
            entries[-1]["source_url"] = source_url
    return entries, status


def window_transfers(source_windows, spaces, tabs):
    """Preserve mapped window views and place otherwise unowned Today tabs once."""
    tokens = {space["source"]: space["id"] for space in spaces}
    by_id = {tab["source"]: tab for tab in tabs}
    windows, owners, first_in_space = [], {}, {}
    for window in source_windows:
        active = tokens.get(window["space"])
        if active is None:
            continue
        index = len(windows)
        first_in_space.setdefault(active, index)
        mapping = window.get("sidebarItemMap")
        pairs = mapping.get("keysToValues") if isinstance(mapping, dict) else None
        selected = None
        mapped_panes = {}
        if isinstance(pairs, list) and len(pairs) % 2 == 0:
            for pane, item in zip(pairs[::2], pairs[1::2]):
                tab = by_id.get(item) if isinstance(item, str) else None
                if not tab:
                    continue
                if isinstance(pane, str):
                    mapped_panes[pane] = item
                if tab["kind"] == "today":
                    owners.setdefault(item, set()).add(index)
                if pane == window.get("focusedPane") and (tab["kind"] == "favorite" or tab["space"] == active):
                    selected = item
        sidebar = {}
        width = window.get("sidebarWidth")
        if isinstance(width, (float, int)) and math.isfinite(width) and width > 0:
            sidebar["width"] = round(width)
        mode = window.get("sidebarMode")
        if mode in ("anchored", "unanchored"):
            sidebar["collapsed"] = mode == "unanchored"
        pane_ids = window.get("panes", [])
        visible_pair = []
        if isinstance(pane_ids, list) and len(pane_ids) == 2 and all(
                isinstance(p, str) and p in mapped_panes for p in pane_ids):
            visible_pair = [mapped_panes[p] for p in pane_ids]
        windows.append({"visible_pair": visible_pair, "source": window["id"], "active": active, "selected": selected,
                        "sidebar": sidebar, "today": []})
        metrics = window.get("metrics")
        if isinstance(metrics, dict):
            maximized = metrics.get("isMaximized")
            if type(maximized) is bool:
                windows[-1]["maximized"] = maximized
            size = metrics.get("lastLogicalSize")
            if isinstance(size, dict) and all(type(size.get(k)) in (int, float) and
                    100 <= size[k] <= 16384 for k in ("width", "height")):
                windows[-1]["size"] = {k: round(size[k]) for k in ("width", "height")}
    counts = {"inferred": 0, "shared_views": 0}
    if windows:
        for tab in tabs:
            if tab["kind"] != "today":
                continue
            indices = owners.get(tab["source"])
            if not indices:
                indices = [first_in_space.get(tab["space"], 0)]
                counts["inferred"] += 1
            elif len(indices) > 1:
                counts["shared_views"] += 1
            for index in indices:
                windows[index]["today"].append(tab["source"])
    return windows, counts


def split_transfers(nodes, sections, tabs):
    """Restore flat pairs only. Retain the source layout for every fallback."""
    live = {tab["source"] for tab in tabs}
    pairs, fallback = [], {}
    pending = [(section["root"], False) for section in reversed(sections)]
    while pending:
        identity, inside_split = pending.pop()
        node = nodes[identity]
        children = node["children"]
        split = node["kind"] == "split"
        pending.extend((child, inside_split or split) for child in reversed(children))
        if not split:
            continue
        if inside_split or len(children) != 2 or any(child not in live for child in children):
            fallback[identity] = "Nested or unsupported pane membership"
            continue
        data = node.get("layout")
        if not isinstance(data, dict):
            fallback[identity] = "Unrecognized split layout"
            continue
        order = data.get("paneIDs", children)
        if order != children and order != children[::-1]:
            fallback[identity] = "Pane order does not match the listed children"
            continue
        axis = next((data[key] for key in ("layoutOrientation", "orientation", "axis", "layout")
                     if key in data), "horizontal")
        if isinstance(axis, dict) and len(axis) == 1:
            axis = next(iter(axis))
        ratio = data.get("ratio", 0.5)
        factors = data.get("itemWidthFactors")
        if "itemWidthFactors" in data:
            if isinstance(factors, dict) and "keysToValues" in factors:
                factors = factors["keysToValues"]
            if isinstance(factors, list) and len(factors) == 4 and all(
                    isinstance(key, str) for key in factors[::2]):
                factors = dict(zip(factors[::2], factors[1::2]))
            if isinstance(factors, dict) and set(factors) == set(order):
                factors = [factors[key] for key in order]
            if not isinstance(factors, list) or len(factors) != 2 or not all(
                    type(n) in (int, float) and 0 < n <= 1e100 for n in factors):
                fallback[identity] = "Unrecognized pane width factors"
                continue
            ratio = factors[0] / sum(factors)
        if axis not in ("horizontal", "vertical", "sideBySide", "stacked") or (
                type(ratio) not in (int, float) or not 0 < ratio < 1):
            fallback[identity] = "Unrecognized split geometry"
            continue
        pairs.append({"source": identity, "members": list(order), "ratio": ratio,
                      "layout": "stacked" if axis in ("vertical", "stacked") else "sideBySide"})
    return pairs, fallback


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
    sections, nodes, omitted_edges, record_status = [], {}, [], {}
    other_profile_roots, unknown_section_roots = [], []
    # Some older pinned folders list only part of their contents. A stale
    # parent hint must never take precedence over another explicit placement.
    listed = {child for item in items.values() for child in item["children"]}
    listed.update(root["item"] for space in by_id.values() for root in space["roots"])
    listed.update(root["item"] for root in workspace["favorites"])
    unlisted_by_parent = {}
    for child, item in items.items():
        owner = item.get("parent")
        if isinstance(owner, str) and owner != child and child not in listed:
            unlisted_by_parent.setdefault(owner, []).append(child)

    def collect(root, kind, space):
        stack = [(root, None)]
        while stack:
            identity, parent = stack.pop()
            item = items.get(identity)
            if item is None or identity in nodes:
                reason = "missing source record" if item is None else "repeated source reference"
                if item is None:
                    held[identity] = reason
                omitted_edges.append({"parent": parent, "child": identity, "reason": reason,
                                      "section": kind, "space": space})
                continue
            if parent is None:
                sections.append({"root": root, "kind": kind, "space": None if kind == "favorite" else space})
            else:
                nodes[parent]["children"].append(identity)
            source_kind = item["kind"]
            node_kind = {"list": "folder", "splitView": "split"}.get(source_kind, source_kind)
            node = {"kind": node_kind, "title": item.get("title"), "children": []}
            if isinstance(item.get("isUnread"), bool):
                node["sourceUnread"] = item["isUnread"]
            if node_kind == "split":
                node["layout"] = item["data"][source_kind]
            nodes[identity] = node
            record_status[identity] = "hierarchy"
            if item["kind"] == "tab":
                home = item.get("home")
                if web_url(home):
                    record_status[identity] = "tab"
                    tabs.append({"source": identity, "space": space, "kind": kind,
                                 "url": home, "home": home if kind != "today" else "",
                                 "title": item.get("title") or item.get("savedTitle") or home})
                    audio = item["data"]["tab"].get("savedMuteStatus")
                    if audio in ("allowAudio", "mute"):
                        tabs[-1]["muted"] = audio == "mute"
                    last_active = item["data"]["tab"].get("timeLastActiveAt")
                    if ((type(last_active) is int and abs(last_active) <= 2**53)
                            or (isinstance(last_active, float) and math.isfinite(last_active))):
                        tabs[-1]["sourceLastActiveAt"] = last_active
                else:
                    record_status[identity] = "held"
                    held[identity] = "missing or unsupported web address"
            elif parent is not None and node_kind not in ("itemContainer", "folder", "split"):
                record_status[identity] = "held"
                held[identity] = "container preserved in source backup"
            children = item["children"]
            if kind == "pin" and (parent is None or node_kind == "folder"):
                inferred = unlisted_by_parent.get(identity)
                if inferred:
                    node["inferredChildren"] = inferred
                    children = [*children, *inferred]
            stack.extend((child, identity) for child in reversed(children))

    for entry in by_id.values():
        if entry["profile"] != profile:
            other_profile_roots.extend(root["item"] for root in entry["roots"])
            continue
        token = uuid.uuid5(uuid.NAMESPACE_URL, "browsr:arc:space:" + entry["id"]).hex.upper()
        icon, color = appearance(entry)
        spaces.append({"source": entry["id"], "id": token, "name": entry.get("title") or "",
                       "icon": icon, "color": color})
        info = entry.get("appearance")
        opacity = frame_opacity(info.get("windowTheme")) if isinstance(info, dict) else None
        if opacity is not None:
            spaces[-1]["theme_opacity"] = opacity
        intensity = frame_intensity(info.get("windowTheme")) if isinstance(info, dict) else None
        if intensity is not None:
            spaces[-1]["theme_intensity"] = intensity
    focus = next((w["space"] for w in workspace["windows"]
                  if any(s["source"] == w["space"] for s in spaces)), selected_space)
    active = next(s["id"] for s in spaces if s["source"] == focus)
    for root in workspace["favorites"]:
        if root["kind"] == profile:
            collect(root["item"], "favorite", active)
        else:
            other_profile_roots.append(root["item"])
    for space in spaces:
        for root in by_id[space["source"]]["roots"]:
            tag = root["kind"]
            if isinstance(tag, dict) and len(tag) == 1:
                tag = next(iter(tag))
            if tag not in ("pinned", "unpinned"):
                held[root["item"]] = "unrecognized Space section"
                unknown_section_roots.append(root["item"])
                continue
            collect(root["item"], "pin" if tag == "pinned" else "today", space["id"])
    # Classify skipped branches without leaking their titles or URLs into this
    # profile's sidebar. Traversal also handles references shared across roots.
    for roots, status in ((unknown_section_roots, "unknown_section"), (other_profile_roots, "other_profile")):
        pending = roots.copy()
        while pending:
            identity = pending.pop()
            if identity in record_status or identity not in items:
                continue
            record_status[identity] = status
            pending.extend(items[identity]["children"])
    for identity in items:
        record_status.setdefault(identity, "unassigned")
    split_pairs, split_fallbacks = split_transfers(nodes, sections, tabs)
    windows, allocation = window_transfers(workspace["windows"], spaces, tabs)
    sidebar = windows[0]["sidebar"] if windows else {}
    selected = windows[0]["selected"] if windows else None
    archive, archive_status = archive_transfer(workspace["archive"], by_id, profile)
    archive_held = [{
        "source": entry["id"],
        "title": entry["item"].get("title") or entry["item"].get("savedTitle"),
        "address": entry["item"].get("home"),
        "reason": "No supported archive destination",
    } for entry in workspace["archive"] if archive_status[entry["id"]] == "held"]
    return {"version": 1, "spaces": spaces, "active": active, "selected": selected, "tabs": tabs, "sidebar": sidebar,
            "split_pairs": split_pairs, "split_fallbacks": split_fallbacks,
            "windows": windows, "window_allocation": allocation,
            "hierarchy": {"sections": sections, "items": nodes, "omitted_edges": omitted_edges},
            "record_status": record_status,
            "archive": archive, "archive_status": archive_status, "archive_held": archive_held,
            "held": held, "archive_count_in_backup": len(workspace["archive"])}


def write_transfer(path, result):
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / "transfer"
        staged.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        os.link(staged, path)


def prepare_profile(source, destination, selected_space, icon_cache=None):
    def read(name):
        path = source / name
        return json.loads(path.read_bytes()) if path.exists() else None

    if destination.exists():
        raise FileExistsError(destination)
    workspace = inspect_workspace(read("StorableSidebar.json"), read("StorableArchiveItems.json"),
                                  read("StorableWindows.json"))
    result = build_transfer(workspace, selected_space)
    add_sidebar_icons(result["tabs"], icon_cache or source / "SidebarItemsFaviconCache")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        profile = Path(temp) / "profile"
        profile.mkdir()
        snapshot(source, profile / "Arc workspace.zip", icon_cache=icon_cache)
        write_transfer(profile / "Browsr import.json", result)
        # On Windows rename refuses a destination created concurrently.
        profile.rename(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("new_profile", type=Path)
    parser.add_argument("--space", help="Source Space ID identifying its profile")
    parser.add_argument("--icon-cache", type=Path, help="Arc sidebar favicon directory for an offline snapshot")
    args = parser.parse_args()
    data = prepare_profile(args.source, args.new_profile, args.space, args.icon_cache)
    print(json.dumps({key: len(data[key]) for key in ("spaces", "tabs", "held")}))
