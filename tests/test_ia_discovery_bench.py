"""Statistical and map controls for the optional Lua comparison.

The regular Python suite needs no Lua installation. The installed wheel
job runs the separate Lua semantic contract and API budget tests.
"""
import tempfile
import unittest
from pathlib import Path

from rift_taxi.ia.catalog import Catalog
from scripts.ia_field import bench_discovery as bench


class DiscoveryBenchTests(unittest.TestCase):
    def test_percentiles_use_nearest_rank_and_report_empty_distributions(self):
        result = bench.summary(range(1, 101))
        self.assertEqual(result, dict(n=100, p50=50, p95=95, p99=99, maximum=100))
        self.assertEqual(bench.summary([7]), dict(n=1, p50=7, p95=7, p99=7, maximum=7))
        self.assertEqual(bench.summary([]), {"n": 0})

    def test_lookup_needs_a_fresh_site_before_counting_agreement(self):
        with tempfile.TemporaryDirectory() as folder, Catalog(Path(folder)/"study.db") as db:
            hints = bench.reference(db, "none")()
            self.assertTrue(hints)  # deliberately outdated objective on an empty scene
            self.assertFalse(bench.agrees(hints, None))
            fresh = dict(template="t0000000000000001", x=25, y=10, z=0, reason="candidate")
            self.assertTrue(bench.agrees(hints, fresh))
            for changed in [dict(template=None), dict(template="other"), dict(y=45),
                            dict(reason="spelling"), dict(x=41)]:
                self.assertFalse(bench.agrees(hints, {**fresh, **changed}))
            self.assertFalse(bench.agrees([], fresh))
            self.assertFalse(bench.agrees(bench.reference(db, "far")(), {**fresh,
                                           "reason": "distant", "x": 180}))

    def test_missing_matches_are_not_zero_delay_or_excluded_from_attempt_count(self):
        self.assertEqual(bench.delays([{"first": 0, "arrival": 0}, {"arrival": 1},
                                       {"arrival": 1, "first": 3}]),
                         {"attempts": 3, "matched": 2, "seconds": [0, None, 2]})
