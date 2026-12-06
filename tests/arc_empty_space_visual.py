"""Capture the populated, unselected Space and viewport on an isolated Windows desktop."""
import argparse
import base64
import ctypes
from contextlib import contextmanager
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
import threading
import time
import winreg
import traceback
from urllib.request import urlopen

from PIL import Image, ImageChops

from tests.arc_visual_smoke import make_profile, print_window, windows
from tests.timed_archive_smoke import launched, wait_for


class ScrollableSite(BaseHTTPRequestHandler):
    def do_GET(self):
        page = b"<!doctype html><title>Scroll fixture</title><style>html{background:#18263a}body{height:300vh}</style>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args):
        pass


@contextmanager
def scrollable_server():
    with ThreadingHTTPServer(("127.0.0.1", 0), ScrollableSite) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def require_fixture_desktop():
    user32 = ctypes.windll.user32
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    desktop = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    if not user32.GetUserObjectInformationW(wintypes.HANDLE(desktop), 2, name,
                                             ctypes.sizeof(name), ctypes.byref(needed)):
        raise ctypes.WinError()
    if not name.value.startswith("BrowsrFixture"):
        raise ValueError("Run on the isolated BrowsrFixture desktop")


def command(target, method, params=None):
    script = """
    const [endpoint, method, params] = process.argv.slice(1);
    const ws = new WebSocket(endpoint);
    ws.onopen = () => ws.send(JSON.stringify({id:1,method,params:JSON.parse(params)}));
    ws.onmessage = ({data}) => {
      const reply = JSON.parse(data);
      if (reply.id !== 1) return;
      if (reply.error) { console.error(reply.error); process.exitCode = 1; }
      else console.log(JSON.stringify(reply.result));
      ws.close();
    };
    """
    return json.loads(subprocess.check_output(
        ["node", "-e", script, target["webSocketDebuggerUrl"], method, json.dumps(params or {})],
        timeout=12, text=True))


def relative_luminance(rgb):
    def linear(component):
        channel = component / 255
        return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
    return sum(weight * linear(channel) for weight, channel in zip((.2126, .7152, .0722), rgb))


def capture_maximized_states(hwnd, evidence, prefix):
    user32 = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    user32.ShowWindow(handle, 3)  # SW_MAXIMIZE
    wait_for(lambda: user32.IsZoomed(handle))
    native = wintypes.RECT()
    if not user32.GetWindowRect(handle, ctypes.byref(native)):
        raise ctypes.WinError()
    visible = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 9, ctypes.byref(visible), ctypes.sizeof(visible)):
        visible = native
    states = {}
    for name in ("anchored", "folded", "reanchored"):
        time.sleep(.65)
        rows = json.loads(subprocess.check_output(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(Path(__file__).with_name("read_blank_space_controls.ps1")), str(hwnd)],
            text=True, timeout=30))
        doc = max((row for row in rows if row["kind"] == "ControlType.Document"),
                  key=lambda row: row["width"] * row["height"])
        x, y = round(doc["left"]-visible.left), round(doc["top"]-visible.top)
        width, height = visible.right-visible.left, visible.bottom-visible.top
        state = {"width_px":width, "height_px":height, "dpi":user32.GetDpiForWindow(handle),
                 "viewport_insets_px":[x, y, width-x-round(doc["width"]), height-y-round(doc["height"])]}
        state["controls_px"] = {row["name"]:[round(row["left"]-visible.left), round(row["top"]-visible.top),
                                             round(row["width"]), round(row["height"])] for row in rows
                                if row["top"] < visible.top + 75 and row["kind"] != "ControlType.Document"}
        states[name] = state
        frame = print_window(hwnd).crop((visible.left-native.left, visible.top-native.top,
                                         visible.right-native.left, visible.bottom-native.top))
        frame.save(evidence / f"{prefix}-maximized-{name}.png")
        (evidence / f"{prefix}-maximized-states.json").write_text(json.dumps(states, indent=2), encoding="utf-8")
        if name == "reanchored":
            break
        toggle = next(row for row in rows if "Ctrl+S" in row["name"] and "tabs" in row["name"].lower())
        point = wintypes.POINT(round(toggle["left"]+toggle["width"]/2),round(toggle["top"]+toggle["height"]/2))
        if not user32.ScreenToClient(handle, ctypes.byref(point)):
            raise ctypes.WinError()
        coords = (point.y << 16) | (point.x & 0xffff)
        for message, buttons in ((0x0201, 1), (0x0202, 0)):
            if not user32.PostMessageW(handle, message, buttons, coords):
                raise ctypes.WinError()
    assert states["anchored"]["viewport_insets_px"] == states["reanchored"]["viewport_insets_px"], states
    assert states["anchored"]["viewport_insets_px"][0] - states["folded"]["viewport_insets_px"][0] > 150, states


