"""Use synthetic BGRA pixels to exercise the actual Windows sampler math.

Test on every OS without opening a desktop. No pictures or real game data.
"""
import unittest

from test_ia_link import cells, example
from rift_taxi.ia.link import Frame, InvalidFrame
from rift_taxi.ia.screen import Layout, decode_pixels


class ScreenTests(unittest.TestCase):
    def test_noninteger_ui_scale_and_negative_monitor_origin(self):
        for scale in (0.75, 1.0, 1.18, 1.5):
            with self.subTest(scale=scale):
                layout = Layout(-1950, 28, 1910, 1060, scale)
                left, top, width, height = layout.grid
                self.assertEqual(left, -1950 + round(393*scale))
                self.assertEqual(top, 28 + round(430*scale))
                # The game's software cursor extends below the bottom
                # controls. Allow its full tail before the first sample.
                self.assertGreater(top-layout.control(7)[1], 55*scale)
                pixels = bytearray([95] * (4 * width * height))
                for index, (r, g, b) in enumerate(cells(example())):
                    # Paint only the interior. Edge colors are ambiguous.
                    cx = round((index % 52 + .5)*10*scale)
                    cy = round((index // 52 + .5)*10*scale)
                    for y in range(cy-2, cy+3):
                        for x in range(cx-2, cx+3):
                            offset = 4*(y*width+x)
                            pixels[offset:offset+4] = bytes((b, g, r, 0))
                self.assertEqual(decode_pixels(layout, pixels), Frame.decode(example()))
                with self.assertRaises(InvalidFrame):
                    decode_pixels(layout, pixels[:-1])

    def test_controls_agree_with_actions_lua_and_never_land_on_link_switch(self):
        layout = Layout(12, 29, 1280, 720)
        expected = [(449, 325), (565, 325), (681, 325), (797, 325),
                    (885, 325), (507, 365), (671, 365), (759, 365), (521, 499), (781, 499)]
        for index, (x, y) in enumerate(expected, 1):
            self.assertEqual(layout.control(index), (x+12, y+29))
        for index in (-1, 0, 11, True):
            with self.assertRaises(ValueError):
                layout.control(index)

    def test_invalid_scale_or_offscreen_panel(self):
        for scale in (float("nan"), 0, -1, 3, float("inf")):
            with self.assertRaises(ValueError):
                Layout(0, 0, 1920, 1080, scale)
        with self.assertRaises(ValueError):
            Layout(0, 0, 800, 400)
