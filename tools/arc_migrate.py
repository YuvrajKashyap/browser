"""Preview and stage a Windows Arc workspace for Browsr."""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile

from tools.arc_icons import add_sidebar_icons
from tools.arc_profiles import extension_inventory
from tools.arc_import import inspect_workspace
from tools.arc_snapshot import FILES, restore, snapshot
from tools.arc_transfer import build_transfer


SCOPE = ("Stages Spaces, Favorites, pins, Today tabs, folder and split groups, and supported archived links. "
         "The Library preserves folder and split order. Chromium bookmarks, history and download records "
         "are optional. Supported two-page splits reopen in native panes. More complex layouts retain their links. "
         "Passwords, sign-ins, extensions, downloaded files and autofill require separate handling.")


def default_arc_folder():
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    candidate = Path(local) / "Packages/TheBrowserCompany.Arc_ttt1ap7aakyb4/LocalCache/Local/Arc"
    return candidate if (candidate / FILES[0]).is_file() else None


def digest(path):
    with path.open("rb") as stream:
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
        return result.hexdigest()


@dataclass
class Preview:
    source: Path
    zip_path: Path
    checksum: str
    cards: list
    transfers: list
    missing: list
    profile_folders: list


def chromium_profile(source, profile):
    if not source.is_dir() or not isinstance(profile, dict):
        return None
    root = source / "User Data"
    if "default" in profile:
        name = "Default"
    else:
        custom = profile.get("custom")
        details = custom.get("_0") if isinstance(custom, dict) else None
        name = details.get("directoryBasename") if isinstance(details, dict) else None
    if (not isinstance(name, str) or not name or PureWindowsPath(name).name != name
            or name.strip(" .") != name or ":" in name or PureWindowsPath(name).is_reserved()):
        return None
    directory = root / name
    return directory if directory.is_dir() and directory.resolve() == directory else None


def preview(source, scratch):
    source = source.resolve(strict=True)
    frozen = scratch / "Arc workspace.zip"
    if source.is_dir():
        if not (source / FILES[0]).is_file():
            raise ValueError("Choose the Arc folder containing StorableSidebar.json.")
        manifest = snapshot(source, frozen)
        for name in FILES:
            path = source / name
            if (digest(path) if path.is_file() else None) != manifest["sha256"].get(name):
                raise ValueError("Arc changed its workspace during preview. Refresh the preview to try again.")
    else:
        shutil.copyfile(source, frozen)
    documents = scratch / "verified"
    manifest = restore(frozen, documents)

    def read(name):
        file = documents / name
        return json.loads(file.read_bytes()) if file.is_file() else None

    workspace = inspect_workspace(read(FILES[0]), read("StorableArchiveItems.json"), read("StorableWindows.json"))
    cards, transfers, profiles, folders = [], [], [], []
    for space in workspace["spaces"]:
        profile = space["profile"]
        if profile in profiles:
            continue
        profiles.append(profile)
        transfer = build_transfer(workspace, space["id"])
        if source.is_dir():
            add_sidebar_icons(transfer["tabs"], source / "SidebarItemsFaviconCache")
        counts = Counter(tab["kind"] for tab in transfer["tabs"])
        hierarchy = Counter(item["kind"] for item in transfer["hierarchy"]["items"].values())
        section_status = Counter(transfer["record_status"].values())
        archive_status = Counter(transfer["archive_status"].values())
        custom = profile.get("custom", {}) if isinstance(profile, dict) else {}
        details = custom.get("_0") if isinstance(custom, dict) else None
        label = details.get("directoryBasename") if isinstance(details, dict) else None
        if not isinstance(label, str) or not label:
            label = "Default" if isinstance(profile, dict) and "default" in profile else "Arc profile"
        cards.append({"number": len(cards) + 1, "profile": label,
                      "spaces": [s["name"] or "Untitled Space" for s in transfer["spaces"]],
                      "favorites": counts["favorite"], "pins": counts["pin"], "today": counts["today"],
                      "folders": hierarchy["folder"], "splits": hierarchy["split"], "archive": len(transfer["archive"]),
                      "held_sidebar": section_status["held"] + section_status["unknown_section"],
                      "unassigned_sidebar": section_status["unassigned"],
                      "held_archive": archive_status["held"] + archive_status["unassigned"],
                      "omitted_edges": len(transfer["hierarchy"]["omitted_edges"])})
        transfers.append(transfer)
        folders.append(chromium_profile(source, profile))
    if not cards:
        raise ValueError("The verified workspace contains no Spaces.")
    return Preview(source, frozen, digest(frozen), cards, transfers, manifest["missing"], folders)


