"""Install the built x64 Browsr runtime and a current-user Windows shortcut.

Usage: python -m tools.install_windows --build E:\\chromium\\src\\out\\Browsr
"""
import argparse
import base64
import csv
import contextlib
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import uuid


def arguments():
    local = Path(os.environ["LOCALAPPDATA"]) / "Browsr"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=local / "Application")
    parser.add_argument("--profile", type=Path, help="Existing shortcut workspace, or Browsr/User Data on first install")
    parser.add_argument("--shortcut", type=Path, help="Default: current user's Start menu/Browsr.lnk")
    parser.add_argument("--evidence", type=Path, help="Write a new JSON installation receipt here")
    return parser.parse_args()


def full_path(path):
    path = Path(os.path.abspath(path))
    for item in (*reversed(path.parents), path):
        if item.exists() and os.lstat(item).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Expected a direct local path: {item}")
    return path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def runtime_files(build):
    # This is Chromium's flat, runnable x64 Windows snapshot, as opposed to the
    # versioned tree consumed by the separate system installer.
    config = build.parent.parent / "infra/archive_config/win-archive-rel.json"
    archives = json.loads(config.read_bytes())["archive_datas"]
    archive, = (a for a in archives if a["gcs_path"].endswith("/chrome-win.zip"))
    ignored = {"setup.exe", "interactive_ui_tests.exe", "elevation_service.exe",
               "elevated_tracing_service.exe", "First Run"}
    names = set(archive["files"]) - ignored
    credits = build / "gen/components/resources/about_credits.html"
    for pattern in archive["file_globs"]:
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise ValueError("Invalid archive pattern")
        names.update(str(f.relative_to(build)) for f in build.glob(pattern) if f.is_file())
    if not any(Path(n).parent.name.lower() == "locales" for n in names):
        raise ValueError("The build is missing its Chromium locale resources")
    # Local developer builds can also use these app-local DLLs, copied by
    # Chromium's build/vs_toolchain.py. Official snapshots use the system CRT.
    for name in ("msvcp140.dll", "msvcp140_atomic_wait.dll", "vccorlib140.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll"):
        if (build / name).is_file():
            names.add(name)
    files = {}
    if credits.is_file():
        files[Path("licenses/chromium-credits.html")] = credits
    for name in sorted(names, key=str.casefold):
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("Archive entry outside build")
        source = full_path(build / rel)
        if not source.is_file():
            raise FileNotFoundError(f"Missing Chromium runtime file: {source}")
        files[rel] = source
    return files


def shell(script, **env):
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                             "$ErrorActionPreference='Stop'; " + script],
                            env={**os.environ, **{k: str(v) for k, v in env.items()}},
                            check=False, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise OSError(result.stderr.strip() or "Windows shell operation failed")
    return result.stdout.strip()


def version_of(executable):
    with executable.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Expected a Windows executable")
        stream.seek(0x3c)
        offset = int.from_bytes(stream.read(4), "little")
        stream.seek(offset)
        if stream.read(6) != b"PE\x00\x00\x64\x86":
            raise ValueError("The Windows archive manifest targets x64 executables")
    result = shell(
        "$v=(Get-Item -LiteralPath $env:BROWSR_BIN).VersionInfo; "
        "if($v.ProductName -ne 'Browsr'){throw 'Expected a Browsr executable'}; "
        "$v.FileVersion", BROWSR_BIN=executable)
    if len(result.split(".")) != 4 or not all(s.isascii() and s.isdigit() for s in result.split(".")):
        raise ValueError("Unrecognized Browsr file version")
    return result


def shortcut_path():
    # SHGetFolderPathW(CSIDL_PROGRAMS) honors folder redirection and Unicode.
    result = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 2, None, 0, result) != 0:
        raise OSError("Could not locate the current user's Start menu")
    return Path(result.value) / "Browsr.lnk"


def profile_from_shortcut_arguments(arguments):
    # Old ordinary shortcuts omitted --no-first-run. Pending imports have always
    # included it and both import switches.
    match = re.fullmatch(
        r'--user-data-dir="([^"]+)" --no-default-browser-check'
        r'(?: --no-first-run(?: --browsr-import-workspace --browsr-import-launcher)?)?',
        arguments)
    if not match:
        raise ValueError("The existing Browsr shortcut has an unknown workspace argument")
    return Path(match[1])


