"""Measure the copy icon, painted host and site-controls icon in native HTTPS captures."""
import argparse
import json
from pathlib import Path

from PIL import Image


def ink_groups(filename):
    with Image.open(filename) as im:
        region = range(im.width * 38 // 100, im.width * 62 // 100)
        groups = []
        for x in region:
            bg = im.getpixel((x, 1))[:3]
            if not any(sum(c-b for c,b in zip(im.getpixel((x,y))[:3], bg)) > 99 for y in range(3,39)):
                continue
            if not groups or x - groups[-1][-1] > 13:
                groups.append([])
            groups[-1].append(x)
        assert len(groups) == 3, [(g[0],g[-1]) for g in groups]
        return [(g[0],g[-1]) for g in groups]


def measure(directory):
    results = {}
    for name, host in (("https","example.com"), ("youtube","youtube.com"), ("subdomain","developer.mozilla.org")):
        states = json.loads((directory / f"{name}-maximized-states.json").read_text())
        for state, data in states.items():
            assert data["displayed_address"] == host, (name,state,data["displayed_address"])
            copy, text, controls = ink_groups(directory / f"{name}-maximized-{state}.png")
            # Both Arc short-host examples have resting icon centers 222 px
            # apart. On longer names the two gaps expand to 28 px each.
            gaps = [text[0]-copy[1]-1, controls[0]-text[1]-1]
            pitch = (sum(controls)-sum(copy))/2
            key = f"{name}-{state}"
            results[key] = {"copy":copy,"text":text,"controls":controls,"gaps":gaps,"pitch":pitch}
            print(key, results[key], flush=True)
    (directory / "secure-toolbar-geometry.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    measure(parser.parse_args().directory)
