"""Statistical and map controls for the optional Lua comparison.

The regular Python suite needs no Lua installation. The installed wheel
job runs the separate Lua semantic contract and API budget tests.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rift_taxi.ia.catalog import Catalog
from scripts.ia_field import bench_discovery as bench, bench_map


class DiscoveryBenchTests(unittest.TestCase):
    def test_clocked_pairs_keep_both_schedules_and_alternate_build_order(self):
        calls = []

        def model(vm, fixture, folder, case, mode, position, options, seconds, timing):
            self.assertEqual((case, mode, seconds), ("sparse", 8, 60))
            self.assertEqual(options, dict(areas=2, sites=8, moving=True, clocked=True))
            calls.append((folder, position))
            delay = int(folder == "new")
            timing["bulk"].append(6 + delay)
            return dict(modelSamples=5, mapSamples=5, historySamples=5, lists=1,
                        pairs=0, overflows=0, first=delay/60, deferred=delay), {"retained": 0}

        with patch.object(bench_map, "trial", side_effect=model):
            data = bench_map.compare_clocked(None, "old", "new", cases=("sparse",))
        self.assertEqual(calls, [("old", .25), ("new", .25), ("new", .5),
                                 ("old", .5), ("old", .95), ("new", .95)])
        self.assertEqual(data["paired"], 3)
        self.assertEqual(data["timings"]["candidate"]["bulk"]["p95"], 7)
        self.assertEqual(data["perCase"]["sparse"]["baseline"]["bulk"]["n"], 3)
        self.assertEqual(data["details"][1]["baseline"]["first"], 0)
        self.assertEqual(data["details"][1]["candidate"]["deferred"], 1)

    def test_clocked_comparison_rejects_lost_matches_and_incomplete_map_work(self):
        good = dict(modelSamples=5, mapSamples=5, historySamples=5, lists=1, first=.1,
                    distant=.2, pairs=1, overflows=0, deferred=1)
        for key in ("first", "distant", "pairs", "historySamples", "deferred"):
            candidate = good.copy()
            del candidate[key]
            with self.subTest(key=key), patch.object(bench_map, "trial", side_effect=[
                (good, {}), (candidate, {})
            ]), self.assertRaises(ValueError):
                bench_map.compare_clocked(None, "old", "new", cases=("sparse",))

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
