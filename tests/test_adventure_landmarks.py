"""Exercise offline landmark proposals against synthetic rows and terrain.

Run with unittest discovery. No map extract, game or external service is
required. Both accepted directions use the actual desktop model.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts import adventure_landmarks as landmarks, adventure_trails, landmark_targets


class LandmarkTests(unittest.TestCase):
    def setUp(self):
        self.hub = dict(zone="Valley", zoneId="V", name="Camp", x=20, z=64, kind="questhub")
        self.marker = dict(self.hub, kind="other", x=120, name="View")
        self.data = dict(mapId="telara-world", mapSha256="a"*64, adventureSha256="b"*64,
                         landmarkSha256="c"*64, landmarkOutlineSha256="d"*64, waterReviewY=820,
                         places=[self.hub, self.marker], alternatingTriangles=True, features=[],
                         terrain=[dict(xMin=0, zMin=0, step=2, cols=129, rows=65,
                                       heights=[830.]*(129*65))])
        targets = patch.object(landmark_targets, "LANDMARKS", (("Valley", "Camp", "View", (0, 0)),))
        targets.start()
        self.addCleanup(targets.stop)
        private = TemporaryDirectory()
        self.folder = Path(private.name)
        self.addCleanup(private.cleanup)

    def _generate(self):
        surface = RouteSurface(self.data)
        pair, = landmarks._pairs(self.data)
        with redirect_stdout(StringIO()):
            self.assertEqual(landmarks._write(self.data, surface, pair, self.folder), 1)
        return surface, pair

    def test_exact_exterior_pair_is_rehearsed_and_reversible(self):
        surface, pair = self._generate()
        outward, reverse = landmarks.plans(self.data, surface, folder=self.folder)
        self.assertEqual(outward["name"], "Camp to View exterior")
        self.assertEqual(reverse["name"], "View exterior to Camp")
        self.assertEqual([p["xyz"] for p in outward["points"]],
                         [p["xyz"] for p in reverse["points"][::-1]])
        self.assertFalse(outward["executionEligible"])
        self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder, footprints=False), [])
        with patch.object(landmarks, "_search", side_effect=AssertionError), redirect_stdout(StringIO()):
            self.assertEqual(landmarks._write(self.data, surface, pair, self.folder), 1)
        with self.assertRaises(TraceError):
            list(adventure_trails._documents(self.data, surface, pair, 0, 1, [(20, 64), (120, 64)]))

    def test_duplicate_names_remain_distinct_and_same_tile_ambiguity_blocks_replay(self):
        # Only the first of these two same-named markers lies on our
        # synthetic grid. It still needs a position label in both plans.
        other = dict(self.marker, x=320)
        self.data["places"].append(other)
        surface, _ = self._generate()
        docs = landmarks.plans(self.data, surface, folder=self.folder)
        self.assertEqual(len(docs), 2)
        for doc in docs:
            self.assertIn("View (120, 64) exterior", doc["name"])
        other["x"] = 150
        self.assertEqual(landmarks.plans(self.data, RouteSurface(self.data), folder=self.folder), [])

    def test_no_dry_marker_in_range_cannot_be_replaced_by_a_distant_bank(self):
        # The hub and a dry shore are present, but all vertices within
        # the marker's approach distance are below the water review level.
        heights = self.data["terrain"][0]["heights"]
        for col in range(46, 75):
            heights[col::129] = [812.]*65
        surface = RouteSurface(self.data)
        pair, = landmarks._pairs(self.data)
        with redirect_stdout(StringIO()):
            self.assertEqual(landmarks._write(self.data, surface, pair, self.folder), 0)
        self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])

    def test_a_local_trail_cannot_imply_a_connection_or_a_distant_marker(self):
        surface = RouteSurface(self.data)
        rows = self.hub, self.marker
        docs, _ = landmarks._check(self.data, surface, rows, 1, [(100,64), (160,64)])
        self.assertEqual(len(docs), 2)
        for doc in docs:
            self.assertIn("View exterior approach (20.0 away)", doc["name"])
            self.assertIn("trailhead", doc["name"])
            self.assertNotIn("Camp", doc["name"])
        for origin, path in ((1, [(95,64), (160,64)]), (0, [(20,64), (95,64)]),
                             (True, [(100,64), (160,64)])):
            with self.assertRaises(TraceError):
                landmarks._check(self.data, surface, rows, origin, path)

    def test_wrong_portal_coordinate_role_or_origin_cannot_be_reused(self):
        surface, pair = self._generate()
        with patch.dict(self.marker, kind="portal"):
            self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])
        with patch.dict(self.marker, x=130):
            self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])
        self.data["places"].append(dict(self.marker, kind="portal"))
        self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])
        self.data["places"].pop()
        file = self.folder / (landmarks._key(self.data, pair)+".json")
        report = json.loads(file.read_bytes())
        report["result"]["origin"] = 1
        file.write_text(json.dumps(report), encoding="utf-8")
        self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])

    def test_missing_current_model_layer_or_one_rejected_step_blocks_both(self):
        surface, _ = self._generate()
        original = adventure_trails.prototype_run.run

        def without_outline(*args, **kwargs):
            result = original(*args, **kwargs)
            result["model"].pop("landmarkOutlineSha256")
            return result

        with patch.object(adventure_trails.prototype_run, "run", side_effect=without_outline):
            self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])
        with patch.object(surface, "validate_footprint", side_effect=TraceError("unsafe bank")):
            self.assertEqual(landmarks.plans(self.data, surface, folder=self.folder), [])
        with patch.dict(self.data, landmarkSha256="f"*64):
            self.assertEqual(landmarks.plans(self.data, RouteSurface(self.data), folder=self.folder), [])
