"""Entry point inside Browsr Arc Importer.app."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools.arc_easels import preview_easels, save_easels
from tools.arc_migrate import open_staged, preview, stage


def preview_portable(source, scratch):
    native_sidebar = source / "StorableSidebar.json"
    native = source.is_dir() and native_sidebar.is_file() and not native_sidebar.is_symlink()
    if not native and not (source.is_file() and source.suffix.lower() in {".md", ".zip"}):
        raise ValueError("Choose an Arc folder containing StorableSidebar.json, a Markdown export or a verified workspace ZIP.")
    result = preview(source, scratch)
    if not native and source.suffix.lower() == ".md":
        result.notes = [
            "The Markdown headings supply the tab roles. Favorites grouped by Space are preserved "
            "as pins in that Space. An export cannot establish global Favorite ownership, original "
            "profiles, live addresses, themes or signed-in sessions. The original file is retained."
        ]
    return result


def publish_new(source, destination):
    # POSIX rename can replace an existing empty directory. Darwin's exclusive
    # variant preserves both destinations when two imports finish together.
    if sys.platform == "darwin":
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        if rename(os.fsencode(source), os.fsencode(destination), 4):  # RENAME_EXCL
            number = ctypes.get_errno()
            raise OSError(number, os.strerror(number), str(destination))
    elif os.name == "nt":
        source.rename(destination)
    else:
        raise RuntimeError("This importer is for macOS.")


def stage_portable(frozen, destination, numbers, include_chromium=False):
    if destination.resolve().is_relative_to(frozen.source):
        raise ValueError("Choose a destination outside the Arc source.")
    with TemporaryDirectory(dir=destination.parent) as scratch:
        pending = Path(scratch) / "workspace"
        paths = stage(frozen, pending, numbers, include_chromium=include_chromium)
        publish_new(pending, destination)
    return [destination / p.name for p in paths]


def save_collection(collection, destination):
    with TemporaryDirectory(dir=destination.parent) as scratch:
        pending = Path(scratch) / "collection"
        archive = save_easels(collection, pending)
        publish_new(pending, destination)
    return destination / archive.name


def enclosing_browser():
    contents = Path(sys.executable).resolve().parents[4]
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != "io.github.yuvrajkashyap.Browsr" or info.get("CFBundleExecutable") != "Browsr":
        raise ValueError("Open the importer from your installed Browsr app.")
    browser = contents / "MacOS" / "Browsr"
    if not browser.is_file():
        raise FileNotFoundError(browser)
    return browser


def reopen(browser, profile):
    profile = profile.resolve(strict=True)
    summary = json.loads((profile.parent / "Import summary.json").read_bytes())
    if not any(profile.name == f"Profile {card['number']}" for card in summary["profiles"]):
        raise ValueError("Choose a Profile folder created by Browsr’s Arc importer.")
    if (profile / "Browsr import.json").is_file():
        open_staged(browser, profile)
    elif (profile / "Default" / "Preferences").is_file() and (profile / "Browsr import result.txt").is_file():
        subprocess.Popen([str(browser), "--user-data-dir=" + str(profile), "--no-first-run"])
    else:
        raise ValueError("This workspace has no pending or previously opened import.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    for name in ("stage", "easels"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--source", required=True, type=Path)
        cmd.add_argument("--destination", required=True, type=Path)
        if name == "stage":
            cmd.add_argument("--include-chromium", action="store_true",
                             help="Also transfer bookmarks, history and download records from each selected profile")
    args = parser.parse_args()
    if not args.action:
        from tools.arc_migrate_window import run
        run(enclosing_browser(), macos=True)
        return
    with TemporaryDirectory() as directory:
        scratch = Path(directory)
        if args.action == "easels":
            save_collection(preview_easels(args.source, scratch), args.destination)
        else:
            frozen = preview_portable(args.source, scratch)
            stage_portable(frozen, args.destination, [c["number"] for c in frozen.cards], args.include_chromium)


if __name__ == "__main__":
    main()
