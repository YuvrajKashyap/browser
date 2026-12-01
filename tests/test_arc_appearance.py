import unittest

from tools.arc_transfer import appearance


class SpaceAppearanceTest(unittest.TestCase):
    def test_window_background_precedes_the_accent(self):
        look = {"style": {"color": {"_0": {"blendedSingleColor": {
            "_0": {"color": {"red": 0.125, "green": 0.5, "blue": 0.25}}
        }}}}}
        theme = {"background": {"single": {"_0": look}},
                 "primaryColorPalette": {"midTone": {"red": 1, "green": 0, "blue": 0}}}
        self.assertEqual(appearance({"appearance": {"windowTheme": theme}})[1] & 0xffffff,
                         0x208040)

    def test_malformed_background_falls_back_to_accent(self):
        theme = {"background": {"single": [1]}, "primaryColorPalette": {"midTone": {
            "red": 0, "green": 0, "blue": 1}}}
        self.assertEqual(appearance({"appearance": {"windowTheme": theme}})[1] & 0xffffff,
                         0x0000ff)
