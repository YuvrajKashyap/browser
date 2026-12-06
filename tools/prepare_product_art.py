"""Refresh the desktop Chromium branding patch from Browsr's original transparent PNG."""
import argparse
import base64
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import subprocess

from PIL import Image

REPO = Path(__file__).resolve().parents[1]


def generate(source):
    original = Image.open(REPO / 'src/branding/browsr.png').convert('RGBA')
    # Very faint, isolated pixels in the export extend beyond the visible artwork.
    bounds = original.getchannel('A').point(lambda a: 255 if a > 2 else 0).getbbox()
    art = original.crop(bounds)

    @lru_cache
    def square(size):
        scaled = art.copy()
        scaled.thumbnail((size, size), Image.Resampling.LANCZOS)
        result = Image.new('RGBA', (size, size))
        result.alpha_composite(scaled, ((size-scaled.width)//2, (size-scaled.height)//2))
        return result

    theme = source / 'chrome/app/theme'
    product = theme / 'chromium'
    mac = product / 'mac'
    files = set()
    pngs = set(product.glob('product_logo*.png'))
    pngs.update((product / 'linux').glob('product_logo*.png'))
    pngs.update((product / 'win/tiles').glob('*.png'))
    pngs.update((mac / 'Assets.xcassets').rglob('*.png'))
    pngs.add(mac / 'AppIcon.icon/Assets/ring.png')
    for directory in theme.glob('default_*_percent/chromium'):
        pngs.update(directory.rglob('product_logo*.png'))
    for directory in (source / 'components/resources').glob('default_*_percent/chromium'):
        pngs.update(directory.glob('product_logo*.png'))
        pngs.update(directory.glob('favicon_product.png'))
    for p in sorted(pngs):
        with Image.open(p) as existing:
            w, h = existing.size
        # Former wide wordmarks become a compact, intrinsically square brand mark.
        size = min(w, h)
        if p.name == 'ring.png':
            size = 1024
        square(size).save(p)
        files.add(p)
    ico_files = list((product / 'win').glob('*.ico'))
    ico_files += list((source / 'chrome/installer').glob('*/*.ico'))
    for p in ico_files:
        square(256).save(p, sizes=[(n,n) for n in (16,20,24,32,40,48,64,128,256)])
        files.add(p)
    # Keep a product-owned multi-resolution icon for the Windows installer
    # executable. Chromium's embedded icon and app shortcuts are built from
    # the same master artwork.
    master_icon = REPO / 'src/branding/browsr.ico'
    square(256).save(master_icon, format='ICO',
                     sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    icon = mac / 'app.icns'
    square(1024).save(icon, format='ICNS')
    files.add(icon)
    config = mac / 'AppIcon.icon/icon.json'
    spec = json.loads(config.read_text())
    spec['groups'] = [{'layers':[{'glass':False,'image-name':'ring.png','name':'Browsr'}]}]
    config.write_text(json.dumps(spec, indent=2)+'\n', encoding='utf-8', newline='\n')
    files.add(config)
    png = BytesIO()
    square(256).save(png, format='PNG')
    data = base64.b64encode(png.getvalue()).decode()
    dark_toolbar = source / 'ui/webui/resources/images/chrome_logo_dark.svg'
    for p in [*product.glob('product_logo*.svg'), dark_toolbar]:
        size = 24 if p == dark_toolbar else 256
        p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{size}" height="{size}" viewBox="0 0 256 256"><image width="256" height="256" xlink:href="data:image/png;base64,{data}"/></svg>\n', encoding='utf-8', newline='\n')
        files.add(p)
    # Some native APIs only accept a VectorIcon. Encode runs of identical
    # pixels from the small icon, preserving its colors and transparent outline.
    small = square(32).quantize(colors=128, method=Image.Quantize.FASTOCTREE).convert('RGBA')
    runs = defaultdict(list)
    for y in range(small.height):
        x = 0
        while x < small.width:
            color = small.getpixel((x, y))
            end = x + 1
            while end < small.width and small.getpixel((end, y)) == color:
                end += 1
            if color[3] > 2:
                runs[color].append(f'ROUND_RECT, {x}, {y}, {end-x}, 1, 0,')
            x = end
    lines = ['// Generated from the Browsr product artwork.', 'CANVAS_DIMENSIONS, 32,']
    for (red, green, blue, alpha), rectangles in runs.items():
        lines.extend(['NEW_PATH,', f'PATH_COLOR_ARGB, {alpha}, {red}, {green}, {blue},',
                      'DISABLE_AA,', *rectangles])
    for rel in ('chrome/app/vector_icons/chrome_product.icon',
                'chrome/app/vector_icons/browser_logo_old.icon',
                'components/omnibox/browser/vector_icons/chrome_product.icon',
                'ui/message_center/vector_icons/chrome_product.icon',
                'components/vector_icons/chromium/product.icon',
                'components/vector_icons/chromium/product_refresh.icon'):
        p = source / rel
        p.write_text('\n'.join(lines)+'\n', encoding='utf-8', newline='\n')
        files.add(p)
    with (REPO / 'patches/browsr-product-art.patch').open('wb') as output:
        subprocess.run(['git', 'diff', '--no-ext-diff', '--no-renames', '--binary', 'HEAD', '--',
                        *sorted(str(p.relative_to(source)) for p in files)], cwd=source, stdout=output, check=True)
    print(f'Prepared {len(files)} desktop logo resources.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('chromium', type=Path)
    generate(parser.parse_args().chromium.resolve())
