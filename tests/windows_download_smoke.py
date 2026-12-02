"""Install a produced Windows ZIP into two disposable paths and run its sandbox."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile
from tests.installed_browser_smoke import verify


def check(archive, scratch):
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="download-") as work:
        root = Path(work)
        with zipfile.ZipFile(archive) as zipped:
            for name in zipped.namelist():
                rel = Path(name)
                if not name.startswith("Browsr/") or rel.as_posix() != name or ".." in rel.parts or ":" in name:
                    raise ValueError("Invalid download member")
            zipped.extractall(root)
        package = root / "Browsr"
        profile = root / "Example Profile"
        args = [package / "runtime/arc-importer/pythonw.exe", "-I", "-B", package / "setup/install_download.py",
                "--quiet", "--destination", root / "Application", "--shortcut", root / "Browsr.lnk", "--profile", profile]
        receipts = [root / "first.json", root / "second.json"]
        # Verify the EXE installation before any ZIP route can affect its result.
        subprocess.run([archive.with_suffix(".exe"), *args[4:], "--evidence", receipts[0]],
                       check=True, timeout=300)
        results = {"setup": verify(receipts[0], scratch)}
        zip_args = [*args[:4], "--quiet", "--destination", root / "ZIP Application",
                    "--shortcut", root / "ZIP Browsr.lnk", "--profile", root / "ZIP Profile"]
        subprocess.run([*zip_args, "--evidence", receipts[1]], check=True, timeout=240)
        results["zip"] = verify(receipts[1], scratch)
        update = root / "update.json"
        subprocess.run([*args, "--evidence", update], check=True, timeout=240)
        if json.loads(receipts[0].read_bytes()) != json.loads(update.read_bytes()):
            raise ValueError("The ZIP update changed the verified EXE destination")
        # Reject a changed payload before repointing the already installed shortcut.
        modified = package / "runtime/arc-importer/importer.zip"
        with modified.open("ab") as stream:
            stream.write(b"changed fixture")
        if subprocess.run(args, timeout=240).returncode == 0:
            raise ValueError("A modified download installed successfully")
        return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.archive, args.scratch), indent=2))
