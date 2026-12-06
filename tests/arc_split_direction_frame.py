"""Capture and measure the two colored pages in the native split fixture."""
import ctypes
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops
from tests.arc_visual_smoke import print_window, visible_window, windows

pid, direction, output = int(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))


def bounds(image, color):
    # Exact flat page colors make the pane boundaries independent of theme.
    difference = ImageChops.difference(image, Image.new('RGB', image.size, color))
    mask = difference.convert('L').point(lambda value: 255 if value == 0 else 0)
    return mask.getbbox()


for _ in range(30):
    for handle, title in windows(pid):
        if not title.endswith(" - Browsr"):
            continue
        frame = visible_window(handle) or print_window(handle)
        original, added = bounds(frame, (48, 120, 136)), bounds(frame, (181, 121, 75))
        if not original or not added:
            continue
        if min(original[2] - original[0], added[2] - added[0]) < 100:
            continue
        frame.save(output)
        if direction == 'Boundary':
            print(original[2] - 1, added[0])
            sys.exit(0)
        center = lambda box: ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        old, new = center(original), center(added)
        correct = {'Right': new[0] > old[0] + 100, 'Left': new[0] < old[0] - 100,
                   'Top': new[1] < old[1] - 100, 'Bottom': new[1] > old[1] + 100}[direction]
        print(f'{direction}: original={old}, added={new}')
        if not correct:
            raise AssertionError('The new pane is not on the requested side')
        sys.exit(0)
    time.sleep(.3)
raise RuntimeError('Both colored pages did not render in one native window')