def make_shortcut(link, exe, profile, destination, import_pending):
    from tools.windows_browser_registration import workspace_launch_arguments
    temp_link = link.with_name(".browsr-" + uuid.uuid4().hex + ".lnk")
    try:
        shell("""
        $shell = New-Object -ComObject WScript.Shell
        if (Test-Path -LiteralPath $env:BROWSR_EXISTING) {
            $prior = $shell.CreateShortcut($env:BROWSR_EXISTING)
            $priorRoot = [IO.Path]::GetDirectoryName([IO.Path]::GetDirectoryName($prior.TargetPath))
            if ($priorRoot -ne $env:BROWSR_DEST -or $prior.Description -ne 'Browsr web browser') {
                throw 'The existing shortcut belongs to another installation'
            }
        }
        $link = $shell.CreateShortcut($env:BROWSR_LNK)
        $link.TargetPath = $env:BROWSR_BIN
        $link.Arguments = $env:BROWSR_LAUNCH_ARGS
        $link.WorkingDirectory = [IO.Path]::GetDirectoryName($env:BROWSR_BIN)
        $link.IconLocation = $env:BROWSR_BIN + ',0'
        $link.Description = 'Browsr web browser'
        $link.Save()
        $check = $shell.CreateShortcut($env:BROWSR_LNK)
        if ($check.TargetPath -ne $link.TargetPath -or $check.Arguments -ne $link.Arguments -or
            $check.IconLocation -ne ($env:BROWSR_BIN + ',0')) {
            throw 'Shortcut target, arguments, or Browsr app icon verification failed'
        }
    """, BROWSR_EXISTING=link, BROWSR_DEST=destination, BROWSR_LNK=temp_link,
          BROWSR_BIN=exe, BROWSR_LAUNCH_ARGS=workspace_launch_arguments(profile, import_pending))
        sid = next(csv.reader([subprocess.check_output(
            ["whoami.exe", "/user", "/fo", "csv", "/nh"], text=True).strip()]))[1]
        app_id = "Browsr." + base64.b32encode(hashlib.md5(sid.encode("ascii")).digest()).decode("ascii").rstrip("=")
        from tools.windows_shortcut_identity import set_identity
        set_identity(temp_link, app_id)
        os.replace(temp_link, link)
    finally:
        temp_link.unlink(missing_ok=True)


@contextlib.contextmanager
def notification_registration(helper, destination, *, registry_path=None):
    import winreg
    from tools.windows_shortcut_identity import _CLSID
    key_path = registry_path or (r"Software\Classes\CLSID\{" + _CLSID.upper() + r"}\LocalServer32")
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE)
        existed = True
    except FileNotFoundError:
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path)
        existed = False
    with key:
        def read(name):
            try: return winreg.QueryValueEx(key, name)
            except FileNotFoundError: return None
        old = {name: read(name) for name in ("", "ServerExecutable")}
        if any(old.values()):
            if not all(old.values()) or any(v[1] != winreg.REG_SZ for v in old.values()):
                raise ValueError("Unexpected Browsr notification registration")
            saved_path = Path(old["ServerExecutable"][0])
            if not saved_path.is_absolute() or old[""][0] != f'"{saved_path}"':
                raise ValueError("Unexpected Browsr notification command")
            prior = full_path(saved_path)
            if not prior.is_relative_to(destination) or prior.name.lower() != "notification_helper.exe":
                raise ValueError("The notification registration belongs to another installation")
            manifest = prior.parent / "browsr-runtime.json"
            if not manifest.is_file() or not prior.is_file():
                raise ValueError("The registered notification helper is missing its installation manifest")
            entries = json.loads(manifest.read_text(encoding="utf-8"))
            entry = entries.get("notification_helper.exe")
            if not entry or entry.get("sha256") != digest(prior):
                raise ValueError("The registered notification helper failed verification")
        try:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{helper}"')
            winreg.SetValueEx(key, "ServerExecutable", 0, winreg.REG_SZ, str(helper))
            yield
        except BaseException:
            for name, value in old.items():
                if value is None:
                    try: winreg.DeleteValue(key, name)
                    except FileNotFoundError: pass
                else:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])
            if not existed:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
            raise


