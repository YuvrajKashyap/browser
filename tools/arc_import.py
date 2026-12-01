"""Read Arc workspace relationships without launching pages or modifying a profile."""
import argparse
import json
from pathlib import Path

from tools.arc_snapshot import pairs
from tools.arc_profiles import inspect_profiles


def roots(entries):
    if not isinstance(entries, list) or len(entries) % 2:
        raise ValueError("Incomplete root mapping")
    result = []
    for kind, item in zip(entries[::2], entries[1::2]):
        if not isinstance(item, str):
            raise ValueError("Invalid root identity")
        result.append({"kind": kind, "item": item})
    return result


def read_item(record, identity, issues):
    data = record.get("data", {})
    kind = next(iter(data)) if isinstance(data, dict) and len(data) == 1 else "unknown"
    children = record.get("childrenIds", [])
    if not isinstance(children, list):
        issues.append({"reason": "invalid child list", "owner": identity})
        children = []
    elif any(not isinstance(child, str) for child in children):
        issues.append({"reason": "invalid child identity", "owner": identity})
        children = [child for child in children if isinstance(child, str)]
    result = {**record, "kind": kind, "children": children,
              "parent": record.get("parentID"), "title": record.get("title")}
    if kind == "tab" and isinstance(data["tab"], dict):
        tab = data["tab"]
        result.update(home=tab.get("savedURL"), savedTitle=tab.get("savedTitle"))
    elif kind == "tab":
        issues.append({"reason": "invalid tab payload", "owner": identity})
    return result


def space_roots(record):
    combined = []
    seen = set()
    for field in ("newContainerIDs", "containerIDs"):
        for root in roots(record.get(field) or []):
            kind = root["kind"]
            if isinstance(kind, dict) and len(kind) == 1:
                kind = next(iter(kind))
            key = (json.dumps(kind, sort_keys=True), root["item"])
            if key not in seen:
                combined.append(root)
                seen.add(key)
    return combined


def inspect_children(items):
    """Check every edge, including disconnected trees, without recursive calls."""
    finished, active, issues = set(), set(), []
    for root in items:
        if root in finished:
            continue
        active.add(root)
        stack = [(root, iter(items[root]["children"]))]
        while stack:
            owner, children = stack[-1]
            try:
                child = next(children)
            except StopIteration:
                active.remove(owner)
                finished.add(owner)
                stack.pop()
                continue
            if child not in items:
                issues.append({"reason": "missing item", "owner": owner, "target": child})
            elif child in active:
                issues.append({"reason": "cycle", "owner": owner, "target": child})
            elif child not in finished:
                active.add(child)
                stack.append((child, iter(items[child]["children"])))
    return issues


def inspect_windows(document, space_ids, issues):
    if document is None:
        return []
    windows = []
    seen = set()
    for record in document["windows"]:
        identity = record["id"]
        if not isinstance(identity, str) or identity in seen:
            raise ValueError("Invalid or repeated window identity")
        seen.add(identity)
        space = record.get("focusedSpaceID")
        if space is not None and space not in space_ids:
            issues.append({"reason": "missing Space", "owner": identity, "target": space})
        contents = record.get("contents", {})
        panes = contents.get("splitViewState", {})
        order = panes.get("windowContentIDs", [])
        focused = panes.get("focusedContentID")
        if focused is not None and focused not in order:
            issues.append({"reason": "focus outside pane order", "owner": identity, "target": focused})
        windows.append({**record, "id": identity, "space": space, "panes": order, "focusedPane": focused,
                        "contents": pairs(contents.get("windowContents", [])),
                        "sidebarItemMap": contents.get("windowContentSidebarItemMap"),
                        "expandedItems": record.get("expandedItems", []),
                        "sidebarMode": record.get("sidebarMode"), "sidebarWidth": record.get("sidebarWidth"),
                        "metrics": record.get("platformData", {}).get("windowMetrics")})
    return windows


def inspect_workspace(sidebar, archive, window_document=None):
    spaces, items, favorites, issues = [], {}, [], []
    space_ids = set()
    for section in sidebar["sidebar"]["containers"]:
        for identity, value in pairs(section.get("spaces", [])).items():
            if identity in space_ids:
                raise ValueError("Space identity collision")
            space_ids.add(identity)
            spaces.append({**value, "id": identity, "title": value.get("title"),
                           "profile": value.get("profile"), "appearance": value.get("customInfo"),
                           "roots": space_roots(value)})
        for identity, value in pairs(section.get("items", [])).items():
            if identity in items:
                raise ValueError("Item identity collision")
            items[identity] = read_item(value, identity, issues)
        favorites.extend(roots(section.get("topAppsContainerIDs", [])))

    def validate_reference(owner, target):
        if target not in items:
            issues.append({"reason": "missing item", "owner": owner, "target": target})

    issues.extend(inspect_children(items))
    for space in spaces:
        for root in space["roots"]:
            validate_reference(space["id"], root["item"])
    for root in favorites:
        validate_reference("favorites", root["item"])
    archived = []
    if archive is not None:
        for identity, record in pairs(archive["items"]).items():
            archived.append({**record, "id": identity, "source": record.get("source"),
                             "archivedAt": record.get("archivedAt"), "reason": record.get("reason"),
                             "item": read_item(record["sidebarItem"], identity, issues)})
    windows = inspect_windows(window_document, space_ids, issues)
    return {"spaces": spaces, "items": items, "favorites": favorites, "archive": archived, "windows": windows,
            "issues": issues}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--user-data", type=Path, help="Offline Chromium profile root to inventory")
    args = parser.parse_args()
    def optional_document(name):
        path = args.folder / name
        return json.loads(path.read_bytes()) if path.exists() else None

    workspace = inspect_workspace(json.loads((args.folder / "StorableSidebar.json").read_bytes()),
                                  optional_document("StorableArchiveItems.json"),
                                  optional_document("StorableWindows.json"))
    report = {name: len(records) for name, records in workspace.items()}
    if args.user_data:
        report["profiles"] = inspect_profiles(args.user_data)
    print(json.dumps(report, indent=2))
