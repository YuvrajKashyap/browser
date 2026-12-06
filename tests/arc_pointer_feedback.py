"""Verify visible pointer feedback on the shelf and command results of the visual fixture."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import time

from PIL import ImageChops, ImageGrab


REFERENCE_SPACES = ("Personal", "Career", "UT Dallas", "Finances", "Business", "Sandbox", "Media")


def check(hwnd, pid, output):
    user = ctypes.windll.user32
    original = wintypes.POINT()
    user.GetCursorPos(ctypes.byref(original))
    bounds = wintypes.RECT()
    user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(bounds))
    neutral = (bounds.right - 80, (bounds.top + bounds.bottom) // 2)

    def focus():
        if user.GetForegroundWindow() == hwnd:
            return
        helper = Path(__file__).with_name("focus_fixture_window.ps1")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f". '{helper}'; if (!([BrowsrFixtureFocus]::Select([IntPtr]{hwnd}, {pid}))) {{exit 1}}"],
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)

    def move(x, y):
        focus()
        if user.GetAncestor(user.WindowFromPoint(wintypes.POINT(x, y)), 2) != hwnd:
            raise RuntimeError("Pointer target is outside the disposable fixture")
        if not user.SetCursorPos(x, y):
            raise ctypes.WinError()
        time.sleep(.35)

    def controls():
        return json.loads(subprocess.check_output([
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(Path(__file__).with_name("read_blank_space_controls.ps1")), str(hwnd)
        ], encoding="utf-8", timeout=20, creationflags=subprocess.CREATE_NO_WINDOW))

    def box(row):
        return tuple(round(x) for x in (row["left"], row["top"],
                     row["left"] + row["width"], row["top"] + row["height"]))

    def center(b):
        return (b[0] + b[2]) // 2, (b[1] + b[3]) // 2

    def sample(b):
        return ImageGrab.grab(bbox=b, all_screens=True).convert("RGB")

    failures = []

    def verify(row, name, neighbors=(), *, tooltip=False):
        b = box(row)
        move(*neutral)
        idle = sample(b)
        boxes = [box(other) for other in neighbors]
        if boxes:
            strip = (min(r[0] for r in boxes), min(r[1] for r in boxes),
                     max(r[2] for r in boxes), max(r[3] for r in boxes))
            rest_strip = sample(strip)
        move(*center(b))
        hovered = sample(b)
        if tooltip:
            tip_area = (max(bounds.left, b[0] - 80), max(bounds.top, b[1] - 84),
                        min(bounds.right, b[2] + 80), b[3] + 2)
            tip = sample(tip_area)
            tip.save(output / f"{name}-tooltip.png")
            # Sample several pixels across the label so letters and rounded
            # corners cannot be mistaken for its bottom edge.
            center_x = center(b)[0] - tip_area[0]
            button_top = b[1] - tip_area[1]
            label_rows = [y for y in range(button_top) if any(
                tip.getpixel((center_x + dx, y)) == (46, 46, 46)
                for dx in (-4, 0, 4))]
            gap = button_top - 1 - max(label_rows) if label_rows else None
            scale = user.GetDpiForWindow(wintypes.HWND(hwnd)) / 96
            if gap is None or not 0 <= gap <= round(9 * scale):
                failures.append(f"{name}: tooltip gap was {gap} device pixels")
        if boxes:
            hover_strip = sample(strip)
        move(*neutral)
        after = sample(b)
        for state, image in (("idle", idle), ("hover", hovered)):
            image.save(output / f"{name}-{state}.png")
        def changed(a, b):
            # Require a visible surface change across the row or tile.
            hist = ImageChops.difference(a, b).convert("L").histogram()
            return sum(hist[3:]) / sum(hist)
        delta = changed(idle, hovered)
        for left, top, right, bottom in boxes:
            area = (left - strip[0], top - strip[1], right - strip[0], bottom - strip[1])
            if changed(rest_strip.crop(area), hover_strip.crop(area)) > .05:
                failures.append(f"{name}: hovering also changed a neighboring target")
        if delta < .12 or changed(idle, after) > .05:
            failures.append(f"{name}: {delta:.1%} changed on entry, {changed(idle, after):.1%} on exit")
            return
        print(f"PASS {name} hover ({delta:.0%} changed) and exit", flush=True)

    try:
        rows = controls()
        shelf = []
        for number, title in enumerate(REFERENCE_SPACES, start=1):
            chip = next(r for r in rows if r["name"] == title and r["width"] < 100)
            shelf.append(("space-chip" if number == 2 else f"space-{number}", chip))
        for label in ("Library", "Add"):
            shelf.append(("shelf-" + label.lower(), next(
                r for r in rows if r["name"] == label and r["width"] < 100)))
        for name, target in shelf:
            verify(target, name, [other for _, other in shelf if other is not target], tooltip=True)
        focus()
        user.keybd_event(17, 0, 0, 0)
        try:
            user.keybd_event(84, 0, 0, 0)
            user.keybd_event(84, 0, 2, 0)
        finally:
            user.keybd_event(17, 0, 2, 0)
        time.sleep(.4)
        rows = controls()
        (output / "command-controls.json").write_text(json.dumps(rows), encoding="utf-8")
        home = next(r for r in rows if "Home" in r["name"] and "Browsr" in r["name"] and r["kind"] == "ControlType.Button")
        suggestions = sorted((row for row in rows if row["kind"] == home["kind"] and
                              row["left"] == home["left"] and row["width"] == home["width"]),
                             key=lambda row: row["top"])
        if len(suggestions) != 5 or suggestions[-1] is not home:
            raise AssertionError("Expected four tab suggestions and the Browsr Home footer")
        for index, suggestion in enumerate(suggestions[1:], start=2):
            name = "command-suggestion" if suggestion is home else f"command-row-{index}"
            verify(suggestion, name, [other for other in suggestions if other is not suggestion])
        # Move keyboard selection to the second row so the first row's pointer
        # feedback can be measured independently of its keyboard highlight.
        user.keybd_event(40, 0, 0, 0)
        user.keybd_event(40, 0, 2, 0)
        time.sleep(.2)
        verify(suggestions[0], "command-row-1", suggestions[1:])
        if user.GetForegroundWindow() != hwnd:
            raise RuntimeError("Disposable command bar lost focus")
        user.keybd_event(27, 0, 0, 0)
        user.keybd_event(27, 0, 2, 0)
        if failures:
            raise AssertionError("Pointer feedback failed for " + "; ".join(failures))
    finally:
        user.SetCursorPos(original.x, original.y)