def runtime_acl(folder):
    owner = next(csv.reader([subprocess.check_output(
        ["whoami.exe", "/user", "/fo", "csv", "/nh"], text=True).strip()]))[1]
    subprocess.run(["icacls.exe", str(folder), "/inheritance:r", "/grant:r",
                    f"*{owner}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F",
                    "*S-1-5-32-544:(OI)(CI)F", "*S-1-15-2-1:(OI)(CI)RX",
                    "*S-1-15-2-2:(OI)(CI)RX"], check=True, capture_output=True)


def check_acl(folder):
    shell("""
        $type = [Security.Principal.SecurityIdentifier]
        $required = [Security.AccessControl.FileSystemRights]::ReadAndExecute
        $write = [Security.AccessControl.FileSystemRights]::WriteData -bor
                 [Security.AccessControl.FileSystemRights]::AppendData -bor
                 [Security.AccessControl.FileSystemRights]::Delete -bor
                 [Security.AccessControl.FileSystemRights]::ChangePermissions
        if (!([IO.Directory]::GetAccessControl($env:BROWSR_FOLDER)).AreAccessRulesProtected) {
            throw 'Runtime root still inherits parent permissions'
        }
        foreach ($relative in @('chrome.exe','chrome.dll','locales/en-US.pak','arc-importer/pythonw.exe','arc-importer/importer.zip')) {
            $acl = [IO.File]::GetAccessControl([IO.Path]::Combine($env:BROWSR_FOLDER, $relative))
            foreach ($sid in @('S-1-15-2-1','S-1-15-2-2')) {
                $rules = @($acl.GetAccessRules($true,$true,$type) | Where-Object {
                    $_.IdentityReference.Value -eq $sid -and $_.AccessControlType -eq 'Allow'
                })
                if ($rules.Count -ne 1 -or ($rules[0].FileSystemRights -band $required) -ne $required -or
                    ($rules[0].FileSystemRights -band $write)) { throw 'Unexpected runtime sandbox permissions' }
            }
        }
    """, BROWSR_FOLDER=folder)


