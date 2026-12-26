"""Offline extension checks using synthetic places and a level terrain fixture.

Run under unittest discovery. No private source data or game access. Real
surface and follower checks remain active for both directions of every trip.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.route_surface import RouteSurface
from scripts import adventure_hubs as hubs
from scripts import island_targets, passage_targets


class AdventureHubTests(unittest.TestCase):
    def setUp(self):
        # Only the first marker belongs to the earlier example list.
        # The far marker's neighborhood has no surveyed connection.
        self.rows = [dict(zone="Meadow", zoneId="A", name=name, x=x, z=64, kind="questhub")
                     for name, x in (("Prior", 20), ("West", 120), ("East", 185), ("Hill", 550))]
        self.data = dict(mapId="telara-world", mapSha256="a"*64, adventureSha256="b"*64,
                         hubSha256="c"*64, alternatingTriangles=True, waterReviewY=820,
                         places=self.rows, features=[],
                         terrain=[dict(xMin=x, zMin=0, step=2, cols=129, rows=65,
                                       heights=[830.]*(129*65)) for x in (0, 512)])
        previous = patch.object(hubs.trails, "_targets", return_value={"Meadow": self.rows[:1]})
        previous.start()
        self.addCleanup(previous.stop)
        temp = TemporaryDirectory()
        self.folder = Path(temp.name)
        self.addCleanup(temp.cleanup)

    def generate(self):
        surface = RouteSurface(self.data)
        rows, pending = hubs._groups(self.data)["Meadow"]
        self.assertEqual(pending, [1, 2, 3])
        with redirect_stdout(StringIO()):
            count = hubs._write(self.data, surface, rows, pending, self.folder)
        return count, surface

    def test_short_connection_plus_local_trail_are_replayed_before_use(self):
        count, surface = self.generate()
        self.assertEqual(count, 3)
        docs = hubs.plans(self.data, surface, folder=self.folder)
        self.assertEqual(len(docs), 4)
        self.assertEqual(docs[0]["name"], "West to East")
        self.assertEqual(docs[1]["name"], "East to West")
        self.assertEqual(docs[2]["name"], "Hill to Hill trailhead")
        for a, b in zip(docs[::2], docs[1::2]):
            self.assertFalse(a["executionEligible"])
            self.assertEqual([p["xyz"] for p in a["points"]], [p["xyz"] for p in reversed(b["points"])])
        docs[0]["points"][0]["name"] = "Changed after loading"
        with patch.object(hubs.trails.prototype_run, "run", side_effect=AssertionError):
            again = hubs.plans(self.data, surface, folder=self.folder)
            self.assertEqual(again[0]["points"][0]["name"], "West")

    def test_sites_outside_supported_ground_do_not_receive_fictitious_trails(self):
        self.data["terrain"].pop()
        count, surface = self.generate()
        self.assertEqual(count, 2)
        docs = hubs.plans(self.data, surface, folder=self.folder)
        self.assertEqual([d["name"] for d in docs], ["West to East", "East to West"])

    def test_repeat_retains_only_areas_covered_by_passing_replays(self):
        self.generate()
        # Remove the isolated hill without touching either old endpoint.
        # Partial success protects the original file. The returned coverage
        # still counts only currently supported pins, including on memo hits.
        file, = self.folder.glob("*.json")
        original = file.read_bytes()
        self.data["terrain"].pop()
        surface = RouteSurface(self.data)
        rows, pending = hubs._groups(self.data)["Meadow"]
        with redirect_stdout(StringIO()):
            with patch.object(hubs, "_try", side_effect=AssertionError):
                for _ in range(2):
                    self.assertEqual(hubs._write(self.data, surface, rows, pending, self.folder), 2)
            self.assertEqual(file.read_bytes(), original)
            self.assertEqual(hubs._write(self.data, surface, rows, pending, self.folder, refresh=True), 2)
        self.assertNotEqual(file.read_bytes(), original)

    def test_passage_rechecks_both_directions_and_refresh_is_explicit(self):
        self.data.update(passageSha256="d"*64)
        pair = self.rows[1:3]
        surface = RouteSurface(self.data)
        with redirect_stdout(StringIO()):
            self.assertEqual(hubs._write_passage(self.data, surface, pair, self.folder), 1)
            file, = self.folder.glob("*.json")
            original = file.read_bytes()
            with patch.object(hubs, "_try", side_effect=AssertionError):
                self.assertEqual(hubs._write_passage(
                    self.data, surface, pair, self.folder, footprints=True), 1)
            self.assertEqual(file.read_bytes(), original)
            with patch.object(hubs, "_try", return_value=(None, "no lattice connection")):
                self.assertEqual(hubs._write_passage(
                    self.data, surface, pair, self.folder, refresh=True), 0)
            # A previous failure may be retried without forcing refresh.
            self.assertEqual(hubs._write_passage(self.data, surface, pair, self.folder), 1)

    def test_island_has_independent_receipt_and_always_checks_footprint(self):
        pair = self.rows[1:3]
        prior = self.rows[:2]
        self.data.update(passageSha256="d"*64, islandSha256="e"*64)
        surface = RouteSurface(self.data)
        with patch.object(island_targets, "pairs", return_value=[pair]), \
                patch.object(passage_targets, "pairs", return_value=[prior]), \
                redirect_stdout(StringIO()):
            self.assertEqual(hubs._write_passage(self.data, surface, prior, self.folder), 1)
            self.assertEqual(hubs._write_passage(self.data, surface, pair, self.folder, island=True), 1)
            key = hubs._key(self.data, pair, [0], passage=True, island=True)
            file = self.folder / (key+".json")
            report = json.loads(file.read_bytes())
            self.assertEqual(report["islandSha256"], self.data["islandSha256"])
            self.assertNotIn("passageSha256", report)
            docs = hubs.passages(self.data, surface, folder=self.folder)
            self.assertEqual([d["name"] for d in docs[::2]], ["Prior to West", "West to East"])
            with patch.object(hubs, "_try", side_effect=AssertionError):
                self.assertEqual(hubs._write_passage(self.data, surface, pair, self.folder, island=True), 1)
            changed = RouteSurface(self.data)
            with patch.object(changed, "validate_footprint", side_effect=hubs.TraceError("possible-water")):
                self.assertEqual(hubs.passages(self.data, changed, folder=self.folder), docs[:2])
            with patch.dict(self.data, islandSha256="f"*64):
                self.assertEqual(hubs.passages(self.data, RouteSurface(self.data), folder=self.folder), docs[:2])
            with patch.object(island_targets, "pairs", side_effect=ValueError("invalid island")):
                self.assertEqual(hubs.passages(self.data, surface, folder=self.folder), docs[:2])
            report.pop("islandSha256")
            file.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(hubs.passages(self.data, surface, folder=self.folder), docs[:2])

    def test_island_replay_requires_bound_atlas_outline_and_bridge(self):
        pair = self.rows[1:3]
        self.data.update(islandSha256="d"*64, islandOutlineSha256="e"*64, obsidianSha256="f"*64)
        with patch.object(island_targets, "pairs", return_value=[pair]), redirect_stdout(StringIO()):
            self.assertEqual(hubs._write_passage(
                self.data, RouteSurface(self.data), pair, self.folder, island=True), 1)
            original = hubs.trails.prototype_run.run

            for layer in ("islandSha256", "islandOutlineSha256", "obsidianSha256"):
                def unbound(*args, **kwargs):
                    receipt = original(*args, **kwargs)
                    receipt["model"].pop(layer, None)
                    return receipt

                with self.subTest(layer=layer), patch.object(hubs.trails.prototype_run, "run", side_effect=unbound):
                    self.assertEqual(hubs.passages(self.data, RouteSurface(self.data), folder=self.folder), [])

    def test_source_changes_and_forged_pairs_cannot_reuse_old_checks(self):
        _, surface = self.generate()
        for key, value in (("hubSha256", None), ("hubSha256", "d"*64), ("mapSha256", "e"*64)):
            with patch.dict(self.data, {key: value}):
                self.assertEqual(hubs.plans(self.data, RouteSurface(self.data), folder=self.folder), [])
        with patch.dict(self.rows[1], x=121):
            self.assertEqual(hubs.plans(self.data, surface, folder=self.folder), [])
        with patch.dict(self.rows[1], kind="portal"):
            self.assertEqual(hubs.plans(self.data, surface, folder=self.folder), [])
        file, = self.folder.glob("*.json")
        for origin, goal in ((0, 0), (1, 3), (1, -1), (True, 2)):
            report = json.loads(file.read_bytes())
            report["proposals"][0].update(origin=origin, goal=goal)
            file.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(hubs.plans(self.data, surface, folder=self.folder), [])

    def test_survey_receipt_cannot_lose_an_outline_or_use_a_different_layer(self):
        self.data["hubOutlineSha256"] = "d"*64
        _, surface = self.generate()
        original = hubs.trails.prototype_run.run

        def unbound(*args, **kwargs):
            receipt = original(*args, **kwargs)
            receipt["model"].pop("hubOutlineSha256", None)
            return receipt

        with patch.object(hubs.trails.prototype_run, "run", side_effect=unbound):
            self.assertEqual(hubs.plans(self.data, surface, folder=self.folder), [])

    def test_world_passage_uses_two_original_zones_and_continuous_ground(self):
        self.rows[2].update(zone="Valley", zoneId="B")
        self.data.update(passageSha256="d"*64, passageOutlineSha256="f"*64)
        surface = RouteSurface(self.data)
        request = (("Meadow", "West"), ("Valley", "East"))
        with patch.object(passage_targets, "PASSAGES", (request,)), redirect_stdout(StringIO()):
            pair, = hubs._passage_pairs(self.data)
            self.assertEqual(hubs._write_passage(self.data, surface, pair, self.folder, footprints=True), 1)
            outward, back = hubs.passages(self.data, surface, folder=self.folder, footprints=True)
            self.assertEqual((outward["zone"], back["zone"]), ("Meadow → Valley", "Valley → Meadow"))
            self.assertEqual(outward["points"][-1]["xyz"], back["points"][0]["xyz"])
            for doc in (outward, back):
                self.assertTrue(all(p["action"] == "travel" for p in doc["points"]))
                self.assertFalse(doc["executionEligible"])
            with patch.dict(self.data, passageSha256="e"*64):
                self.assertEqual(hubs.passages(self.data, RouteSurface(self.data), folder=self.folder), [])
            with patch.dict(self.rows[2], kind="portal"):
                self.assertEqual(hubs.passages(self.data, surface, folder=self.folder), [])
        with patch.object(passage_targets, "PASSAGES", (request, request[::-1])):
            self.assertEqual(hubs.passages(self.data, surface, folder=self.folder), [])
