"""Capture normal and fullscreen white/gray pages in disposable Windows sessions."""
import argparse
import ctypes
from pathlib import Path
import tempfile
import time

from tests.arc_outline_pixels import check
from tests.arc_visual_smoke import print_window, windows
from tests.timed_archive_smoke import launched, wait_for


def run(executable, output, scale=None, diagnostic=False):
    output.mkdir(parents=True, exist_ok=True)
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    for name, level in [('white', 255), ('gray', 128)]:
        with tempfile.TemporaryDirectory(prefix='browsr-outline-') as tmp:
            root = Path(tmp)
            page = root / (name + '.html')
            page.write_text(f'<!doctype html><style>html,body{{margin:0;background:rgb({level},{level},{level})}}</style>')
            flags = ['--test-type', '--enable-logging',
                     '--log-file=' + str(output / (name + '-chrome.log')), page.as_uri()]
            if scale:
                flags.insert(0, '--force-device-scale-factor=' + scale)
            with launched(executable, root, extra_args=flags) as pages:
                wait_for(lambda: page.name in ' '.join(pages()))
                hwnd = wait_for(lambda: next((h for h, _ in windows(pages.browser_pid)), None))
                user32.ShowWindow(hwnd, 3)
                user32.SetForegroundWindow(hwnd)
                time.sleep(2)
                assert user32.GetForegroundWindow() == hwnd
                path = output / (name + '.png')
                print_window(hwnd).save(path)
                if diagnostic:
                    try:
                        check(path, level, scale == '1.5')
                    except AssertionError as error:
                        print('DIAGNOSTIC mismatch', error, flush=True)
                else:
                    check(path, level, scale == '1.5')
                user32.keybd_event(0x7a, 0, 0, 0)
                user32.keybd_event(0x7a, 0, 2, 0)
                time.sleep(2)
                image = print_window(hwnd).convert('RGB')
                image.save(output / (name + '-fullscreen.png'))
                print(name, 'fullscreen top', image.getpixel((image.width // 2, 0)), flush=True)
                assert image.getpixel((image.width // 2, 0)) == (level, level, level)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('executable', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--scale')
    p.add_argument('--diagnostic', action='store_true')
    a = p.parse_args()
    run(a.executable, a.output, a.scale, a.diagnostic)
