"""Capture native toolbar hovers in a disposable foreground browser window."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import sys
import time

from PIL import ImageChops, ImageGrab
from tests import arc_pointer_feedback, arc_visual_smoke


def check(hwnd, pid, output):
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.WindowFromPoint.restype = wintypes.HWND
    user.GetAncestor.restype = wintypes.HWND
    original = wintypes.POINT()
    user.GetCursorPos(ctypes.byref(original))
    helper = Path(__file__).with_name('read_blank_space_controls.ps1')
    controls = json.loads(subprocess.check_output([
        'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        str(helper), str(hwnd)], encoding='utf-8'))
    (output / 'toolbar-controls.json').write_text(json.dumps(controls, indent=2), encoding='utf-8')
    targets = [r for r in controls if r['kind'] == 'ControlType.Button' and
               (any(word in r['name'].lower() for word in ('collapse tabs', 'expand tabs',
                    'toggle sidebar', 'reload', 'back', 'forward')))]
    if not targets:
        raise AssertionError('No toolbar targets were found')
    bounds = wintypes.RECT()
    user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(bounds))
    neutral = (bounds.right - 60, (bounds.top + bounds.bottom) // 2)
    def capture_targets(rows, prefix):
        for index, row in enumerate(rows):
            if not row['enabled']:
                print('SKIP disabled', row['name'])
                continue
            x, y = round(row['left']), round(row['top'])
            w, h = round(row['width']), round(row['height'])
            box = (x, y, x + w, y + h)
            user.SetCursorPos(*neutral)
            time.sleep(.3)
            if user.GetForegroundWindow() != hwnd:
                raise RuntimeError('Fixture lost foreground focus')
            rest = ImageGrab.grab(bbox=box, all_screens=True).convert('RGB')
            if user.GetAncestor(user.WindowFromPoint(
                    wintypes.POINT(x + w // 2, y + h // 2)), 2) != hwnd:
                raise RuntimeError('Pointer target is outside the fixture')
            user.SetCursorPos(x + w // 2, y + h // 2)
            time.sleep(.35)
            hover = ImageGrab.grab(bbox=box, all_screens=True).convert('RGB')
            rest.save(output / f'{prefix}-{index}-rest.png')
            hover.save(output / f'{prefix}-{index}-hover.png')
            delta = ImageChops.difference(rest, hover).getbbox()
            if not delta:
                raise AssertionError('No visible hover feedback: ' + row['name'])
            print('PASS hover', row['name'], 'bounds', box)
    try:
        capture_targets(targets, 'toolbar')
        current = next((r['value'] for r in controls if r['kind'] == 'ControlType.Edit'
                        and str(r.get('value', '')).startswith('http://127.0.0.1:')), None)
        if not current or '/site/' not in current:
            raise RuntimeError('Expected the disposable local fixture URL')
        destination = current.rsplit('/', 1)[0] + '/9'
        # Only type the loopback address obtained from the fixture itself.
        command = ("Add-Type -AssemblyName System.Windows.Forms; "
                   "[System.Windows.Forms.SendKeys]::SendWait('^l'); "
                   "Start-Sleep -Milliseconds 400; "
                   f"[System.Windows.Forms.SendKeys]::SendWait('{destination}{{ENTER}}')")
        if user.GetForegroundWindow() != hwnd:
            raise RuntimeError('Fixture lost foreground before navigation')
        subprocess.run(['powershell', '-NoProfile', '-Command', command], check=True)
        time.sleep(2)
        def refreshed():
            return json.loads(subprocess.check_output([
                'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                str(helper), str(hwnd)], encoding='utf-8'))
        after = refreshed()
        back = next(r for r in after if r['name'] == 'Back' and r['enabled'])
        capture_targets([back], 'back-enabled')
        # Alt+Left returns to the previous fixture page, enabling Forward.
        if user.GetForegroundWindow() != hwnd:
            raise RuntimeError('Fixture lost foreground before Back')
        user.keybd_event(18, 0, 0, 0)
        user.keybd_event(37, 0, 0, 0)
        user.keybd_event(37, 0, 2, 0)
        user.keybd_event(18, 0, 2, 0)
        time.sleep(2)
        after = refreshed()
        forward = next(r for r in after if r['name'] == 'Forward' and r['enabled'])
        capture_targets([forward], 'forward-enabled')
    finally:
        user.SetCursorPos(original.x, original.y)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python -m tests.toolbar_hover_fixture EXE NEW_OUTPUT')
    arc_pointer_feedback.check = check
    arc_visual_smoke.capture(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]),
                             pointer_only=True)
