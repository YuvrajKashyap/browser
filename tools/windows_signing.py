"""Prepare a private signed copy using Microsoft Artifact Signing."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from tools.install_windows import digest, full_path

BUILT = {"chrome.exe", "chrome.dll", "chrome_elf.dll", "chrome_proxy.exe",
         "chrome_pwa_launcher.exe", "chrome_wer.dll", "notification_helper.exe",
         "eventlog_provider.dll", "Uninstall Browsr.ps1"}


def validate_metadata(config):
    if not re.fullmatch(r"https://[a-z0-9-]+\.codesigning\.azure\.net/?", config.get("Endpoint", "")):
        raise ValueError("Expected a regional Microsoft Artifact Signing endpoint")
    for name in ("CodeSigningAccountName", "CertificateProfileName"):
        if not isinstance(config.get(name), str) or not config[name].strip():
            raise ValueError(f"Missing {name}")


def sign(path, tool, plugin, metadata):
    subprocess.run([tool, "sign", "/fd", "SHA256", "/tr", "http://timestamp.acs.microsoft.com",
                    "/td", "SHA256", "/dlib", plugin, "/dmdf", metadata, path], check=True)
    subprocess.run([tool, "verify", "/pa", "/all", "/tw", path], check=True)


def signed_runtime(source, dest, manifest, stamp):
    dest.mkdir()
    result = {}
    for name, record in manifest.items():
        rel = Path(name)
        if rel.anchor or rel.as_posix() != name or ".." in rel.parts or ":" in name:
            raise ValueError("Invalid runtime path")
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(full_path(source / rel), target)
        if digest(target) != record["sha256"] or target.stat().st_size != record["bytes"]:
            raise ValueError(f"Changed runtime file: {name}")
        result[name] = record
    for name in sorted(BUILT.intersection(result)):
        target = dest / name
        stamp(target)
        result[name] = {"bytes": target.stat().st_size, "sha256": digest(target)}
    return result


def package_signed(receipt, output, tool, plugin, metadata):
    from tools.install_windows import version_of
    from tools.package_windows_download import check_runtime_paths, package

    def stamp(path):
        sign(path, tool, plugin, metadata)

    validate_metadata(json.loads(metadata.read_bytes()))
    info = json.loads(receipt.read_bytes())
    exe = full_path(info["executable"])
    raw = (exe.parent / "browsr-runtime.json").read_bytes()
    if (hashlib.sha256(raw).hexdigest() != info["sha256"] or
            version_of(exe) != info["version"] or exe.name != "chrome.exe"):
        raise ValueError("Installation receipt mismatch")
    inventory = json.loads(raw)
    check_runtime_paths(inventory, info["version"])
    if not BUILT.issubset(inventory):
        raise ValueError("Missing signing inputs")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        root = Path(tmp)
        stage = root / "runtime"
        records = signed_runtime(exe.parent, stage, inventory, stamp)
        payload = json.dumps(records, sort_keys=True, indent=2).encode("utf-8")
        (stage / "browsr-runtime.json").write_bytes(payload)
        info.update(executable=str(stage / exe.name), sha256=hashlib.sha256(payload).hexdigest())
        staged = root / "receipt.json"
        staged.write_text(json.dumps(info), encoding="utf-8")
        return package(staged, output, sign_setup=stamp)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("receipt", "output", "signtool", "dlib", "metadata"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(package_signed(*(p.resolve() for p in vars(args).values())))
