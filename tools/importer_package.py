"""Collect an isolated Windows CPython/Tk runtime for Browsr's Arc importer."""
import os
from pathlib import Path
import sys
import zipfile


MODULES = ("arc_appearance", "arc_easels", "arc_history_transfer", "arc_icons", "arc_import", "arc_markdown", "arc_migrate",
           "arc_migrate_window", "arc_profiles", "arc_sites", "arc_snapshot", "arc_transfer")


def write_zip(path, entries):
    # Fixed member metadata makes repeat installations of identical sources share an identity.
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, contents in sorted(entries):
            member = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            member.compress_type = zipfile.ZIP_DEFLATED
            member.external_attr = 0o644 << 16
            bundle.writestr(member, contents)


def importer_files(scratch):
    import tkinter

    if os.name != "nt" or sys.implementation.name != "cpython" or sys.maxsize <= 2**32:
        raise ValueError("Packaging requires a 64-bit Windows CPython installation with Tcl/Tk.")
    root = Path(sys.base_prefix)
    repo = Path(__file__).resolve().parent.parent
    bundle = Path("arc-importer")
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    files = {}
    for name in ("pythonw.exe", "python3.dll", version + ".dll", "vcruntime140.dll",
                 "LICENSE.txt"):
        files[bundle / name] = root / name
    if (root / "vcruntime140_1.dll").exists():
        files[bundle / "vcruntime140_1.dll"] = root / "vcruntime140_1.dll"

    # Resolve native dependencies from this interpreter. No user's installed Python packages
    # or application startup customizations belong in the browser distribution.
    for source in sorted((root / "DLLs").iterdir()):
        if source.suffix.lower() in (".dll", ".pyd") and not source.name.startswith(("_test", "_ctypes_test")):
            files[bundle / "DLLs" / source.name] = source
    for component, release in (("tcl", tkinter.TclVersion), ("tk", tkinter.TkVersion)):
        directory = root / "tcl" / f"{component}{release}"
        # Official Windows Tcl/Tk 9 embeds its scripts in signed DLLs via zipfs.
        if release == 9.0 and all((root / "DLLs" / n).is_file()
                                  for n in ("tcl90.dll", "tcl9tk90.dll")):
            continue
        if not directory.is_dir():
            raise FileNotFoundError(f"Missing Tcl/Tk installation: {directory}")
        for source in directory.rglob("*"):
            if source.is_file() and "demos" not in source.relative_to(directory).parts:
                files[bundle / source.relative_to(root)] = source

    lib = root / "Lib"
    skip = {"site-packages", "test", "tests", "idlelib", "ensurepip", "turtledemo",
            "venv", "lib2to3", "distutils", "pydoc_data", "__pycache__"}
    def standard_library():
        for name in sorted(sys.stdlib_module_names - skip):
            module = lib / (name + ".py")
            if module.is_file():
                yield module.name, module.read_bytes()
            package = lib / name
            if package.is_dir():
                for source in package.rglob("*.py"):
                    rel = source.relative_to(lib)
                    if not skip.intersection(rel.parts):
                        yield rel.as_posix(), source.read_bytes()
    stdlib = scratch / "stdlib.zip"
    write_zip(stdlib, standard_library())
    files[bundle / stdlib.name] = stdlib
    entry = f'''import os
from pathlib import Path
import sys
root = Path(sys.executable).resolve().parent
for key in ("TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH"):
    os.environ.pop(key, None)
if (root / "tcl").is_dir():
    os.environ["TCL_LIBRARY"] = str(root / "tcl" / "tcl{tkinter.TclVersion}")
    os.environ["TK_LIBRARY"] = str(root / "tcl" / "tk{tkinter.TkVersion}")
from tools.arc_migrate import main
main()
'''
    app = scratch / "importer.zip"
    write_zip(app, [("browsr_arc_importer.py", entry.encode()), ("tools/__init__.py", b""),
                    *((f"tools/{name}.py", (repo / "tools" / (name + ".py")).read_bytes()) for name in MODULES)])
    files[bundle / app.name] = app
    config = scratch / (version + "._pth")
    config.write_bytes(b"stdlib.zip\nDLLs\nimporter.zip\n")
    files[bundle / config.name] = config
    launcher = scratch / "Import Arc Workspace.cmd"
    launcher.write_bytes(b'@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
                         b'start "" "%~dp0arc-importer\\pythonw.exe" -I -B -m browsr_arc_importer gui --browser "%~dp0chrome.exe"\r\n')
    files[Path(launcher.name)] = launcher
    files[Path("Uninstall Browsr.ps1")] = repo / "tools/distribution/uninstall_windows.ps1"

    for rel in ("LICENSE", "LICENSE.chromium", "third_party/ardia/LICENSE.Apache-2.0",
                "third_party/ardia/NOTICE", "third_party/stedding/LICENSE"):
        files[Path("licenses") / rel] = repo / rel
    for target, source in files.items():
        if not source.is_file():
            raise FileNotFoundError(f"Missing importer package component for {target}: {source}")
    return files
