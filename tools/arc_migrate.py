"""Preview and stage a Windows Arc workspace for Browsr."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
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
from tools.arc_easels import preview_easels, save_easels
from tools.arc_profiles import extension_inventory
from tools.arc_import import inspect_workspace
from tools.arc_snapshot import FILES, restore, snapshot
from tools.arc_transfer import build_transfer


SCOPE = ("Stages Spaces, Favorites, pins, Today tabs, folder and split groups, and supported archived links. "
         "The Library preserves folder and split order. Chromium bookmarks, history and download records "
         "are optional. Supported two-page splits reopen in native panes. More complex layouts retain their links. "
         "Compatible site cookies are optional on this PC. Some sites require sign-in again. "
         "Passwords, extensions, downloaded files and autofill require separate handling.")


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
    notes: list = field(default_factory=list)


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
    markdown = source.is_file() and source.suffix.casefold() == ".md"
    frozen = scratch / ("Arc Data Export.md" if markdown else "Arc workspace.zip")
    notes = []
    if markdown:
        from tools.arc_markdown import read_export
        shutil.copyfile(source, frozen)
        if digest(source) != digest(frozen):
            raise ValueError("The Markdown file changed while it was being copied. Refresh the preview.")
        workspace, held_lines = read_export(frozen)
        notes = ["Arc for Windows groups links under Favorites in each Space. Those links are staged as "
                 "per-Space pins, in source order, including duplicates. The export does not distinguish "
                 "shared Favorites from ordinary pins or Today links in that list.",
                 "The original Arc folder can restore more. Markdown omits original IDs, profile assignments, "
                 "Space themes, window state, history, archive, and separate current addresses. "
                 "Bare links have no saved title. Unrecognized lines are retained in the source backup."]
        missing = []
    elif source.is_dir():
        if not (source / FILES[0]).is_file():
            raise ValueError("Choose the Arc folder containing StorableSidebar.json.")
        manifest = snapshot(source, frozen)
        for name in FILES:
            path = source / name
            if (digest(path) if path.is_file() else None) != manifest["sha256"].get(name):
                raise ValueError("Arc changed its workspace during preview. Refresh the preview to try again.")
    else:
        shutil.copyfile(source, frozen)
    if not markdown:
        documents = scratch / "verified"
        manifest = restore(frozen, documents)
        missing = manifest["missing"]
        def read(name):
            file = documents / name
            return json.loads(file.read_bytes()) if file.is_file() else None
        workspace = inspect_workspace(read(FILES[0]), read("StorableArchiveItems.json"), read("StorableWindows.json"))
        notes.append("Tabs open at the addresses saved in Arc’s sidebar. This importer cannot verify "
                     "a later address reached through navigation or a redirect. It does not infer one "
                     "from browsing history or recently closed tabs.")
    cards, transfers, profiles, folders = [], [], [], []
    for space in workspace["spaces"]:
        profile = space["profile"]
        if profile in profiles:
            continue
        profiles.append(profile)
        transfer = build_transfer(workspace, space["id"])
        if markdown:
            transfer["held"].update(held_lines)
            transfer["record_status"].update(dict.fromkeys(held_lines, "held"))
        if not markdown:
            add_sidebar_icons(transfer["tabs"], documents / "SidebarItemsFaviconCache")
        counts = Counter(tab["kind"] for tab in transfer["tabs"])
        hierarchy = Counter(item["kind"] for item in transfer["hierarchy"]["items"].values())
        section_status = Counter(transfer["record_status"].values())
        archive_status = Counter(transfer["archive_status"].values())
        custom = profile.get("custom", {}) if isinstance(profile, dict) else {}
        details = custom.get("_0") if isinstance(custom, dict) else None
        label = details.get("directoryBasename") if isinstance(details, dict) else None
        if not isinstance(label, str) or not label:
            label = "Default" if isinstance(profile, dict) and "default" in profile else "Arc profile"
        if markdown:
            label = "Markdown export"
        cards.append({"number": len(cards) + 1, "profile": label,
                      "spaces": [s["name"] or "Untitled Space" for s in transfer["spaces"]],
                      "favorites": counts["favorite"], "pins": counts["pin"], "today": counts["today"],
                      "folders": hierarchy["folder"], "splits": hierarchy["split"], "archive": len(transfer["archive"]),
                      "native_splits": len(transfer["split_pairs"]), "retained_splits": len(transfer["split_fallbacks"]),
                      "held_sidebar": section_status["held"] + section_status["unknown_section"],
                      "unassigned_sidebar": section_status["unassigned"],
                      "held_archive": archive_status["held"] + archive_status["unassigned"],
                      "omitted_edges": len(transfer["hierarchy"]["omitted_edges"])})
        transfers.append(transfer)
        folders.append(chromium_profile(source, profile))
    if not cards:
        raise ValueError("The verified workspace contains no Spaces.")
    return Preview(source, frozen, digest(frozen), cards, transfers, missing, folders, notes)


def stage(frozen, destination, numbers, include_chromium=False, easels=None, *, sites=False):
    destination = destination.absolute()
    if sites:
        from tools.arc_sites import eligible, stage_sites
        if (not eligible(frozen.source) or destination.resolve() != destination or
                destination.parent != Path(os.environ["LOCALAPPDATA"]) / "Browsr/Workspaces"):
            raise ValueError("Use the local Arc installation and a new private Browsr workspace.")
    if os.path.lexists(destination):
        raise FileExistsError(f"Choose a new folder. {destination} already exists.")
    if destination.resolve().is_relative_to(frozen.source):
        raise ValueError("Choose a destination outside the original Arc workspace.")
    if not numbers or len(set(numbers)) != len(numbers) or any(n < 1 or n > len(frozen.cards) for n in numbers):
        raise ValueError("Choose at least one valid profile from the preview.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "profiles"
        staged.mkdir()
        backup = staged / frozen.zip_path.name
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
            if sites:
                original = frozen.profile_folders[number - 1]
                if not original or original.parent != frozen.source / "User Data":
                    raise ValueError("No matching local Arc profile. Import without site data.")
                summary["site_cookies"] = stage_sites(original, path)
            inventory = workspace_inventory(transfer, summary)
            if frozen.notes:
                inventory += "\n" + "\n".join(frozen.notes) + "\n"
            (path / "Workspace inventory.txt").write_text(inventory, encoding="utf-8")
            summaries.append(summary)
        report = {"profiles": summaries, "backup_sha256": frozen.checksum, "missing_source_documents": frozen.missing}
        if easels is not None:
            save_easels(easels, staged / "Easels")
            report["easels"] = {"archive": "Easels/Arc Easels.zip", "pages": len(easels.pages),
                                "files": len(easels.entries), "sha256": easels.checksum}
        if frozen.notes:
            report["notes"] = frozen.notes
            report["source_backup"] = backup.name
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
    if transfer["split_fallbacks"]:
        rows.extend(["", "Split layouts retained as separate tabs"])
        rows.extend(f"  {line(key)} · {line(reason)}" for key, reason in transfer["split_fallbacks"].items())
    if "extensions_on_disk" in summary:
        rows.extend(["", "Extension inventory for manual reinstallation"])
        rows.extend(f"  {line(e.get('name'))} · {line(e.get('version'))} · {e['id']}"
                    for e in summary["extensions_on_disk"])
    return "\n".join(rows) + "\n"


def describe(card):
    return (f"{card['number']}. {card['profile']} — {', '.join(card['spaces'])}\n"
            f"   {card['favorites']} Favorites, {card['pins']} pins, {card['today']} Today, "
            f"{card['folders']} folders, {card['splits']} split groups, {card['archive']} archived links\n"
            f"   {card['native_splits']} native split pairs, {card['retained_splits']} layouts retained separately\n"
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
        sub.add_argument("--source", type=Path, help="Arc folder, verified workspace ZIP or Arc Markdown export")
        if action == "stage":
            sub.add_argument("--destination", type=Path, required=True, help="A new private local folder")
            sub.add_argument("--easels", type=Path, help="Also preserve a separately exported Arc Easels ZIP")
            sub.add_argument("--include-chromium", action="store_true", help="Also stage matching bookmarks, history and download records")
            selection = sub.add_mutually_exclusive_group(required=True)
            selection.add_argument("--profiles", type=int, nargs="+", metavar="NUMBER")
            selection.add_argument("--all", action="store_true")
    gui = actions.add_parser("gui", help="Open the Arc profile picker")
    gui.add_argument("--source", type=Path, help="Preselect an Arc folder, workspace ZIP or Markdown export")
    gui.add_argument("--browser", type=Path, help="Use this built or installed Browsr executable")
    launch = actions.add_parser("open", help="Explicitly open the live pages from one staged profile")
    launch.add_argument("--browser", required=True, type=Path)
    launch.add_argument("--profile", required=True, type=Path)
    easel_action = actions.add_parser("easels", help="Save an offline Easel collection without an Arc profile")
    easel_action.add_argument("--source", type=Path, required=True, help="The exported Easels ZIP")
    easel_action.add_argument("--destination", type=Path, required=True, help="A new local collection folder")
    args = parser.parse_args()
    if args.action in (None, "gui"):
        from tools.arc_migrate_window import run
        return run(getattr(args, "browser", None), getattr(args, "source", None))
    if args.action == "open":
        return open_staged(args.browser, args.profile)
    if args.action == "easels":
        with tempfile.TemporaryDirectory() as temp:
            collection = preview_easels(args.source, Path(temp))
            saved = save_easels(collection, args.destination)
            print(f"Preserved {len(collection.pages)} HTML pages in {saved}.")
        return
    if args.source is None:
        args.source = default_arc_folder()
    if args.source is None:
        parser.error("Select an Arc folder, workspace ZIP or Markdown export with --source.")
    with tempfile.TemporaryDirectory() as temp:
        frozen = preview(args.source, Path(temp))
        print(SCOPE)
        for note in frozen.notes:
            print(note)
        for card in frozen.cards:
            print(describe(card))
        if frozen.missing:
            print("Absent source documents:", ", ".join(frozen.missing))
        if args.action == "stage":
            numbers = range(1, len(frozen.cards) + 1) if args.all else args.profiles
            collection = preview_easels(args.easels, Path(temp)) if args.easels else None
            for path in stage(frozen, args.destination, numbers, args.include_chromium, collection):
                print("Ready for explicit first launch:", path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, BadZipFile) as error:
        sys.exit(str(error))
