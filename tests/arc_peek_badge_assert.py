from PIL import Image
import sys

image = Image.open(sys.argv[1]).convert('RGB')
width, height = image.size
# The fixture has a red icon on its only pinned row in the upper sidebar.
region = image.crop((0, int(height * .025), int(width * .20), int(height * .18)))
red_pixels = sum(1 for red, green, blue in region.getdata()
                 if 185 <= red <= 245 and 20 <= green <= 75 and 40 <= blue <= 115)
expected = sys.argv[2]
assert (red_pixels >= 50) == (expected == 'present'), (
    f'Peek badge expected {expected}; found {red_pixels} red pixels')
print(f'PASS Peek badge {expected} ({red_pixels} red pixels)')