def stage(frozen, destination, numbers, include_chromium=False):
    destination = destination.absolute()
    if os.path.lexists(destination):
        raise FileExistsError(f"Choose a new folder. {destination} already exists.")
    if destination.resolve().is_relative_to(frozen.source):
        raise ValueError("Choose a destination outside the original Arc workspace.")
    if not numbers or len(set(numbers)) != len(numbers) or any(n < 1 or n > len(frozen.cards) for n in numbers):
        raise ValueError("Choose at least one valid profile from the preview.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "profiles"
        staged.mkdir()
        backup = staged / "Arc workspace.zip"
        shutil.copyfile(frozen.zip_path, backup)
        if digest(backup) != frozen.checksum:
            raise ValueError("The backup differs from the verified preview.")
        selected = sorted(numbers)
        summaries = []
        for number in selected:
            path = staged / f"Profile {number}"
            path.mkdir()
            transfer = frozen.transfers[number - 1]
            output = path / "Browsr import.json"
            payload = json.dumps(transfer, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if len(payload) > 32 * 1024 * 1024:
                raise ValueError(f"Profile {number} exceeds the native import size limit.")
            output.write_bytes(payload)
            if json.loads(output.read_bytes()) != transfer:
                raise ValueError("The staged profile did not match its preview.")
            summary = dict(frozen.cards[number - 1])
            if include_chromium:
                from tools.arc_history_transfer import stage_chromium_files
                original = frozen.profile_folders[number - 1]
                if not original or not original.is_dir() or original.resolve() != original:
                    raise ValueError(f"Profile {number} has no verified Chromium profile directory. "
                                     "Use the original Arc folder or stage the workspace only.")
                summary["chromium"] = stage_chromium_files(original, path)
                summary["extensions_on_disk"] = extension_inventory(original)
            (path / "Workspace inventory.txt").write_text(workspace_inventory(transfer, summary), encoding="utf-8")
            summaries.append(summary)
        report = {"profiles": summaries, "backup_sha256": frozen.checksum, "missing_source_documents": frozen.missing}
        (staged / "Import summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
        staged.rename(destination)
    return [destination / f"Profile {number}" for number in selected]


def workspace_inventory(transfer, summary):
    def line(text):
        return " ".join(str(text or "").split())

    tabs = transfer["tabs"]
    rows = [f"Arc workspace · {line(summary['profile'])}", "",
            f"Shared Favorites ({summary['favorites']})"]
    rows.extend(f"  {line(t['title'])}" for t in tabs if t["kind"] == "favorite")
    for space in transfer["spaces"]:
        rows.extend(["", f"{line(space['icon'])} {line(space['name']) or 'Untitled Space'}"])
        for kind, label in (("pin", "Pinned"), ("today", "Today")):
            members = [t for t in tabs if t["kind"] == kind and t["space"] == space["id"]]
            rows.append(f"  {label} ({len(members)})")
            rows.extend(f"    {line(t['title'])}" for t in members)
    rows.extend(["", f"Archive links staged for the Library: {len(transfer['archive'])}"])
    for item in transfer["archive_held"]:
        rows.append(f"  Held in the source backup · {line(item['title'])} · {line(item['address'])}")
    if transfer["held"]:
        rows.extend(["", "Sidebar records retained in the source backup"])
        rows.extend(f"  {line(key)} · {line(reason)}" for key, reason in transfer["held"].items())
    if "extensions_on_disk" in summary:
        rows.extend(["", "Extension inventory for manual reinstallation"])
        rows.extend(f"  {line(e.get('name'))} · {line(e.get('version'))} · {e['id']}"
                    for e in summary["extensions_on_disk"])
    return "\n".join(rows) + "\n"


def describe(card):
    return (f"{card['number']}. {card['profile']} — {', '.join(card['spaces'])}\n"
            f"   {card['favorites']} Favorites, {card['pins']} pins, {card['today']} Today, "
            f"{card['folders']} folders, {card['splits']} split groups, {card['archive']} archived links\n"
            f"   {card['held_sidebar']} held sidebar records, {card['unassigned_sidebar']} unassigned sidebar records, "
            f"{card['held_archive']} held or unassigned archive records, {card['omitted_edges']} omitted references")


def open_staged(browser, profile):
    profile = profile.resolve(strict=True)
    browser = browser.resolve(strict=True)
    if not browser.is_file() or not (profile / "Browsr import.json").is_file():
        raise ValueError("Choose a Browsr executable and a staged profile awaiting its first launch.")
    subprocess.Popen([str(browser), "--user-data-dir=" + str(profile), "--no-first-run", "--browsr-import-workspace",
                      "--browsr-import-launcher", "about:blank"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    for action in ("preview", "stage"):
        sub = actions.add_parser(action)
        sub.add_argument("--source", type=Path, help="Arc folder or verified workspace ZIP")
        if action == "stage":
            sub.add_argument("--destination", type=Path, required=True, help="A new private local folder")
            sub.add_argument("--include-chromium", action="store_true", help="Also stage matching bookmarks, history and download records")
            selection = sub.add_mutually_exclusive_group(required=True)
            selection.add_argument("--profiles", type=int, nargs="+", metavar="NUMBER")
            selection.add_argument("--all", action="store_true")
    gui = actions.add_parser("gui", help="Open the Arc profile picker")
    gui.add_argument("--source", type=Path, help="Preselect an Arc folder or workspace ZIP")
    gui.add_argument("--browser", type=Path, help="Use this built or installed Browsr executable")
    launch = actions.add_parser("open", help="Explicitly open the live pages from one staged profile")
    launch.add_argument("--browser", required=True, type=Path)
    launch.add_argument("--profile", required=True, type=Path)
    args = parser.parse_args()
    if args.action in (None, "gui"):
        from tools.arc_migrate_window import run
        return run(getattr(args, "browser", None), getattr(args, "source", None))
    if args.action == "open":
        return open_staged(args.browser, args.profile)
    if args.source is None:
        args.source = default_arc_folder()
    if args.source is None:
        parser.error("Select the Arc folder or workspace ZIP with --source.")
    with tempfile.TemporaryDirectory() as temp:
        frozen = preview(args.source, Path(temp))
        print(SCOPE)
        for card in frozen.cards:
            print(describe(card))
        if frozen.missing:
            print("Absent source documents:", ", ".join(frozen.missing))
        if args.action == "stage":
            numbers = range(1, len(frozen.cards) + 1) if args.all else args.profiles
            for path in stage(frozen, args.destination, numbers, args.include_chromium):
                print("Ready for explicit first launch:", path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, BadZipFile) as error:
        sys.exit(str(error))
