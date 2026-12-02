"""Install the DMG in a temporary Applications folder and exercise the shipped app."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from tools.package_macos_download import ROOT, command, identity, mounted_image


def check(image):
    with tempfile.TemporaryDirectory(prefix="browsr-dmg-") as temp:
        root = Path(temp)
        apps = root / "Applications"
        apps.mkdir()
        installed = apps / "Browsr.app"
        with mounted_image(image.resolve(), root / "mount") as app:
            expected = identity(app)
            command("ditto", app, installed)
        if identity(installed) != expected:
            raise ValueError("Installed app identity changed across the DMG copy")
        command("codesign", "--verify", "--deep", "--strict", installed)
        exe = installed / "Contents/MacOS/Browsr"
        page = root / "offline fixture.html"
        page.write_text("<title>Browsr DMG verification</title><body>native installed renderer</body>")
        output = subprocess.run([exe, "--headless", "--dump-dom", "--disable-background-networking",
                                 "--no-first-run", "--no-default-browser-check", "--use-mock-keychain",
                                 f"--user-data-dir={root / 'disposable'}", page.as_uri()],
                                capture_output=True, text=True, check=True, timeout=60)
        if "<body>native installed renderer</body>" not in output.stdout:
            raise AssertionError("Installed Browsr did not render its offline fixture")
        subprocess.run([sys.executable, ROOT / "tests/macos_workspace_smoke.py", installed, root],
                       cwd=ROOT, check=True, timeout=480)
        for script in ("arc_meadow_smoke.mjs", "arc_home_smoke.mjs"):
            subprocess.run(["node", str(ROOT / "tests" / script), str(exe), str(root)], check=True, timeout=300)
        print(f"PASS {expected[0]} {expected[1]}: mounted copy, signature, installed renderer and Meadow")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    check(parser.parse_args().image)
