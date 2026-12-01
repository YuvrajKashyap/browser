"""Verify repeat installation and tamper detection on a disposable local Windows release."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile

from tools.install_windows import digest, install
from tests.packaged_arc_importer_smoke import verify


@dataclass
class InstallArgs:
    build: Path
    destination: Path
    profile: Path
    shortcut: Path
    evidence: Path | None = None


def check(release, archive_spec, scratch):
    root = Path(scratch)
    build = root / "source" / "out" / "Browsr"
    infra = root / "source" / "infra" / "archive_config"
    infra.mkdir(parents=True)
    (infra / "win-archive-rel.json").write_bytes(archive_spec.read_bytes())
    # Link only the previously verified, immutable input binaries. All installer output is copied.
    for rel, facts in json.loads((release / "browsr-runtime.json").read_bytes()).items():
        if rel.startswith(("arc-importer/", "licenses/")) or rel.endswith(".cmd"):
            continue
        previous = release / rel
        assert previous.stat().st_size == facts["bytes"]
        target = build / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(previous, target)
    args = InstallArgs(build, root / "Application", root / "User Data", root / "QA.lnk")
    first = install(args)
    installed = Path(first["executable"]).parent
    verify(installed, root)
    second = install(args)
    assert first == second
    assert set(first["licenses"]) >= {"licenses/LICENSE", "licenses/third_party/ardia/NOTICE",
                                      "licenses/third_party/ardia/LICENSE.Apache-2.0"}
    print("PASS repeat install verified all", first["files"], "files under", installed.name, flush=True)
    archive = installed / "arc-importer" / "importer.zip"
    prior_link = digest(args.shortcut)
    archive.write_bytes(b"Tamper test on a disposable copy")
    try:
        install(args)
    except OSError as error:
        assert "Installed runtime file differs" in str(error), error
    else:
        raise AssertionError("Corrupted packaged importer was accepted.")
    assert digest(args.shortcut) == prior_link
    print("PASS modified importer rejected and shortcut preserved.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("archive_spec", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="Browsr installer QA ") as scratch:
        check(args.release, args.archive_spec, scratch)
