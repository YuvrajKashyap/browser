"""Capture the native Windows frame with seven synthetic Spaces and twelve Favorites.

Run from the repository root with Pillow 11.2.1+ installed:
    python -m tests.arc_visual_smoke BROWSER_EXE NEW_OUTPUT_DIRECTORY
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import io
import math
import wave
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import time

from PIL import Image, ImageDraw, ImageGrab

from tools.arc_transfer import prepare_profile


def make_profile(root, port, audio_today=False, *, empty_space=False, shelf_reference=False):
    source = root / "arc"
    cache = source / "SidebarItemsFaviconCache"
    cache.mkdir(parents=True)
    favorites = [f"favorite-{i + 1}" for i in range(12)]
    pins = (["Learning", "Practice", "Source", "Tutorials", "Interview"] if empty_space
            else ["Portal", "Dashboard"])
    items = ["grid", {"childrenIds": favorites}, "pins", {"childrenIds": pins}]
    today = [f"Today media {i + 1}" for i in range(8)] if audio_today else []
    if today:
        items.extend(["today-list", {"childrenIds": today}])
    for i, key in enumerate(favorites + pins + today):
        url = f"http://127.0.0.1:{port}/site/{i + 1}"
        items.extend([key, {"title": key, "data": {"tab": {"savedURL": url}}}])
        icon = Image.new("RGB", (32, 32), ((55 + 37 * i) % 256, (115 + 59 * i) % 256, 147))
        ImageDraw.Draw(icon).text((7, 7), str(i + 1), fill="white")
        icon.save(cache / hashlib.md5(key.encode(), usedforsecurity=False).hexdigest(), format="PNG")
    tint = (35, 58, 159) if empty_space else (52, 105, 60)
    if shelf_reference:
        from tests.arc_pointer_feedback import REFERENCE_SPACES
        tint = (50, 41, 71)
    spaces = []
    for i, symbol in enumerate(["🌍", "💼", "🎓", "💵", "💸", "⌛", "🎥"]):
        style = {"iconType": {"emoji_v2": symbol}, "windowTheme": {"primaryColorPalette": {
            "midTone": dict(zip(("red", "green", "blue"), (v / 255 for v in tint)))}}}
        if empty_space:
            color = dict(style["windowTheme"]["primaryColorPalette"]["midTone"], alpha=1)
            style["windowTheme"]["background"] = {"single": {"_0": {"style": {"color": {"_0": {
                "blendedSingleColor": {"_0": {"color": color, "translucencyStyle": "light",
                    "modifiers": {"intensityFactor": .10, "overlay": "grain", "noiseFactor": 0}}}
            }}}}}}
        title = REFERENCE_SPACES[i] if shelf_reference else f"Space {i + 1}"
        spaces.extend([f"s{i + 1}", {"title": title, "customInfo": style,
                                      "containerIDs": (["pinned", "pins", "unpinned", "today-list"] if today else ["pinned", "pins"]) if i == 2 else []}])
    sidebar = {"sidebar": {"containers": [{"spaces": spaces, "items": items,
                                           "topAppsContainerIDs": [None, "grid"]}]}}
    (source / "StorableSidebar.json").write_text(json.dumps(sidebar), encoding="utf-8")
    window = {"id": "test-window", "focusedSpaceID": "s3", "sidebarMode": "anchored", "sidebarWidth": 222,
              "contents": {"splitViewState": {"focusedContentID": "pane", "windowContentIDs": ["pane"]},
                           "windowContentSidebarItemMap": {"keysToValues": ["pane", today[6] if today else "favorite-8"]}}}
    if empty_space:
        window["contents"] = {"splitViewState": {"windowContentIDs": []},
                              "windowContentSidebarItemMap": {"keysToValues": []}}
    (source / "StorableWindows.json").write_text(json.dumps({"windows": [window]}), encoding="utf-8")
    profile = root / "browsr"
    prepare_profile(source, profile, None)
    return profile


def windows(pid):
    user32 = ctypes.windll.user32
    found = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback
    def visit(hwnd, unused):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            found.append((hwnd, title.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def require_private_desktop():
    user32 = ctypes.windll.user32
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    desktop = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    if not user32.GetUserObjectInformationW(wintypes.HANDLE(desktop), 2, name,
                                             ctypes.sizeof(name), ctypes.byref(needed)):
        raise ctypes.WinError()
    if not name.value.startswith("BrowsrFixture"):
        raise RuntimeError("--private-capture must run through tests.private_desktop")


def print_window(hwnd):
    """Capture only this native window, including GPU-composited content."""
    user32, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = wintypes.HWND(hwnd)
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError()
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise ValueError("The test window has no drawable area")
    for function in (user32.GetWindowDC, gdi.CreateCompatibleDC,
                     gdi.CreateCompatibleBitmap, gdi.SelectObject):
        function.restype = wintypes.HANDLE
    dc = wintypes.HDC(user32.GetWindowDC(hwnd))
    mem = wintypes.HDC(gdi.CreateCompatibleDC(dc))
    bitmap = wintypes.HBITMAP(gdi.CreateCompatibleBitmap(dc, width, height))
    previous = None
    try:
        if not dc or not mem or not bitmap:
            raise ctypes.WinError()
        previous = wintypes.HANDLE(gdi.SelectObject(mem, bitmap))
        if not previous or not user32.PrintWindow(hwnd, mem, 2):  # PW_RENDERFULLCONTENT
            raise OSError("PrintWindow could not paint the synthetic window")
        gdi.SelectObject(mem, previous)
        previous = None
        header = ctypes.create_string_buffer(struct.pack(
            "<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0))
        pixels = ctypes.create_string_buffer(width * height * 4)
        if gdi.GetDIBits(mem, bitmap, 0, height, pixels, header, 0) != height:
            raise OSError("Windows returned an incomplete capture")
        return Image.frombytes("RGB", (width, height), pixels.raw, "raw", "BGRX")
    finally:
        if previous:
            gdi.SelectObject(mem, previous)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if mem:
            gdi.DeleteDC(mem)
        if dc:
            user32.ReleaseDC(hwnd, dc)


def visible_window(hwnd):
    # DirectComposition can exclude WebContents from PrintWindow. Sample the
    # screen only while this fixture owns the exposed frame.
    user32 = ctypes.windll.user32
    hwnd = wintypes.HWND(hwnd)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    user32.WindowFromPoint.restype = wintypes.HWND
    visible_window.last_failure = None
    def rejected(reason):
        visible_window.last_failure = reason
        return None
    bounds = wintypes.RECT()
    result = ctypes.windll.dwmapi.DwmGetWindowAttribute(
        hwnd, 9, ctypes.byref(bounds), ctypes.sizeof(bounds))
    if result:
        return rejected(f"DwmGetWindowAttribute failed with HRESULT {result}")
    # Windows extends a maximized frame beyond the monitor's work area for
    # resizing. Those invisible pixels may belong to the shell or another
    # monitor. Limit the fallback to the actual visible work area.
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    monitor = wintypes.HANDLE(user32.MonitorFromWindow(hwnd, 2))
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return rejected("Could not resolve the fixture monitor work area")
    bounds.left = max(bounds.left, info.work.left)
    bounds.top = max(bounds.top, info.work.top)
    bounds.right = min(bounds.right, info.work.right)
    bounds.bottom = min(bounds.bottom, info.work.bottom)
    if bounds.right <= bounds.left or bounds.bottom <= bounds.top:
        return rejected("The fixture has no exposed pixels inside its monitor work area")

    def owned():
        if user32.GetForegroundWindow() != hwnd.value:
            return "the fixture is not the foreground window"
        for x in range(bounds.left + 2, bounds.right - 1, 48):
            for y in range(bounds.top + 2, bounds.bottom - 1, 48):
                window = user32.WindowFromPoint(wintypes.POINT(x, y))
                if user32.GetAncestor(wintypes.HWND(window), 2) != hwnd.value:
                    return f"screen point ({x}, {y}) is not owned by the fixture root window"
        return None
    reason = owned()
    if reason:
        return rejected(reason)
    image = ImageGrab.grab(bbox=(bounds.left, bounds.top, bounds.right, bounds.bottom),
                           all_screens=True)
    expected_size = (bounds.right - bounds.left, bounds.bottom - bounds.top)
    if image.size != expected_size:
        return rejected(f"screen capture returned {image.size}, expected exposed bounds {expected_size}")
    reason = owned()
    if reason:
        return rejected(reason)
    return image


def is_painted(image, dpi):
    # A title can arrive before DWM paints either the page or the sidebar.
    scale = dpi / 96
    sidebar = image.crop((round(12 * scale), round(36 * scale), round(190 * scale),
                          min(image.height, round(420 * scale)))).resize((90, 150))
    colors = sidebar.getcolors(90 * 150)
    page = image.crop((image.width // 2, image.height // 3,
                       image.width * 3 // 4, image.height * 2 // 3)).resize((32, 32))
    tile_pixels = sum(count for count, color in colors
                      if any(all(abs(a-b) < 14 for a, b in zip(color, expected))
                             for expected in ((66, 115, 73), (64, 55, 83))))
    return (len(colors) > 32 and tile_pixels > 600 and
            dict((color, count) for count, color in page.getcolors(1024)).get((16, 26, 42), 0) > 850)


def frame_measurements(image):
    background = (16, 26, 42)
    row, col = image.height // 2, image.width // 2
    left = next(x for x in range(image.width) if image.getpixel((x, row)) == background)
    top = next(y for y in range(image.height) if image.getpixel((col, y)) == background)
    right = next(x for x in reversed(range(image.width)) if image.getpixel((x, row)) == background)
    bottom = next(y for y in reversed(range(image.height)) if image.getpixel((col, y)) == background)
    corners = {}
    for name, x, y, dx, dy in (("top_left", left, top, 1, 1),
                               ("top_right", right, top, -1, 1),
                               ("bottom_left", left, bottom, 1, -1),
                               ("bottom_right", right, bottom, -1, -1)):
        corners[name] = [next((i for i in range(24) if image.getpixel(
            (x + i * dx, y + inset * dy)) == background), None) for inset in range(12)]
    sidebar = image.crop((0, top, left, image.height))
    samples = sidebar.getcolors(sidebar.width * sidebar.height)
    return {"viewport_left": left, "viewport_top": top,
            "viewport_right_inset": image.width - right - 1,
            "viewport_bottom_inset": image.height - bottom - 1,
            "corner_insets_in_scan_order": corners,
            "dominant_sidebar_rgb": list(max(samples)[1])}


def fixture_tone():
    sample_rate = 8000
    with io.BytesIO() as stream:
        with wave.open(stream, "wb") as wav:
            wav.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(struct.pack("<h", round(5000 * math.sin(i * 2 * math.pi * 220 / sample_rate)))
                                     for i in range(sample_rate)))
        return stream.getvalue()


class FixturePage(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        if self.path == "/test-tone.wav":
            tone = fixture_tone()
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(tone)))
            self.end_headers()
            self.wfile.write(tone)
            return
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        page = ("<!doctype html><title>Browsr visual fixture " + self.path + "</title>"
                "<style>body{background:#101a2a;color:white;font:16px system-ui;margin:40px}</style>"
                "<main>Workspace preview</main>")
        if self.path == "/site/21":
            page += '<audio autoplay loop src="/test-tone.wav"></audio>'
        self.wfile.write(page.encode())

    def log_message(self, *args):
        pass


def capture(executable, output, audio_today=False, sidebar_input=False, pointer_only=False,
            private_capture=False, resize_only=False):
    output.mkdir()
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    if private_capture:
        require_private_desktop()
        if sidebar_input or pointer_only:
            raise ValueError("Private capture cannot run physical pointer checks")
    with ThreadingHTTPServer(("127.0.0.1", 0), FixturePage) as server, tempfile.TemporaryDirectory() as temp:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        profile = make_profile(Path(temp), server.server_port, audio_today, shelf_reference=pointer_only or sidebar_input)
        # Use the silent output device. --mute-audio zeros the samples before
        # Chromium can recognize the stream as audible and show its native icon.
        audio_args = ["--autoplay-policy=no-user-gesture-required", "--disable-audio-output"] if audio_today else []
        expected_title = "Browsr visual fixture /site/" + ("21" if audio_today else "8")
        network_args = ["--enable-features=NetworkServiceInProcess2"] if private_capture else []
        proc = subprocess.Popen([executable, *audio_args, *network_args, "--user-data-dir=" + str(profile), "--browsr-import-workspace", "--browsr-import-launcher",
                                 "--no-first-run", "--no-default-browser-check", "--start-maximized", "about:blank"])
        try:
            until = time.monotonic() + 60
            while time.monotonic() < until and proc.poll() is None:
                match = next(((hwnd, title) for hwnd, title in windows(proc.pid)
                              if title.startswith(expected_title)), None)
                if match:
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("The browser did not select the expected synthetic tab in the imported window")
            hwnd, title = match
            if not private_capture:
                # On the physical desktop, focus only the newly launched
                # disposable fixture before requesting screen pixels.
                focus = Path(__file__).with_name("focus_fixture_window.ps1")
                command = (". $env:BROWSR_FOCUS_HELPER; "
                           "$end=(Get-Date).AddSeconds(8); do { "
                           "if ([BrowsrFixtureFocus]::Select([IntPtr][long]$env:BROWSR_HWND, "
                           "[uint32]$env:BROWSR_FIXTURE_PID)) { exit 0 }; Start-Sleep -Milliseconds 150 "
                           "} while ((Get-Date) -lt $end); exit 1")
                activation_env = dict(os.environ, BROWSR_FOCUS_HELPER=str(focus),
                                      BROWSR_HWND=str(hwnd), BROWSR_FIXTURE_PID=str(proc.pid))
                subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-Command", command], timeout=30, check=True, env=activation_env)
            if pointer_only:
                from tests.arc_pointer_feedback import check
                check(hwnd, proc.pid, output)
                return
            dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd))
            deadline = time.monotonic() + 25
            prior = None
            focus_retries = 0
            while time.monotonic() < deadline:
                image = print_window(hwnd)
                if prior is None and not (output / "window-debug.png").exists():
                    image.save(output / "window-debug.png")
                if not private_capture and not is_painted(image, dpi):
                    visible = visible_window(hwnd)
                    if visible is not None:
                        image = visible
                    elif (visible_window.last_failure == "the fixture is not the foreground window"
                          and focus_retries < 2):
                        focus_retries += 1
                        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                        "-Command", command], timeout=30, check=True,
                                       env=activation_env)
                if is_painted(image, dpi):
                    # Inspect a stable frame after fonts, icons and layout settle.
                    sample = image.resize((160, 90)).tobytes()
                    if sample == prior:
                        break
                    prior = sample
                else:
                    # Stability requires consecutive frames that both contain
                    # the expected page and sidebar paint.
                    prior = None
                time.sleep(0.5)
            else:
                reason = getattr(visible_window, "last_failure", None)
                detail = f"; last screen fallback attempt: {reason}" if reason else ""
                raise RuntimeError("No stable capture containing both the painted sidebar and fixture page" + detail)
            image.save(output / "window.png")
            crop_width = round(240 * dpi / 96)
            image.crop((0, 0, crop_width, image.height)).save(output / "sidebar.png")
            (output / "capture.json").write_text(json.dumps({"title": title, "dpi": dpi,
                "pixels": list(image.size), **frame_measurements(image), "space": 3, "selected": "Today media 7" if audio_today else "favorite-8"}, indent=2), encoding="utf-8")
            if sidebar_input or resize_only:
                if sidebar_input:
                    from tests.arc_pointer_feedback import check
                    check(hwnd, proc.pid, output)
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                str(Path(__file__).with_name("arc_sidebar_input.ps1")),
                                str(proc.pid), str(output.resolve())], check=True, timeout=80, creationflags=subprocess.CREATE_NO_WINDOW)
        finally:
            for hwnd, title in windows(proc.pid):
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audio-today", action="store_true", help="Capture an actively playing Today tab with silent output")
    parser.add_argument("--sidebar-input", action="store_true", help="Verify footer tooltip and resize the twelve imported Favorites")
    parser.add_argument('--resize-only', action='store_true', help='Check sidebar resizing without hover checks')
    parser.add_argument('--pointer-only', action='store_true', help='Check hover targets independently of page capture')
    parser.add_argument('--private-capture', action='store_true',
                        help='Capture only on tests.private_desktop with in-process local networking')
    args = parser.parse_args()
    if args.private_capture and args.pointer_only:
        parser.error('--private-capture cannot be combined with --pointer-only')
    capture(args.executable.resolve(strict=True), args.output, args.audio_today,
            args.sidebar_input, args.pointer_only, args.private_capture, args.resize_only)
