"""Offline exclusion diagnosis against fictional, source-pinned paths.

No real game, installed client, external services, or private map data is
required. A restoration candidate is a review result, not a movement permit.
"""
import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout, redirect_stderr

import test_world_route_graph as fixtures
from rift_taxi.contracts import TraceError
from rift_taxi.world_route_graph import main, plan_world_route, review_exclusions


class WorldExclusionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.WorldGraphTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.add("first", [[0,0,0],[4,1,0]])
        self.fixture.add("direct", [[4,1,0],[8,2,0]])
        self.fixture.add("side", [[4,1,0],[6,3,3],[8,2,0]])
        self.fixture.add("island", [[20,0,0],[24,0,0]])
        self.world = self.fixture.load("first")

    def test_distinguishes_topology_and_existing_route(self):
        # Even without exclusions, an island cannot be reached. No trial
        # removal may manufacture a connector or reverse an edge.
        r = review_exclusions(self.world, start="first:0", destination="island",
                              blocked_edges=["first:edge:0"])
        self.assertEqual(r["status"], "topology-disconnected")
        self.assertEqual(r["unfilteredStatus"], "no-route")
        self.assertEqual(r["checked"], [])
        self.assertFalse(r["allExclusionsChecked"])
        for start in ("first:0", "direct:1"):
            r = review_exclusions(self.world, start=start, destination="direct")
            self.assertEqual(r["status"], "route-already-available")
            self.assertEqual(r["checked"], [])
            self.assertIsNone(r["unfilteredStatus"])

    def test_ranked_removals_preserve_other_restrictions_and_source_pins(self):
        # Removing either exclusion restores a distinct route. Keep both
        # checks visible even when the caller requests only one candidate.
        blocked = ["side:edge:0", "direct:edge:0", "direct:edge:0"]
        original = blocked[:]
        args = dict(destination="direct", start_xyz=[0,0,0], blocked_edges=blocked)
        r = review_exclusions(self.world, **args, limit=1)
        self.assertEqual(r["status"], "single-removal-restores-route")
        self.assertEqual(r["current"]["status"], "no-route")
        self.assertEqual(r["unfilteredStatus"], "route-found")
        self.assertEqual(r["checkedCount"], 2)
        self.assertEqual(r["restoringRemovalCount"], 2)
        self.assertTrue(r["allExclusionsChecked"])
        self.assertEqual(len(r["alternatives"]), 1)
        best = r["alternatives"][0]
        self.assertEqual(best["removeExclusion"], "direct:edge:0")
        self.assertEqual(best["plan"], plan_world_route(
            self.world, destination="direct", start_xyz=[0,0,0],
            blocked_edges=["side:edge:0"]))
        self.assertEqual(blocked, original)
        self.assertEqual(r["graphSHA256"], self.world.graph.sha256)
        for key in ("exclusionsChanged", "physicalQualification",
                    "productionInputAuthorized", "gameInputSent"):
            self.assertIs(r[key], False)
        self.assertFalse(best["plan"]["physicalQualification"])
        self.assertEqual(r, review_exclusions(self.world, **args, limit=1))

    def test_multiple_removals_and_partial_coverage_are_not_overclaimed(self):
        # A two-stage disconnection requires more than one removal: the
        # shared entry plus both alternatives' exclusions cannot be fixed
        # by one trial. Compare an incomplete deterministic prefix too.
        blocked = ["first:edge:0", "direct:edge:0", "side:edge:0"]
        for maximum in (1, 3):
            r = review_exclusions(self.world, start="first:0", destination="direct",
                                  blocked_edges=blocked, max_checks=maximum)
            self.assertEqual(r["status"], "no-single-removal-in-checked-edges")
            self.assertEqual(r["checkedCount"], maximum)
            self.assertEqual(r["allExclusionsChecked"], maximum == 3)
            self.assertEqual(r["alternatives"], [])
            self.assertEqual(r["unfilteredStatus"], "route-found")

    def test_invalid_arguments_and_exclusive_cli_output(self):
        for kwargs in ({"max_checks": True}, {"max_checks": 65},
                       {"limit": 0}, {"limit": 11}, {"blocked_edges": ["bad"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(TraceError):
                review_exclusions(self.world, start="first:0",
                                  destination="direct", **kwargs)
        catalog = self.fixture.catalog
        output = self.fixture.root / "exclusions.json"
        args = [str(catalog), "--catalog-sha256",
                hashlib.sha256(catalog.read_bytes()).hexdigest(),
                "--anchor-route", "first", "review-exclusions",
                "--start", "first:0", "--destination", "direct",
                "--blocked-edge", "first:edge:0", "--out", str(output)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        original = output.read_bytes()
        r = json.loads(original)
        self.assertEqual(r["alternatives"][0]["removeExclusion"], "first:edge:0")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            main(args)
        self.assertEqual(err.exception.code, 2)
        self.assertEqual(output.read_bytes(), original)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(catalog), "--catalog-sha256",
                hashlib.sha256(catalog.read_bytes()).hexdigest(),
                "--anchor-route", "first", "review-exclusions",
                "--start", "first:0", "--destination", "island"]), 1)
