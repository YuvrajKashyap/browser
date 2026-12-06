"""Build and embed the portable Arc importer before signing a Browsr Mac app."""
import argparse
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


NAME = "Browsr Arc Importer"
BUNDLE = NAME + ".app"
IDENTIFIER = "io.github.yuvrajkashyap.Browsr.ArcImporter"
ROOT = Path(__file__).resolve().parents[1]


def identifier(app):
    with (app / "Contents" / "Info.plist").open("rb") as stream:
        return plistlib.load(stream)["CFBundleIdentifier"]


def set_bundle_icon(bundle, source_icon):
    source_icon = Path(source_icon)
    if not source_icon.is_file():
        raise FileNotFoundError(f"The Browsr app icon is missing: {source_icon}")
    contents = bundle / "Contents"
    resources = contents / "Resources"
    resources.mkdir(exist_ok=True)
    shutil.copyfile(source_icon, resources / "app.icns")
    info_path = contents / "Info.plist"
    with info_path.open("rb") as stream:
        info = plistlib.load(stream)
    info["CFBundleIconFile"] = "app.icns"
    with info_path.open("wb") as stream:
        plistlib.dump(info, stream, fmt=plistlib.FMT_XML, sort_keys=False)


def install(app, arch, identity=None):
    if sys.platform != "darwin" or sys.version_info < (3, 11):
        raise ValueError("Use Python 3.11 or newer for the target Mac architecture.")
    if arch == "x64":
        arch = "x86_64"
    if platform.machine() != arch:
        raise ValueError(f"Build the {arch} importer with a {arch} Python interpreter.")
    import tkinter
    from importlib.metadata import version
    if tkinter.TkVersion < 8.6 or version("pyinstaller").split(".")[0] != "6":
        raise ValueError("The importer build requires Tk 8.6+ and PyInstaller 6.x.")
    if identifier(app) != "io.github.yuvrajkashyap.Browsr":
        raise ValueError("Choose the Mac-overlay Browsr.app build before final signing.")
    browser = app / "Contents/MacOS/Browsr"
    app_icon = app / "Contents/Resources/app.icns"
    if not app_icon.is_file():
        raise FileNotFoundError("The Browsr app icon is missing from the application bundle.")
    subprocess.run(["lipo", str(browser), "-verify_arch", arch], check=True)
    helpers = app / "Contents/Helpers"
    helpers.mkdir(exist_ok=True)
    if helpers.is_symlink():
        raise ValueError("Unexpected external Helpers directory.")
    target = helpers / BUNDLE
    if os.path.lexists(target) and (target.is_symlink() or identifier(target) != IDENTIFIER):
        raise ValueError("The destination already belongs to a different helper.")
    with TemporaryDirectory(prefix="browsr-importer-build-") as workspace:
        work = Path(workspace)
        dist = work / "dist"
        args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
                "--name", NAME, "--osx-bundle-identifier", IDENTIFIER,
                "--target-architecture", arch, "--paths", str(ROOT),
                "--distpath", str(dist), "--specpath", str(work), "--workpath", str(work / "build")]
        args.append(str(ROOT / "tools/macos_arc_importer.py"))
        subprocess.run(args, cwd=work, check=True)
        built = dist / BUNDLE
        if identifier(built) != IDENTIFIER:
            raise ValueError("PyInstaller produced an unexpected helper bundle.")
        subprocess.run(["lipo", str(built / "Contents/MacOS" / NAME), "-verify_arch", arch], check=True)
        set_bundle_icon(built, app_icon)
        with TemporaryDirectory(dir=helpers) as staging:
            ready = Path(staging) / BUNDLE
            subprocess.run(["ditto", str(built), str(ready)], check=True)
            sign = ["codesign", "--force", "--deep", "--sign", identity or "-"]
            if identity:
                sign.extend(["--timestamp", "--options", "runtime"])
            else:
                sign.append("--timestamp=none")
            subprocess.run([*sign, str(ready)], check=True)
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(ready)], check=True)
            previous = Path(staging) / "previous"
            if target.exists():
                target.rename(previous)
            try:
                ready.rename(target)
            except BaseException:
                if previous.exists():
                    previous.rename(target)
                raise
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--arch", choices=("arm64", "x64", "x86_64"), default=platform.machine())
    parser.add_argument("--identity", help="Developer ID Application identity used for nested code")
    args = parser.parse_args()
    print(install(args.app.resolve(strict=True), args.arch, args.identity))
