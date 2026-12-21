"""Portable tests of the offline Watch package, with no private archive files.

Only the two trust-root constants are replaced for the invented course. Its
elevation bumps distinguish a surveyed centerline from endpoint interpolation.
No sibling code, asset, native reader or physical sender is used.
"""
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi import watch_guide as watch
from rift_taxi.contracts import TraceError


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def model_root(stages):
    return sha(canonical([sha(canonical(row["terrain"])).upper() for row in stages]))


class WatchGuideTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.base = Path(sandbox.name)
        self.path = self.base / "guide.json"
        self.stages = []
        for n, stage in enumerate(i for i in range(1, 41) if i not in (3, 7, 11, 16)):
            start = [n * 2, n, 4]
            crest = [n * 2 + 1, n + 1.25, 4]
            end = [n * 2 + 2, n + 1, 4]
            model = {
                "origin": start, "goalXYZ": end, "centerlineXYZ": [start, crest, end, crest, start],
                "envelopeXZ": [[n * 2 - 1.75, 3], [n * 2 - 1.75, 5],
                               [n * 2 + 3.75, 3], [n * 2 + 3.75, 5]],
                "lateral": 1.0, "radial": .01, "yError": .020327, "marginRequired": .30,
                "minimumObstacleXZ": .40 if n == 6 else .55,
                "modeledFloorLowerBound": .03 if n == 10 else .04,
                "maxDiskHeightChange": .005 if n == 14 else .003,
                "STOP": True, "simulationOnly": True, "executionEligible": False,
                "references": [{"path": r"Z:\absent\terrain.json", "sha256": "f" * 64}],
            }
            raw = canonical({"terrain": model})
            model["references"][0]["path"] = "terrain.json"
            self.stages.append(dict(stage=stage, sourceSha256=sha(raw), terrain=model))
            file = self.base / f"simulated-{stage:02d}" / "start.json"
            file.parent.mkdir()
            file.write_bytes(raw)

        # Derive independent archive pins before mutating individual fixtures.
        self.enterContext(patch.object(watch, "_SOURCE_ROOT", sha(canonical(
            [s["sourceSha256"] for s in self.stages]))))
        self.enterContext(patch.object(watch, "_MODEL_ROOT", model_root(self.stages)))
        self.package = dict(watch._HEADER, stages=self.stages)

    def load(self, raw=None, pin=None):
        if raw is None:
            raw = canonical(self.package)
        self.path.write_bytes(raw)
        return watch.load_watch_guide(self.path, expected_sha256=sha(raw) if pin is None else pin)

    def test_deterministic_pack_and_detached_load_keep_terrain_and_limits(self):
        # All inputs are disposable. The loader must need only the Taxi bytes,
        # never an original start file or a path embedded in a model.
        data = watch.pack_watch_guide(self.base)
        self.assertEqual(data, canonical(self.package))
        self.assertNotIn(b"absent", data)
        for file in self.base.glob("simulated-*/start.json"):
            file.unlink()
        guide = self.load(data, sha(data).upper())
        self.assertEqual(guide.sha256, sha(data))
        self.assertEqual(guide.points, tuple((2 * i, i, 4) for i in range(37)))
        self.assertEqual(guide.profile[::2], guide.points)
        self.assertEqual(guide.profile[1::2], tuple((2 * i + 1, i + 1.25, 4) for i in range(36)))
        self.assertEqual(guide.half_width, 1.)
        self.assertEqual((guide.minimum_obstacle_xz, guide.modeled_floor_lower_bound,
                          guide.max_disk_height_change), (.40, .03, .005))
        self.assertEqual((guide.radial, guide.margin_required, guide.y_error), (.01, .30, .020327))
        self.assertEqual((guide.build, guide.zone_candidate), (1182, "z0000000CB7B53FD7"))
        self.assertTrue(guide.offline_only)
        self.assertFalse(guide.execution_eligible or guide.includes_bridge or guide.world_collision_verified)
        self.assertEqual(guide.source_sha256[-1], self.stages[-1]["sourceSha256"])
        self.assertEqual(guide.model_sha256[0], sha(canonical(self.stages[0]["terrain"])).upper())
        with self.assertRaises(FrozenInstanceError):
            guide.points = ()

    def test_archive_change_rejected_even_if_only_whitespace(self):
        file = self.base / "simulated-40" / "start.json"
        file.write_bytes(file.read_bytes() + b" ")
        with self.assertRaisesRegex(TraceError, "source files"):
            watch.pack_watch_guide(self.base)

    def test_repinned_package_cannot_change_scope_or_append_a_bridge(self):
        for key, value in (("build", 1183), ("buildSha256", "0" * 64), ("zoneCandidate", "unknown"),
                           ("simulationOnly", 1), ("includesBridge", True), ("pinRevision", "0" * 40),
                           ("source", "another"), ("stages", self.stages + [self.stages[-1]]),
                           ("stages", self.stages[:-1]), ("stages", self.stages[::-1])):
            with self.subTest(key=key), self.assertRaises(TraceError):
                self.load(canonical(dict(self.package, **{key: value})))

    def test_repinned_model_change_including_only_height_is_rejected(self):
        for key, value in (("lateral", 2.), ("minimumObstacleXZ", 4.), ("STOP", False),
                           ("executionEligible", True), ("centerlineXYZ", [[0, 0, 0]])):
            with self.subTest(key=key), self.assertRaisesRegex(TraceError, "terrain"):
                with patch.dict(self.stages[1]["terrain"], {key: value}):
                    self.load()
        self.stages[2]["terrain"]["centerlineXYZ"][1][1] += .0001
        with self.assertRaisesRegex(TraceError, "terrain"):
            self.load()
        self.stages[0]["sourceSha256"] = "0" * 64
        with self.assertRaisesRegex(TraceError, "provenance"):
            self.load()

    def test_future_model_pins_still_require_a_symmetric_contiguous_profile(self):
        # Even an independently reviewed revision must join at the same Y.
        model = self.stages[1]["terrain"]
        model["origin"][1] += 1
        with patch.object(watch, "_MODEL_ROOT", model_root(self.stages)):
            with self.assertRaisesRegex(TraceError, "profile"):
                self.load()
        model["origin"][1] -= 1
        model["centerlineXYZ"][-2] = [3, 1, 4]
        with patch.object(watch, "_MODEL_ROOT", model_root(self.stages)):
            with self.assertRaisesRegex(TraceError, "profile"):
                self.load()

    def test_exact_file_pin_and_bounded_strict_input(self):
        raw = canonical(self.package)
        with self.assertRaisesRegex(TraceError, "SHA-256"):
            self.load(raw + b" ", sha(raw))
        for data in (b'{"build":1182,' + raw[1:], b'{"stages":[NaN]}', b" " * (512 * 1024 + 1)):
            with self.assertRaises(TraceError):
                self.load(data)

    def test_strip_union_and_stop_plane_reserve_survive_stationary_holds(self):
        guide = self.load()
        # Cross all 36 rectangles in one segment, including stationary holds.
        path = [(0, 0, 4), (0, 0, 4), [71.99, 36, 4], [71.99, 36, 4]]
        self.assertTrue(watch.verify_coverage(guide, iter(path)))
        for p in ((72, 36, 4), (71.991, 36, 4), (72.5, 36, 4), (2, 1, 4.991), (-1.741, 0, 4)):
            with self.subTest(xyz=p):
                self.assertFalse(watch.verify_coverage(guide, [path[0], p, path[0]]))

    def test_two_rotated_strips_overlap_but_do_not_cover_a_corner_cut(self):
        # An isolated L rotated 45 degrees. The straight shortcut exits the
        # concave corner, although both ends lie well within a source strip.
        def rotate(x, z):
            return [x - z - 20, x + z - 20]

        def pose(x, z):
            a, b = rotate(x, z)
            return a, 0., b

        self.stages[0]["terrain"]["envelopeXZ"] = [rotate(x, z) for x in (0, 6) for z in (0, 2)]
        self.stages[1]["terrain"]["envelopeXZ"] = [rotate(x, z) for z in (0, 6) for x in (4, 6)]
        with patch.object(watch, "_MODEL_ROOT", model_root(self.stages)):
            guide = self.load()
        a, b = pose(1, 1), pose(5, 5)
        self.assertTrue(watch.verify_coverage(guide, [a, pose(5, 1), b]))
        self.assertTrue(watch.verify_coverage(guide, [pose(3.5, 1), pose(5, 2.5)]))
        self.assertFalse(watch.verify_coverage(guide, [a, b]))

    def test_coverage_requires_nonempty_finite_xyz_including_a_single_point(self):
        guide = self.load()
        self.assertTrue(watch.verify_coverage(guide, [guide.points[0]]))
        for positions in ([], None, [[1, 4]], [[1, float("nan"), 4]], [[False, 1, 4]], [[1, 0, 6]]):
            with self.subTest(positions=positions):
                self.assertFalse(watch.verify_coverage(guide, positions))
