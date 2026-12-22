"""Synthetic survey selection. No game, maps or generated outputs required."""
import unittest
from unittest.mock import patch

from scripts import adventure_targets as targets


class AdventureTargetsTests(unittest.TestCase):
    def setUp(self):
        self.pins = [dict(zone="One", name=n, kind="questhub", x=x, z=z)
                     for n, x, z in (("A", 255, 52), ("B", 755, 52), ("C", 800, 100))]
        self.other = [dict(p, kind="portal") for p in self.pins]

    def test_shared_replay_table_has_unique_quest_hubs(self):
        selected = targets.areas()
        self.assertIn("Freemarch", selected)
        self.assertIn("Ember Isle", selected)
        self.assertTrue(all(len(set(row)) == 3 for row in selected.values()))

    @patch.object(targets, "areas", return_value={"One":["A","B","C"]})
    def test_hubs_first_then_missing_ground_without_reordering_input(self, _):
        rows = self.other + self.pins[::-1]
        self.assertEqual(targets.hubs(rows), {"One": self.pins})
        self.assertEqual(targets.tiles(rows), [(0,0), (512,0), (768,0), (256,0)])
        self.assertEqual(rows, self.other + self.pins[::-1])

    @patch.object(targets, "areas", return_value={"One":["A","B","C"]})
    def test_near_boundary_includes_an_extra_tile_and_diagonal_skips_distant_corners(self, _):
        self.pins[0].update(z=246)
        self.assertNotIn((0,256), targets.tiles(self.pins, 0))
        self.assertIn((0,256), targets.tiles(self.pins, 24))
        self.pins[0].update(x=50, z=50)
        self.pins[1].update(x=510, z=510)
        self.pins[2].update(x=950, z=950)
        cells = targets.tiles(self.pins)
        self.assertIn((512,256), cells)
        self.assertNotIn((768,0), cells)
        self.assertEqual(len(cells), len(set(cells)))

    @patch.object(targets, "areas", return_value={"One":["A","B","C"]})
    def test_reject_ambiguous_pins_invalid_world_and_excessive_surveys(self, _):
        for extra in ([], [dict(self.pins[0],approximate=True)],
                      [self.pins[0]]*2, [dict(self.pins[0],x=True)],
                      [dict(self.pins[0],z=float("nan"))], [dict(self.pins[0],x=5000)]):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                targets.tiles(extra + self.pins[1:] + self.other)
        for bad in (-1, 257, True, 2.5):
            with self.assertRaises(ValueError):
                targets.tiles(self.pins, bad)
