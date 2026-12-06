import unittest

from tools.arc_appearance import frame_intensity, frame_opacity
from tools.arc_transfer import appearance


class SpaceAppearanceTest(unittest.TestCase):
    def test_observed_light_frame_keeps_intensity_separate_from_source_alpha(self):
        fill = {"color": {"red": 0.14, "green": 0.23, "blue": 0.62, "alpha": 1},
                "modifiers": {"intensityFactor": 0.1, "overlay": "grain", "noiseFactor": 0},
                "translucencyStyle": "light"}
        theme = {"background": {"single": {"_0": {"style": {"color": {
            "_0": {"blendedSingleColor": {"_0": fill}}}}}}}}
        self.assertEqual(frame_opacity(theme), 100)
        self.assertEqual(frame_intensity(theme), 10)
        fill["translucencyStyle"] = "unknown"
        self.assertIsNone(frame_intensity(theme))

    def test_alpha_belongs_to_the_selected_color(self):
        theme = {"primaryColorPalette": {"shaded": {
            "red": 0.25, "green": 0.5, "blue": 0.75, "alpha": 0.47},
            "midTone": {"red": 1, "green": 0, "blue": 0, "alpha": 0.9}}}
        self.assertEqual(frame_opacity(theme), 47)
        for invalid in (None, True, "0.5", -1, 1.01, float("nan")):
            theme["primaryColorPalette"]["shaded"]["alpha"] = invalid
            self.assertIsNone(frame_opacity(theme))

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
