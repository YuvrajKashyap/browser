"""Verify new-tab search text contrast in headless forced colors."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.request import urlopen

from tests.timed_archive_smoke import launched, wait_for

EXPRESSION = r"""(async () => {
  const root = document.querySelector('ntp-app').shadowRoot;
  const search = root.querySelector('ntp-searchbox').shadowRoot;
  const inputRoot = search.querySelector('cr-searchbox-input').shadowRoot;
  const input = [...inputRoot.querySelectorAll('input, textarea')].find(el => el.getClientRects().length);
  if (!input) throw Error('Missing visible search input');
  input.focus();
  const probe = document.createElement('div');
  probe.style.backgroundColor = 'Canvas';
  document.body.append(probe);
  const canvas = getComputedStyle(probe).backgroundColor;
  probe.remove();
  return {forced: matchMedia('(forced-colors: active)').matches, canvas,
    color: getComputedStyle(input).color, focused: inputRoot.activeElement === input,
    extraActions: !!(root.querySelector('cr-most-visited, ntp-action-chips, #oneGoogleBar') ||
      search.querySelector('#composeButton, #lensSearchButton, #voiceSearchButton'))};
})()"""


def run(executable):
    with tempfile.TemporaryDirectory(prefix="browsr-web-contrast-") as tmp:
        root = Path(tmp)
        with launched(executable, root, headless=True, extra_args=["--force-high-contrast", "--window-size=1200,800"]) as pages:
            wait_for(pages)
            time.sleep(3)
            port = int((root / "DevToolsActivePort").read_text().splitlines()[0])
            targets = json.load(urlopen(f"http://127.0.0.1:{port}/json/list"))
            target = next(t for t in targets if t["type"] == "page")
            script = """const ws=new WebSocket(process.argv[1]);
ws.onopen=()=>ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression:process.argv[2],returnByValue:true,awaitPromise:true}}));
ws.onmessage=e=>{const v=JSON.parse(e.data);if(v.id===1){console.log(JSON.stringify(v));ws.close()}};"""
            response = json.loads(subprocess.check_output(["node", "-e", script, target["webSocketDebuggerUrl"], EXPRESSION], timeout=15))
            result = response["result"]["result"]["value"]
            print(json.dumps(result), flush=True)
            assert result["forced"]
            assert result["focused"] and not result["extraActions"]
            def luminance(color):
                channels = [int(x) / 255 for x in re.findall(r"\d+", color)[:3]]
                linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
                return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
            foreground, background = luminance(result["color"]), luminance(result["canvas"])
            contrast = (max(foreground, background) + .05) / (min(foreground, background) + .05)
            print("Search input contrast", round(contrast, 2), flush=True)
            assert contrast >= 4.5, f"Search input contrast {contrast:.2f}:1 below 4.5:1"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run(parser.parse_args().executable)
