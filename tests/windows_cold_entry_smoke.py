"""Check a fresh Windows shortcut and a cold HTTPS handler using private profiles."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen

from tests.timed_archive_smoke import wait_for
from tests.windows_default_handler_smoke import default_associations, development_command
from tools.install_windows import make_shortcut, shell


def cold_launch(command, profile, expected):
    process = subprocess.Popen(command)
    try:
        def targets():
            port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                return [t["url"] for t in json.load(response) if t["type"] == "page"]

        def ready():
            urls = targets()
            return urls if any(expected(url) for url in urls) else None

        visible = wait_for(ready)
        assert all(not url.startswith("chrome://intro") for url in visible), visible
        port, path = (profile / "DevToolsActivePort").read_text().splitlines()[:2]
        subprocess.run(["node", "-e", "const s=new WebSocket(process.argv[1]);"
                        "s.onopen=()=>s.send(JSON.stringify({id:1,method:'Browser.close'}));",
                        f"ws://127.0.0.1:{port}{path}"], timeout=10, check=True)
        assert process.wait(timeout=35) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def check(exe):
    choices = default_associations()
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        link = root / "Browsr.lnk"
        profile = root / "new shortcut profile"
        make_shortcut(link, exe, profile, exe.parent.parent, False)
        fields = json.loads(shell("""
            $link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:BROWSR_TEST_LINK)
            @($link.TargetPath, $link.Arguments) | ConvertTo-Json -Compress
        """, BROWSR_TEST_LINK=link))
        assert Path(fields[0]).samefile(exe)
        cold_launch(f'"{fields[0]}" {fields[1]} --remote-debugging-port=0', profile,
                    lambda url: url.startswith(("chrome://newtab", "chrome://browsr")))
        # Verify shell dispatch opens the exact HTTPS operand as the first page.
        # A closed loopback port avoids certificates and external site access.
        address = "https://127.0.0.1:9/external%20link?q=two%20words#anchor"
        external = root / "new handler profile"
        template = development_command(exe, external)
        command = template.replace(" --single-argument ", " --remote-debugging-port=0 --single-argument ")
        cold_launch(command.replace("%1", address), external, lambda url: url == address)
    assert choices == default_associations()
    print("PASS fresh Browsr shortcut and cold HTTPS handler skipped Chromium onboarding and preserved associations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    check(parser.parse_args().executable.resolve())