def capture(executable, evidence):
    require_fixture_desktop()
    evidence.mkdir(parents=True, exist_ok=True)
    surface = "chrome://new-tab-page/browsr-empty.html"
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    with scrollable_server() as server, tempfile.TemporaryDirectory() as tmp:
        profile = make_profile(Path(tmp), server.server_port, empty_space=True)
        with launched(executable, profile, importing=True, extra_args=[
                "--force-renderer-accessibility", "--enable-features=NetworkServiceInProcess2"]) as pages:
            wait_for(lambda: surface in pages())
            port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
            def targets():
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=4) as res:
                    return json.load(res)
            target = next(t for t in targets() if t["url"] == surface)
            wait_for(lambda: (profile / "Browsr import result.txt").read_text(encoding="utf-8")
                     .startswith("Opened the expected number"))
            def workspace_window():
                for hwnd, title in windows(pages.browser_pid):
                    if "Browsr" not in title:
                        continue
                    handle = wintypes.HWND(hwnd)
                    name = ctypes.create_unicode_buffer(64)
                    user32.GetClassNameW(handle, name, len(name))
                    if name.value == "Chrome_WidgetWin_1" and user32.IsWindow(handle):
                        return hwnd
                return None
            hwnd = wait_for(workspace_window)
            handle = wintypes.HWND(hwnd)
            capture_maximized_states(hwnd, evidence, "empty")
            user32.ShowWindow(handle, 9)
            user32.SetWindowPos(handle, None, 8, 8, 1920, 1080, 0x14)
            subprocess.run(["node", str(Path(__file__).with_name("arc_empty_space_page.mjs")),
                            target["webSocketDebuggerUrl"]], check=True, timeout=15)
            time.sleep(1)
            resting = print_window(hwnd)
            resting.save(evidence / "unselected-window.png")
            # Sample unobstructed titlebar pixels on either side of the address.
            def titlebar_samples(image):
                y = round(image.height * .012)
                return [image.getpixel((round(image.width * x), y))[:3]
                        for x in (.14, .40, .69, .93)]

            blank_bar = titlebar_samples(resting)
            assert all(blank_bar[2][i] - blank_bar[0][i] >= 35 for i in range(3)), (
                "The light Space gradient does not reach the native titlebar", blank_bar)
            assert all(blank_bar[3][i] - blank_bar[0][i] >= 24 for i in range(3)), (
                "The gradients under the toolbar and Windows caption controls are disconnected", blank_bar)
            controls = json.loads(subprocess.check_output(["powershell", "-NoProfile", "-ExecutionPolicy",
                "Bypass", "-File", str(Path(__file__).with_name("read_blank_space_controls.ps1")),
                str(hwnd)], text=True, timeout=30))
            (evidence / "controls.json").write_text(json.dumps(controls,indent=2), encoding="utf-8")
            # WM_MOUSEMOVE targets the synthetic HWND even when its desktop is hidden.
            new_tab = next(c for c in controls if "New Tab" in c["name"] and c["left"] < 230)
            point = wintypes.POINT(round(new_tab["left"] + new_tab["width"]/2),
                                  round(new_tab["top"] + new_tab["height"]/2))
            if not user32.ScreenToClient(handle, ctypes.byref(point)):
                raise ctypes.WinError()
            user32.PostMessageW(handle, 0x0200, 0, (point.y << 16) | (point.x & 0xffff))
            time.sleep(.4)
            pointer_image = print_window(hwnd)
            pointer_changed = ImageChops.difference(resting, pointer_image).getbbox() is not None
            if pointer_changed:
                pointer_image.save(evidence / "new-tab-pointer.png")
            controls_by_name = {c["name"]: c for c in controls}
            assert not controls_by_name["Site controls"]["enabled"]
            for name in ("Back", "Forward", "Reload", "Open tab in split view"):
                assert not controls_by_name[name]["enabled"], name
            assert not any(c["enabled"] for c in controls if c["name"].replace("&","") == "Copy URL")
            field = controls_by_name["Address and search bar"]
            assert field["help"] == "Search or Enter URL..."
            dpi = user32.GetDpiForWindow(handle)
            scale = dpi / 96
            assert field["height"] > 22 * scale, field
            rect = wintypes.RECT()
            if not user32.GetWindowRect(handle, ctypes.byref(rect)):
                raise ctypes.WinError()
            caption_contrast = {}
            for label in ("Minimize", "Maximize", "Close"):
                button = controls_by_name[label]
                assert button["enabled"]
                x = round(button["left"] + button["width"] / 2 - rect.left)
                y = round(button["top"] + button["height"] / 2 - rect.top)
                pixels = resting.crop((x - 13, y - 13, x + 14, y + 14)).convert("RGB")
                values = sorted(relative_luminance(pixels.getpixel((px, py)))
                                for py in range(pixels.height) for px in range(pixels.width))
                caption_contrast[label] = (values[-3] + .05) / (median(values) + .05)
                assert caption_contrast[label] >= 3, (label, caption_contrast[label])
            field_center = field["left"] + field["width"] / 2
            offset = (field_center - (rect.left + rect.right) / 2) / scale
            assert abs(offset - 38) < 6, (offset, field)
            assert "All Bookmarks" not in controls_by_name
            # Focus uses the same New Tab highlight path and works on a desktop
            # that does not own the system cursor.
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(Path(__file__).with_name("read_blank_space_controls.ps1")), str(hwnd),
                "-FocusNewTab"], check=True, timeout=30, stdout=subprocess.DEVNULL)
            time.sleep(.4)
            focus_image = print_window(hwnd)
            focus_image.save(evidence / "new-tab-focus.png")
            row_box = tuple(round(v) for v in (new_tab["left"] - rect.left,
                new_tab["top"] - rect.top, new_tab["left"] - rect.left + new_tab["width"],
                new_tab["top"] - rect.top + new_tab["height"]))
            assert ImageChops.difference(resting.crop(row_box), focus_image.crop(row_box)).getbbox()

            # Unlike pointer-hover synthesis, button messages reliably target
            # Views on a separate desktop without moving the system cursor.
            point = wintypes.POINT(round(field["left"] + field["width"]/2),
                                  round(field["top"] + field["height"]/2))
            if not user32.ScreenToClient(handle, ctypes.byref(point)):
                raise ctypes.WinError()
            where = (point.y << 16) | (point.x & 0xffff)
            user32.PostMessageW(handle, 0x0201, 1, where)  # WM_LBUTTONDOWN
            user32.PostMessageW(handle, 0x0202, 0, where)  # WM_LBUTTONUP
            def palette_controls():
                rows = json.loads(subprocess.check_output(["powershell","-NoProfile",
                    "-ExecutionPolicy","Bypass","-File",str(Path(__file__).with_name(
                        "read_blank_space_controls.ps1")),str(hwnd)],text=True,timeout=15))
                return rows if any(row["name"] == "Command bar" for row in rows) else None
            palette = wait_for(palette_controls, 8)
            assert any("Home" in row["name"] for row in palette), palette
            print_window(hwnd).save(evidence / "empty-address-command-bar.png")
            user32.PostMessageW(handle, 0x0100, 0x1b, 0)  # WM_KEYDOWN Escape
            user32.PostMessageW(handle, 0x0101, 0x1b, 0)
            shot = command(target, "Page.captureScreenshot", {"format":"png"})
            pane = Image.open(io.BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
            pane.save(evidence / "unselected-pane.png")
            colors = pane.resize((12, 8)).getcolors(96)
            assert len(colors) > 8, "The renderer painted a flat empty pane"
            site = next(t for t in targets() if t["url"].startswith("http://127.0.0.1:"))
            with urlopen(f"http://127.0.0.1:{port}/json/activate/{site['id']}", timeout=4) as res:
                res.read()
            def scrollable_dimensions():
                # Activation precedes the first commit for a lazily restored tab.
                values = command(site, "Runtime.evaluate", {"expression":
                    "({title:document.title,width:innerWidth,documentWidth:document.documentElement.clientWidth,"
                    "height:innerHeight,contentHeight:document.documentElement.scrollHeight})",
                    "returnByValue":True})["result"]["value"]
                if values["title"] == "Scroll fixture" and values["contentHeight"] > values["height"]:
                    return values
            dims = wait_for(scrollable_dimensions, 25)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Accessibility") as key:
                try:
                    dynamic = bool(winreg.QueryValueEx(key, "DynamicScrollbars")[0])
                except FileNotFoundError:
                    dynamic = True
            assert (dims["documentWidth"] == dims["width"]) == dynamic
            time.sleep(1)
            active_frame = print_window(hwnd)
            active_frame.save(evidence / "scrollable-window.png")
            page_bar = titlebar_samples(active_frame)
            assert max(abs(page_bar[2][i] - page_bar[0][i]) for i in range(3)) < 8, (
                "The empty Space gradient remains behind an ordinary page", page_bar)
            page_controls = json.loads(subprocess.check_output([
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                str(Path(__file__).with_name("read_blank_space_controls.ps1")), str(hwnd)
            ], text=True, timeout=30))
            assert any(row["name"] == "Reload" and row["enabled"] for row in page_controls), (
                "Reload remains disabled after switching from an unselected Space to a web page")
            (evidence / "measurements.json").write_text(json.dumps({"emptyColors":len(colors),
                "scrollbarGutter":dims["width"]-dims["documentWidth"],
                "fieldCenterOffsetDip":offset, "fieldHeightDip":field["height"] / scale,
                "dpi":dpi, "blankTitlebarRgb":blank_bar, "pageTitlebarRgb":page_bar,
                "captionContrast":caption_contrast,
                "privatePointerChangedPixels":pointer_changed, **dims},indent=2))
            capture_maximized_states(hwnd, evidence, "page")
            print("PASS native populated empty Space and scrollable page capture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        capture(args.executable.resolve(), evidence)
    except Exception:
        (evidence / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
