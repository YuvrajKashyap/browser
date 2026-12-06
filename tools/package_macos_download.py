"""Package a native Browsr.app, preserving its signed framework and helper bundles."""
import argparse
from tools.distribution_source import archive_source
from contextlib import contextmanager
import hashlib
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ID = "io.github.yuvrajkashyap.Browsr"
MACH_HEADERS = {bytes.fromhex(value) for value in (
    "FEEDFACE", "CEFAEDFE", "FEEDFACF", "CFFAEDFE", "CAFEBABE", "BEBAFECA", "CAFEBABF", "BFBAFECA")}


def command(*args):
    return subprocess.check_output([str(arg) for arg in args], text=True).strip()


def identity(app):
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundlePackageType") != "APPL" or info.get("CFBundleIdentifier") != BUNDLE_ID:
        raise ValueError("Expected the Browsr macOS application identity")
    if info.get("CFBundleDisplayName", info.get("CFBundleName")) != "Browsr":
        raise ValueError("The application must display the Browsr product name")
    icon_file = info.get("CFBundleIconFile")
    resources = app / "Contents/Resources"
    if (icon_file != "app.icns" or info.get("CFBundleIconName") != "AppIcon" or
            not (resources / icon_file).is_file()):
        raise ValueError("The Browsr application icon is missing or misconfigured")
    if not (resources / "Assets.car").is_file():
        raise ValueError("The Browsr asset catalog is missing")
    exe = info["CFBundleExecutable"]
    if exe != "Browsr":
        raise ValueError("Invalid CFBundleExecutable")
    version = info["CFBundleShortVersionString"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("Unrecognized browser version")
    archs = set(command("lipo", "-archs", app / "Contents/MacOS" / exe).split())
    platforms = {frozenset(["arm64"]): "arm64", frozenset(["x86_64"]): "x64",
                 frozenset(["arm64", "x86_64"]): "universal"}
    if frozenset(archs) not in platforms:
        raise ValueError(f"Unsupported Mach-O architectures: {archs}")
    helper = app / "Contents/Helpers/Browsr Arc Importer.app/Contents"
    helper_name = "Browsr Arc Importer"
    if not (helper / "Info.plist").is_file():
        raise ValueError("The macOS Arc importer is missing")
    nested_info = plistlib.loads((helper / "Info.plist").read_bytes())
    if (nested_info.get("CFBundleIdentifier") != BUNDLE_ID + ".ArcImporter" or
            nested_info.get("CFBundleExecutable") != helper_name or not (helper / "MacOS" / helper_name).is_file()):
        raise ValueError("The macOS Arc importer identity is incomplete")
    helper_icon = helper / "Resources/app.icns"
    if (nested_info.get("CFBundleIconFile") != "app.icns" or
            not helper_icon.is_file()):
        raise ValueError("The Arc importer application icon is missing")
    if helper_icon.read_bytes() != (resources / icon_file).read_bytes():
        raise ValueError("The Arc importer application icon does not match Browsr")
    for path in (app / "Contents").rglob("*"):
        if path.is_symlink() or not path.is_file() or path == app / "Contents/MacOS" / exe:
            continue
        with path.open("rb") as stream:
            magic = stream.read(4)
        if magic in MACH_HEADERS and not archs.issubset(command("lipo", "-archs", path).split()):
            raise ValueError(f"Native component has incompatible CPU slices: {path.relative_to(app)}")
    return version, platforms[frozenset(archs)]


@contextmanager
def mounted_image(image, mount):
    command("hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mount, image)
    try:
        yield mount / "Browsr.app"
    finally:
        command("hdiutil", "detach", mount)


def verify_image(image, expected, mount, public):
    command("hdiutil", "verify", image)
    with mounted_image(image, mount) as app:
        if identity(app) != expected or (mount / "Applications").readlink() != Path("/Applications"):
            raise ValueError("Mounted disk image differs from staged application")
        command("codesign", "--verify", "--deep", "--strict", app)
        if public:
            command("spctl", "--assess", "--type", "execute", "--verbose=2", app)
            command("xcrun", "stapler", "validate", app)


def package(app, output, signing_identity=None, notary_profile=None):
    if sys.platform != "darwin":
        raise RuntimeError("Creating and verifying a macOS disk image requires macOS")
    if bool(signing_identity) != bool(notary_profile):
        raise ValueError("Public packaging needs both a signing identity and a notary profile")
    app = app.resolve(strict=True)
    version, cpu = identity(app)
    command("codesign", "--verify", "--deep", "--strict", app)
    public = bool(signing_identity)
    if public:
        command("spctl", "--assess", "--type", "execute", "--verbose=2", app)
        command("xcrun", "stapler", "validate", app)
    output.mkdir(parents=True, exist_ok=True)
    suffix = "" if public else "-development"
    target = output / f"Browsr-{version}-macos-{cpu}{suffix}.dmg"
    checksum = target.with_suffix(".dmg.sha256")
    if target.exists() or checksum.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        base = Path(tmp)
        stage = base / "stage"
        stage.mkdir()
        command("ditto", app, stage / "Browsr.app")
        (stage / "Applications").symlink_to("/Applications")
        rev = command("git", "-C", ROOT, "rev-parse", "HEAD")
        archive_source(ROOT, stage / "Browsr-source.zip")
        (stage / "Read me.txt").write_text(f"Drag Browsr to Applications and open it.\n\n"
            f"Browsr base revision: https://github.com/YuvrajKashyap/browser/tree/{rev}\n"
            f"Chromium source: https://chromium.googlesource.com/chromium/src/+/"
            f"{(ROOT/'CHROMIUM_REVISION').read_text().strip()}\n"
            "Chromium notices are available at chrome://credits.\n", encoding="utf-8")
        image = base / target.name
        command("hdiutil", "create", "-fs", "HFS+", "-volname", "Browsr", "-format", "UDZO",
                "-srcfolder", stage, image)
        if public:
            command("codesign", "--timestamp", "--sign", signing_identity, image)
            command("xcrun", "notarytool", "submit", image, "--keychain-profile", notary_profile, "--wait")
            command("xcrun", "stapler", "staple", image)
            command("xcrun", "stapler", "validate", image)
            command("spctl", "--assess", "--type", "open", "--context", "context:primary-signature", image)
        verify_image(image, (version, cpu), base / "mount", public)
        with image.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        sumfile = base / checksum.name
        sumfile.write_text(f"{digest}  {target.name}\n", encoding="ascii")
        image.rename(target)
        sumfile.rename(checksum)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--signing-identity", help="Developer ID Application identity for the disk image")
    parser.add_argument("--notary-profile", help="Explicitly submit this image to Apple's notary service")
    args = parser.parse_args()
    print(package(args.app, args.output.resolve(), args.signing_identity, args.notary_profile))
