"""Verify enabled new-tab shortcut title contrast in headless forced colors."""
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
  const found = {};
  function scan(root) {
    for (const el of root.querySelectorAll('*')) {
      if (['addShortcut', 'voiceSearchButton', 'lensSearchButton'].includes(el.id)) {
        const style = getComputedStyle(el), rect = el.getBoundingClientRect();
        const title = el.querySelector('.tile-title');
        const titleStyle = title && getComputedStyle(title);
        found[el.id] = {disabled: el.disabled, hidden: el.hidden,
          visible: !!(rect.width && rect.height), title: el.title,
          color: titleStyle && titleStyle.color,
          backgroundImage: style.backgroundImage, mask: style.maskImage};
      }
      if (el.shadowRoot) scan(el.shadowRoot);
    }
  }
  scan(document);
  const probe = document.createElement('div');
  probe.style.backgroundColor = 'Canvas';
  document.body.append(probe);
  const canvas = getComputedStyle(probe).backgroundColor;
  probe.remove();
  const assets = {};
  for (const name of ['mic.svg', 'camera.svg']) {
    assets[name] = await new Promise(resolve => {
      const img = new Image();
      img.onload = () => resolve({ok: true, width: img.naturalWidth, height: img.naturalHeight});
      img.onerror = () => resolve({ok: false});
      img.src = 'chrome://resources/cr_components/searchbox/icons/' + name;
    });
  }
  return {forced: matchMedia('(forced-colors: active)').matches, canvas, found, assets};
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
            assert all(asset["ok"] and asset["width"] > 0 and asset["height"] > 0 for asset in result["assets"].values())
            shortcut = result["found"]["addShortcut"]
            assert shortcut["visible"] and not shortcut["disabled"] and not shortcut["hidden"]
            def luminance(color):
                channels = [int(x) / 255 for x in re.findall(r"\d+", color)[:3]]
                linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
                return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
            foreground, background = luminance(shortcut["color"]), luminance(result["canvas"])
            contrast = (max(foreground, background) + .05) / (min(foreground, background) + .05)
            print("Add shortcut title contrast", round(contrast, 2), flush=True)
            assert contrast >= 4.5, f"Enabled Add shortcut contrast {contrast:.2f}:1 below 4.5:1"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run(parser.parse_args().executable)
