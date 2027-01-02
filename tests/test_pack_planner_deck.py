"""Synthetic XZ deck strips only. No local archives are required."""
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import pack_planner_deck as deck


# A central ridge with a face on either side, plus a separate upper surface.
STRIP = b"""v 0 1 -4
v 2 2 -4
v 0 2.123456789 0
v 2 3 0
v 0 1 4
v 2 2 4
v 0 9 5
v 0 9 6
v 2 9 5
f 1 3 2
f 3 4 2
f 3 5 4
f 5 6 4
f 7 8 9
"""
SELECTED = [0, 1, 2, 3]


class DeckTests(unittest.TestCase):
    def test_raw_y_and_winding_retained_without_upper_surface_or_offsets(self):
        triangles, center = deck.surface(STRIP, SELECTED, 0)
        self.assertEqual(center, [(0, 2.123456789, 0), (2, 3, 0)])
        self.assertEqual(triangles[1], [*center, (2, 2, -4)])
        self.assertEqual(len(triangles), 4)
        self.assertEqual(max(p[1] for t in triangles for p in t), 3)

    def test_missing_or_extra_faces_including_changed_order_are_refused(self):
        for selection in ([0, 1, 2], [0, 1, 2, 3, 4], [0, 2, 1, 3], [0, 1, 1, 3]):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                deck.surface(STRIP, selection, 0)

    def test_one_sided_centerline_reversed_face_or_invalid_index_are_refused(self):
        for face in (b"f 3 5 6", b"f 3 2 4", b"f 3 4 0", b"f 3 4 10"):
            with self.subTest(face=face), self.assertRaises(ValueError):
                deck.surface(STRIP.replace(b"f 3 4 2", face), SELECTED, 0)

    def test_pin_and_output_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            index = root / "watch-source-geometry-restored-20261128-r1" / "index.json"
            index.parent.mkdir()
            index.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                deck.pack(root, root)
            out = root / "deck.json"
            out.write_bytes(b"original")
            with (patch.object(deck, "OUTPUT", out), patch.object(deck, "pack") as pack,
                  patch("sys.argv", ["pack", "world", "patch"]),
                  patch("sys.stderr", StringIO()), self.assertRaises(SystemExit)):
                deck.main()
            pack.assert_not_called()
            self.assertEqual(out.read_bytes(), b"original")
