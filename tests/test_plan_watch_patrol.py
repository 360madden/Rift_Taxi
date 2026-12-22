"""Exercise the offline patrol builder on temporary synthetic terrain."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_plan import load_plan
from rift_taxi.route_surface import RouteSurface
from scripts import plan_watch_patrol as patrol


class PatrolTests(unittest.TestCase):
    def setUp(self):
        # A shallow, uniform ramp in an invented coordinate system. Only this
        # temporary source is approved for the editor's triangle interpolation.
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.grid = dict(xMin=0, zMin=0, step=2, cols=20, rows=10,
                         heights=[1+.1*i for _ in range(10) for i in range(20)])
        raw = json.dumps(dict(schema="taxi.planner-geometry/1",
                              terrain=[self.grid], features=[])).encode()
        self.layer = self.root / "geometry-extended.json"
        self.layer.write_bytes(raw)
        self.enterContext(patch("rift_taxi.route_editor._TRIANGLE_PACKS",
                                {hashlib.sha256(raw).hexdigest()}))
        self.enterContext(patch.multiple(patrol, START=(24, 8), TURN=(4, 8), END=(32, 8),
                                         FIGHTS={(4, 8): "Practice"}, ATTACKS=(1., 5.)))

    def test_rehearses_fight_and_two_surprises_preserving_height_and_edits(self):
        result = patrol.build(self.root)
        self.assertEqual(result["recoveries"], 3)
        self.assertFalse(result["executionEligible"])
        for path in ("planned", "simulated"):
            self.assertGreater(result[path]["distance"], 48)
            self.assertAlmostEqual(result[path]["maxGrade"], .05)
        target = Path(result["path"])
        plan = load_plan(target)
        self.assertIs(plan["requiresFreshQualification"], True)
        self.assertIs(plan["executionEligible"], False)
        self.assertEqual([p["name"] for p in plan["points"] if p["action"] == "fight"], ["Practice"])
        for p in plan["points"]:
            x, y, _ = p["xyz"]
            self.assertAlmostEqual(y, 1+.05*x)
        self.assertEqual(patrol.build(self.root), result)
        target.write_bytes(b"saved edit")
        with self.assertRaisesRegex(ValueError, "preserving"):
            patrol.build(self.root)
        self.assertEqual(target.read_bytes(), b"saved edit")

    def test_unverified_or_incomplete_rehearsal_creates_nothing(self):
        with patch.object(patrol, "ATTACKS", (100.,)):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                patrol.build(self.root)
        self.layer.write_bytes(self.layer.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "verified"):
            patrol.build(self.root)
        self.assertFalse(list(self.root.glob("*.route.json")))

    def test_search_detours_around_obstacles_and_rejects_corner_cut(self):
        boxes = list(patrol._boxes([dict(polygon=[[13, 7], [15, 8], [13, 9]])]))
        grades = patrol._walkable(self.grid, boxes)
        self.assertNotIn((14, 8), grades)
        path = patrol._path(grades, patrol.START, patrol.TURN)
        self.assertTrue(any(abs(z-8) >= 4 for x, z in path))
        with self.assertRaisesRegex(ValueError, "no connected"):
            patrol._path({(0, 0): 0., (2, 2): 0.}, (0, 0), (2, 2))

    def test_whole_chord_is_checked_even_with_clear_endpoints(self):
        surface = RouteSurface(dict(terrain=[self.grid]))
        chord = [(2, 1.1, 8), (18, 1.9, 8)]
        with self.assertRaisesRegex(ValueError, "projected"):
            patrol._audit(surface, [(7.2, 7, 7.3, 9)], chord)
        with self.assertRaisesRegex(ValueError, "west of the bridge"):
            patrol._audit(surface, [], [(32, 2.6, 8), (32.2, 2.61, 8)])
        self.grid["invalidCells"] = [19*4+3]
        self.assertNotIn((6, 8), patrol._walkable(self.grid, []))
        with self.assertRaises(TraceError):
            patrol._audit(RouteSurface(dict(terrain=[self.grid])), [], chord)

    def test_alternating_diagonals_and_interior_peak(self):
        # Same four heights, different diagonals. The steepest triangle on
        # the right joins both rising edges of its crest.
        grid = dict(xMin=0, zMin=0, step=2, cols=3, rows=2, heights=[0, 0, 0, 0, .6, 0])
        grades = patrol._walkable(grid, [])
        self.assertAlmostEqual(grades[0, 0], .3)
        grid["heights"] = [0, 0, 0, 0, 0, .6]
        self.assertNotIn((4, 0), patrol._walkable(grid, []))
        grid["heights"] = [0, 2, 0, 0, 2, 0]
        with self.assertRaisesRegex(ValueError, "grade"):
            patrol._audit(RouteSurface(dict(terrain=[grid])), [], [(0, 0, 1), (4, 0, 1)])


if __name__ == "__main__":
    unittest.main()
