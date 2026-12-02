"""Read the link outline exported by Arc for Windows without opening any links."""
import re
import string

from tools.arc_import import inspect_workspace
from tools.arc_transfer import web_url


_ESCAPE = re.compile(r"\\([" + re.escape(string.punctuation) + r"])")


def unescape(value):
    return _ESCAPE.sub(r"\1", value)


def read_export(path):
    spaces, items, held = [], {}, {}
    sections = {"Favorites": "pinned", "Pinned Tabs": "pinned", "Today Tabs": "unpinned"}
    space = None
    root = None
    folders = []
    recognized = False
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not raw.strip():
            continue
        identity = f"markdown-line-{number}"
        if raw.startswith("# ") and raw[2:].strip():
            space = {"title": unescape(raw[2:].strip()), "profile": {"default": {}}, "containerIDs": []}
            spaces.extend([identity, space])
            root = None
            folders.clear()
            continue
        if raw.startswith("#"):
            heading = raw[3:].strip() if raw.startswith("## ") else None
            root = None
            folders.clear()
            if space is not None and heading in sections:
                recognized = True
                root = {"data": {"itemContainer": {}}, "childrenIds": []}
                items[identity] = root
                space["containerIDs"].extend([sections[heading], identity])
            else:
                held[identity] = "unrecognized Markdown section, retained in the source export"
            continue
        row = re.fullmatch(r"([ \t]*)- (.+)", raw)
        if root is None or row is None:
            held[identity] = "unrecognized Markdown line, retained in the source export"
            continue
        indent, body = len(row[1].expandtabs(4)), row[2].strip()
        while folders and folders[-1][0] >= indent:
            folders.pop()
        parent = folders[-1][1] if folders else root
        # The Windows exporter writes bare URLs. Also accept explicitly named links.
        named = re.fullmatch(r"\[(.*)\]\((.+)\)", body)
        title, url = (unescape(named[1]), unescape(named[2])) if named else (None, body)
        if web_url(url) and not any(c.isspace() for c in url):
            item = {"title": title, "data": {"tab": {"savedURL": url}}}
        elif re.fullmatch(r"\*\*.+\*\*", body) and named is None:
            item = {"title": unescape(body[2:-2]), "data": {"list": {}}, "childrenIds": []}
            folders.append((indent, item))
        else:
            held[identity] = "unsupported address or outline entry, retained in the source export"
            continue
        items[identity] = item
        parent["childrenIds"].append(identity)
    if not recognized:
        raise ValueError("Unrecognized Arc Markdown export. Choose the original Arc Data Export.md file.")
    block = {"spaces": spaces, "items": [value for pair in items.items() for value in pair]}
    return inspect_workspace({"sidebar": {"containers": [block]}}, None), held