def install(args, *, packaged_inventory=None):
    import msvcrt
    build, dest = map(full_path, (args.build, args.destination))
    shortcut = full_path(args.shortcut or shortcut_path())
    canonical = (shortcut == full_path(shortcut_path()) and
                 dest == full_path(Path(os.environ["LOCALAPPDATA"]) / "Browsr" / "Application"))
    selected_profile = args.profile
    if selected_profile is None and canonical and shortcut.exists():
        # Preserve an imported daily workspace when updating with the documented
        # install command. The shortcut publisher verifies target ownership.
        arguments = shell("""
            [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
            (New-Object -ComObject WScript.Shell).CreateShortcut($env:BROWSR_EXISTING).Arguments
        """, BROWSR_EXISTING=shortcut)
        selected_profile = profile_from_shortcut_arguments(arguments)
    profile = full_path(selected_profile or Path(os.environ["LOCALAPPDATA"]) / "Browsr" / "User Data")
    evidence = full_path(args.evidence) if args.evidence else None
    if any(a.is_relative_to(b) for a, b in [(dest, build), (build, dest), (profile, dest),
                                            (dest, profile), (profile, build), (build, profile)]):
        raise ValueError("Build, installation and profile must have separate locations")
    if shortcut.suffix.lower() != ".lnk" or any(shortcut.is_relative_to(p) for p in (build, profile, dest)):
        raise ValueError("Choose a .lnk shortcut outside build, installation and profile")
    if evidence and (evidence.exists() or evidence == shortcut or
                     any(evidence.is_relative_to(p) for p in (build, profile, dest))):
        raise ValueError("Choose a new evidence file outside the installation, build and profile")
    if profile.exists() and not profile.is_dir():
        raise ValueError("Profile path must be a directory")
    if evidence:
        evidence.parent.mkdir(parents=True, exist_ok=True)
    if packaged_inventory is None:
        files = runtime_files(build)
    else:
        files = {}
        for name in packaged_inventory:
            rel = Path(name)
            if (rel.is_absolute() or rel.drive or rel.as_posix() != name or
                    ".." in rel.parts or ":" in name or not rel.name):
                raise ValueError("Invalid packaged runtime path")
            files[rel] = full_path(build / rel)
    version = version_of(build / "chrome.exe")
    dest.mkdir(parents=True, exist_ok=True)
    lock = dest / ".browsr-install.lock"
    if any(dest.iterdir()) and not full_path(lock).is_file():
        raise ValueError("Choose an empty destination or an existing Browsr installation")
    with lock.open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        # mkdtemp and the final version directory share a filesystem. The
        # shortcut is replaced after all files and ACLs have been verified.
        with tempfile.TemporaryDirectory(prefix=".browsr-stage-", dir=dest) as temporary:
            if packaged_inventory is None:
                from tools.importer_package import importer_files
                additional = importer_files(Path(temporary))
                if files.keys() & additional.keys():
                    raise ValueError("Importer components overlap the Chromium archive manifest")
                files.update(additional)
            stage = Path(temporary) / "runtime"
            stage.mkdir()
            inventory = {}
            observations = {}
            for rel, source in files.items():
                facts = source.stat()
                observations[source] = (facts.st_size, facts.st_mtime_ns)
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                checksum = digest(target)
                if checksum != digest(source):
                    raise OSError(f"Build changed during installation: {rel}")
                inventory[rel.as_posix()] = {"bytes": facts.st_size, "sha256": checksum}
            if packaged_inventory is not None and inventory != packaged_inventory:
                raise OSError("The downloaded runtime differs from its package manifest")
            for source, before in observations.items():
                now = source.stat()
                if before != (now.st_size, now.st_mtime_ns):
                    raise OSError("Build changed during installation. Retry after it finishes.")
            payload = json.dumps(inventory, sort_keys=True, indent=2).encode("utf-8")
            identity = hashlib.sha256(payload).hexdigest()
            release = full_path(dest / (version + "-" + identity[:16]))
            if release.exists():
                if (release / "browsr-runtime.json").read_bytes() != payload:
                    raise OSError("Installed version manifest differs from the build")
                check_acl(release)
                for rel, entry in inventory.items():
                    if digest(full_path(release / rel)) != entry["sha256"]:
                        raise OSError(f"Installed runtime file differs: {rel}")
            else:
                (stage / "browsr-runtime.json").write_bytes(payload)
                if version_of(stage / "chrome.exe") != version:
                    raise OSError("Executable version changed during installation")
                runtime_acl(stage)
                check_acl(stage)
                os.rename(stage, release)
        exe = release / "chrome.exe"
        helper = release / "notification_helper.exe"
        if not helper.is_file():
            raise FileNotFoundError("The notification helper is missing")
        shortcut.parent.mkdir(parents=True, exist_ok=True)
        pending = (profile / "Browsr import.json").is_file()
        # Registration is installed only for the canonical Start shortcut. A
        # custom fixture must not redirect the current user's real activator.
        if shortcut == full_path(shortcut_path()):
            with contextlib.ExitStack() as registrations:
                registrations.enter_context(notification_registration(helper, dest))
                if canonical:
                    from tools.windows_browser_registration import browser_registration
                    from tools.windows_uninstall_registration import uninstall_registration
                    registrations.enter_context(browser_registration(exe, profile, pending))
                    registrations.enter_context(uninstall_registration(
                        exe, shortcut, version, sum(item["bytes"] for item in inventory.values())))
                make_shortcut(shortcut, exe, profile, dest, pending)
            if canonical:
                ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
        else:
            make_shortcut(shortcut, exe, profile, dest, pending)
        receipt = dict(executable=str(exe), profile=str(profile), shortcut=str(shortcut),
                       version=version, sha256=identity, files=len(inventory), import_pending=pending,
                       default_apps_registered=canonical,
                       importer=str(release / "Import Arc Workspace.cmd"),
                       licenses=[name for name in inventory if name.startswith("licenses/")],
                       bytes=sum(i["bytes"] for i in inventory.values()))
        if evidence:
            with evidence.open("x", encoding="utf-8") as out:
                json.dump(receipt, out, indent=2)
        return receipt


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("Run on Windows")
    print(json.dumps(install(arguments()), indent=2))
