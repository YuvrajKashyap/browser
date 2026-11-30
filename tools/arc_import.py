"""Read Arc workspace relationships without launching pages or modifying a profile."""
import argparse
import json
from pathlib import Path

from tools.arc_snapshot import pairs


def roots(entries):
    if not isinstance(entries, list) or len(entries) % 2:
        raise ValueError("Incomplete root mapping")
    result = []
    for kind, item in zip(entries[::2], entries[1::2]):
        if not isinstance(item, str):
            raise ValueError("Invalid root identity")
        result.append({"kind": kind, "item": item})
    return result


def read_item(record):
    data = record.get("data", {})
    kind = next(iter(data)) if len(data) == 1 else "unknown"
    result = {"kind": kind, "children": record.get("childrenIds", []),
              "parent": record.get("parentID"), "title": record.get("title")}
    if kind == "tab":
        tab = data["tab"]
        result.update(home=tab.get("savedURL"), savedTitle=tab.get("savedTitle"))
    return result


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


def inspect_workspace(sidebar, archive):
    spaces, items, favorites, issues = [], {}, [], []
    space_ids = set()
    for section in sidebar["sidebar"]["containers"]:
        if "spaces" not in section and "items" not in section:
            continue
        for identity, value in pairs(section["spaces"]).items():
            if identity in space_ids:
                raise ValueError("Space identity collision")
            space_ids.add(identity)
            spaces.append({"id": identity, "title": value.get("title"),
                           "profile": value.get("profile"), "appearance": value.get("customInfo"),
                           "roots": roots(value.get("newContainerIDs") or value.get("containerIDs", []))})
        for identity, value in pairs(section["items"]).items():
            if identity in items:
                raise ValueError("Item identity collision")
            items[identity] = read_item(value)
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
            archived.append({"id": identity, "source": record.get("source"),
                             "archivedAt": record.get("archivedAt"), "reason": record.get("reason"),
                             "item": read_item(record["sidebarItem"])})
    return {"spaces": spaces, "items": items, "favorites": favorites, "archive": archived,
            "issues": issues}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    path = args.folder / "StorableArchiveItems.json"
    workspace = inspect_workspace(json.loads((args.folder / "StorableSidebar.json").read_bytes()),
                                  json.loads(path.read_bytes()) if path.exists() else None)
    print(json.dumps({name: len(records) for name, records in workspace.items()}, indent=2))
