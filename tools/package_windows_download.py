"""Build a standalone Windows x64 ZIP from a Browsr installation receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from tools.distribution_source import archive_source
from tools.install_windows import digest, full_path, version_of


ROOT = Path(__file__).resolve().parents[1]
INSTALLER_ICON = ROOT / "src/branding/browsr.ico"
BOOTSTRAP = ("install_windows.py", "windows_browser_registration.py", "windows_shortcut_identity.py",
             "windows_uninstall_registration.py")


def check_runtime_paths(inventory, version):
    # Compare names separately from the receipt, which comes from the build machine.
    baseline = ROOT / "tools/distribution/windows-runtime-paths.txt"
    expected = set(baseline.read_text(encoding="utf-8").splitlines())
    actual = set(inventory)
    if actual != expected or f"{version}.manifest" not in actual:
        raise ValueError(f"Unreviewed runtime inventory ({len(actual - expected)} extra, "
                         f"{len(expected - actual)} missing). Review paths before packaging.")


def append_runtime(bundle, installed, manifest):
    for name, record in sorted(manifest.items()):
        rel = Path(name)
        if rel.is_absolute() or rel.drive or rel.as_posix() != name or ".." in rel.parts or ":" in name:
            raise ValueError("Invalid installed runtime path")
        source = full_path(installed / rel)
        checksum = hashlib.sha256()
        with source.open("rb") as incoming, bundle.open("Browsr/runtime/" + name, "w") as out:
            for block in iter(lambda: incoming.read(1024 * 1024), b""):
                checksum.update(block)
                out.write(block)
        if checksum.hexdigest() != record["sha256"] or source.stat().st_size != record["bytes"]:
            raise ValueError(f"Installed file differs from receipt: {name}")


def installer_icon_argument():
    if not INSTALLER_ICON.is_file():
        raise FileNotFoundError(f"Missing Browsr Windows installer icon: {INSTALLER_ICON}")
    return f"/win32icon:{INSTALLER_ICON}"


def check_credits(installed):
    page = installed / "licenses/chromium-credits.html"
    if not page.is_file():
        raise ValueError("Missing Chromium credits. Rebuild with generate_about_credits = true")
    text = page.read_bytes()
    if b'class="product"' not in text or b'class="license"' not in text:
        raise ValueError("Chromium credits are incomplete. Rebuild with generate_about_credits = true")


def package(receipt_file, output, *, sign_setup=None):
    receipt = json.loads(receipt_file.read_bytes())
    executable = full_path(receipt["executable"])
    installed = executable.parent
    version = version_of(executable)
    raw_inventory = (installed / "browsr-runtime.json").read_bytes()
    identity = hashlib.sha256(raw_inventory).hexdigest()
    if version != receipt["version"] or identity != receipt["sha256"]:
        raise ValueError("Installed version or manifest does not match the receipt")
    inventory = json.loads(raw_inventory)
    check_runtime_paths(inventory, version)
    required = {"chrome.exe", "chrome.dll", "notification_helper.exe", "arc-importer/pythonw.exe",
                "arc-importer/LICENSE.txt", "licenses/LICENSE", "licenses/LICENSE.chromium",
                "Uninstall Browsr.ps1", "licenses/chromium-credits.html"}
    if not required.issubset(inventory):
        raise ValueError("Installed runtime is missing required browser, installer or license files")
    check_credits(installed)
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"Browsr-{version}-{identity[:12]}-windows-x64.zip"
    setup = target.with_suffix(".exe")
    checksum_file = target.with_suffix(".sha256")
    if any(path.exists() for path in (target, setup, checksum_file)):
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        corresponding = staging / "Browsr-source.zip"
        rev = archive_source(ROOT, corresponding)
        archive = staging / target.name
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as bundle:
            append_runtime(bundle, installed, inventory)
            bundle.writestr("Browsr/runtime/browsr-runtime.json", raw_inventory)
            bundle.writestr("Browsr/setup/tools/__init__.py", "")
            for name in BOOTSTRAP:
                bundle.write(ROOT / "tools" / name, "Browsr/setup/tools/" + name)
            bundle.write(ROOT / "tools/distribution/install_download.py", "Browsr/setup/install_download.py")
            bundle.writestr("Browsr/Install Browsr.cmd", b'@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
                            b'"%~dp0runtime\\arc-importer\\pythonw.exe" -I -B "%~dp0setup\\install_download.py"\r\n')
            bundle.write(corresponding, "Browsr/source/Browsr-source.zip")
            bundle.writestr("Browsr/Read me.txt", f"Extract the entire ZIP, then open Install Browsr.cmd.\r\n"
                            f"Open Browsr from Start after installation.\r\n\r\n"
                            f"Browser {version}\r\nRuntime {identity}\r\n"
                            f"Browsr base revision: https://github.com/YuvrajKashyap/browser/tree/{rev}\r\n"
                            f"Chromium source: https://chromium.googlesource.com/chromium/src/+/"
                            f"{(ROOT/'CHROMIUM_REVISION').read_text().strip()}\r\n"
                            "Build scripts, patches and notices are in source/Browsr-source.zip.\r\n"
                            "Additional notices: runtime/licenses, runtime/arc-importer/LICENSE.txt, chrome://credits.\r\n")
        with zipfile.ZipFile(archive) as bundle:
            bad = bundle.testzip()
            if bad:
                raise ValueError(f"ZIP verification failed for {bad}")
        compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        metadata = staging / "version.cs"
        metadata.write_text(f'[assembly: System.Reflection.AssemblyFileVersion("{version}")]\n',
                            encoding="utf-8")
        # Compile from a path with no commas in the resource argument (csc interprets
        # commas here as resource-name separators). No extra installer runtime is needed.
        subprocess.run([compiler, "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
                        "/reference:System.Windows.Forms.dll", "/reference:System.IO.Compression.dll",
                        installer_icon_argument(),
                        f"/resource:{archive.name},Browsr.zip", f"/out:{setup.name}", metadata.name,
                        ROOT / "tools/distribution/windows_setup.cs"], cwd=staging, check=True)
        executable_installer = staging / setup.name
        if sign_setup:
            sign_setup(executable_installer)
        checksum_temp = staging / checksum_file.name
        checksum_temp.write_text("".join(f"{digest(item)}  {item.name}\n" for item in
                                         (executable_installer, archive)), encoding="ascii")
        archive.rename(target)
        executable_installer.rename(setup)
        checksum_temp.rename(checksum_file)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(package(args.receipt, args.output.resolve()))
