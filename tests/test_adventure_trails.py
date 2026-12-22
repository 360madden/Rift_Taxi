"""Offline adventure trail regressions. Run with unittest discovery.

Use an invented two-unit grid, imaginary zone IDs and synthetic obstacles.
Only the installed labels are reused. No private map files, actual quest
data, network or live controls are needed. Cache tests write to a temporary
directory and run the same Python follower used by the desktop prototype.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts import adventure_targets, adventure_trails as trails, link_targets
from scripts.adventure_search import APPROACH, Search


def landscape():
    """Three pins per zone, with the first zone on a level private fixture."""
    places = []
    for index, (zone, names) in enumerate(adventure_targets.areas().items()):
        for x, name in zip((30, 121, 216), names, strict=True):
            places.append(dict(zone=zone, name=name, kind="questhub", zoneId=f"zone-{index}",
                               x=x+256*index, z=64))
    return dict(mapId="telara-world", mapSha256="a"*64, adventureSha256="b"*64,
                alternatingTriangles=True, waterReviewY=820, places=places,
                terrain=[dict(xMin=0, zMin=0, step=2, cols=129, rows=65, heights=[830.]*(129*65))],
                features=[])


def barrier(x0, x1):
    return dict(kind="rock", name="Test rock", ymin=820, ymax=840,
                polygon=[[x0, 55], [x0, 73], [x1, 73], [x1, 55]])


class AdventureTrailTests(unittest.TestCase):
    def setUp(self):
        self.data = landscape()
        self.rows = self.data["places"][:3]

    def attempt(self, first=0, last=1):
        with redirect_stdout(StringIO()):
            return trails._attempt(self.data, RouteSurface(self.data), self.rows, first, last)

    def test_repeat_checks_an_authored_detour_and_explicit_refresh_replaces_it(self):
        # A successful search on this flat surface would remove the bend.
        # Keep the authored file byte-for-byte until an explicit refresh.
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            folder = Path(tmp)
            surface = RouteSurface(self.data)
            self.assertEqual(trails._write(self.data, surface, self.rows, folder), 2)
            file, = folder.glob("*.json")
            report = json.loads(file.read_bytes())
            report["checks"][0]["result"]["path"].insert(1, [70, 66])
            file.write_text(json.dumps(report), encoding="utf-8")
            original = file.read_bytes()
            with patch.object(trails, "_connection", side_effect=AssertionError):
                self.assertEqual(trails._write(
                    self.data, surface, self.rows, folder, footprints=True), 2)
            self.assertEqual(file.read_bytes(), original)
            self.assertEqual(trails._write(self.data, surface, self.rows, folder, refresh=True), 2)
            self.assertNotEqual(file.read_bytes(), original)
            # A stale binding must not skip the next search even when
            # the previously reported success still looks plausible.
            report["binding"] = "f"*64
            file.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(trails._write(self.data, surface, self.rows, folder), 2)
            self.assertNotEqual(json.loads(file.read_bytes())["binding"], "f"*64)

    def test_rock_bypass_rehearses_both_directions_and_preserves_off_grid_pin(self):
        self.data["features"].append(barrier(68, 78))
        check = self.attempt()
        self.assertEqual(check["result"]["offsets"], [0., 0.])
        self.assertGreater(len(check["result"]["path"]), 2)
        runs = check["trials"][-1]["runs"]
        self.assertEqual([r["direction"] for r in runs], ["outbound", "return"])
        self.assertNotEqual(runs[0]["planSha256"], runs[1]["planSha256"])
        self.assertTrue(all(r["accepted"] and r["seconds"] > 0 for r in runs))

    def test_blocked_pin_becomes_explicit_approach_without_connector(self):
        self.data["features"].append(barrier(27, 33))
        path = self.attempt()["result"]["path"]
        surface = RouteSurface(self.data)
        docs, _ = trails._check(self.data, surface, self.rows, 0, 1, path)
        self.assertEqual(len(docs), 2)
        for doc, index in zip(docs, (0, -1)):
            p = doc["points"][index]
            self.assertIn("approach", p["name"])
            self.assertEqual(p["xyz"][::2], list(path[0]))
            self.assertTrue(0 < math.dist(p["xyz"][::2], (30, 64)) <= APPROACH)
            self.assertIn(p["name"], doc["name"])
            self.assertTrue(doc["requiresFreshQualification"])
            self.assertFalse(doc["executionEligible"])
            self.assertTrue(all(q["action"] == "travel" for q in doc["points"]))

    def test_finer_sweeps_fit_beside_a_prop_but_cannot_cross_it(self):
        # A one-unit clearance disk overestimates the width of a step.
        # The smaller follower sweeps fit at Z=64 but still hit at Z=65.
        self.data["features"] = [dict(barrier(72, 74),
                                     polygon=[[72, 64.6], [72, 66], [74, 66], [74, 64.6]])]
        surface = RouteSurface(self.data)
        path = [(30, 64), (121, 64)]
        self.assertFalse(Search(surface).visible(*path))
        narrow = Search(surface, narrow=True)
        self.assertTrue(narrow.visible(*path))
        self.assertFalse(narrow.visible((30, 65), (121, 65)))
        docs, _ = trails._check(self.data, surface, self.rows, 0, 1, path)
        self.assertEqual(len(docs), 2)

    def test_hidden_rejoin_requires_visible_guides_and_new_rehearsals(self):
        # The ordinary follower can reach its destination by inserting
        # a bypass. It must not qualify the original straight line.
        self.data["features"] = [dict(barrier(72, 74),
                                     polygon=[[72, 64], [72, 65], [74, 65], [74, 64]])]
        surface = RouteSurface(self.data)
        original = [(30, 64), (121, 64)]
        docs, runs = trails._check(self.data, surface, self.rows, 0, 1, original)
        self.assertEqual(docs, [])
        self.assertIn("rejoin", runs[0])
        trials = []
        revised = trails._repair(self.data, surface, self.rows, 0, original, runs, trials)
        self.assertGreater(len(revised), 2)
        self.assertEqual([revised[0], revised[-1]], original)
        self.assertLessEqual(len(trials), 12)
        self.assertTrue(all(run["accepted"] for run in trials[-1]["runs"]))
        docs, runs = trails._check(self.data, surface, self.rows, 0, 1, revised)
        self.assertEqual(len(docs), 2)
        self.assertTrue(all("rejoin" not in run for run in runs))

    def test_water_separates_hubs_but_allows_independent_local_trail(self):
        # A bank-to-bank guide crosses the water guard even though both
        # pins are supported. No approach may move far enough to skip it.
        grid = self.data["terrain"][0]
        grid["heights"][38::129] = [820.]*65
        search = Search(RouteSurface(self.data))
        self.assertFalse(search.visible((30, 64), (121, 64)))
        self.assertEqual(search.find((30, 64), (121, 64)), [])
        local = self.attempt(0, 0)["result"]
        self.assertGreater(local["offsets"][1], APPROACH)
        self.assertTrue(all(x < 76 for x, z in local["path"]))
        docs = list(trails._documents(self.data, search.surface, self.rows, 0, 0, local["path"]))
        self.assertIn("trailhead", docs[0]["name"])
        self.assertNotIn(self.rows[1]["name"], docs[0]["name"])

    def test_remote_bank_is_named_separately_and_never_a_hub_connection(self):
        # The pin has no supported origin in its 24-unit approach area.
        # A trail on the distant bank must never suggest it reached the pin.
        grid = self.data["terrain"][0]
        for column in range(31):
            grid["heights"][column::129] = [820.]*65
        self.assertIsNone(self.attempt()["result"])
        local = self.attempt(0, 0)["result"]
        self.assertGreater(local["offsets"][0], APPROACH)
        outbound, reverse = trails._documents(
            self.data, RouteSurface(self.data), self.rows, 0, 0, local["path"])
        for doc in (outbound, reverse):
            self.assertIn("nearby trail", doc["name"])
            self.assertIn("away", doc["name"])
            self.assertGreater(min(p["xyz"][0] for p in doc["points"]), 60)

    def test_hillside_retry_checks_both_sides_of_a_lattice_edge(self):
        # A horizontal chord at Z=64 follows the flat seam. Immediately
        # north is a missing face, so do not use this longer shortcut on
        # the lateral-margin pass even though the centerline has support.
        self.data["terrain"][0]["invalidCells"] = [31*128+35]
        surface = RouteSurface(self.data)
        self.assertTrue(Search(surface).visible((30, 64), (121, 64)))
        self.assertFalse(Search(surface, hillside=True).visible((30, 64), (121, 64)))

    def test_overlapping_bank_search_keeps_progress_and_explicit_distance(self):
        # Wide candidate discs overlap. A path in that overlap needs
        # signed progress in the requested direction, not just length.
        grid = self.data["terrain"][0]
        for column in range(31):
            grid["heights"][column::129] = [820.]*65
        surface = RouteSurface(self.data)
        with redirect_stdout(StringIO()):
            attempt = trails._attempt(self.data, surface, self.rows, 0, 1, wide=True)
        path = attempt["result"]["path"]
        self.assertGreaterEqual(path[-1][0]-path[0][0], 24)
        self.assertGreater(attempt["result"]["offsets"][0], APPROACH)
        docs = list(trails._documents(self.data, surface, self.rows, 0, 1, path, wide=True))
        self.assertIn("nearby trail", docs[0]["name"])
        for invalid in ([[92, 54], [90, 89]], [[79, 67], [90, 89]]):
            with self.assertRaises(TraceError):
                list(trails._documents(self.data, surface, self.rows, 0, 1, invalid, wide=True))

    def test_city_marker_cannot_grant_access_to_portal_floor(self):
        city = [dict(row, name="Sanctum", zone="Sanctum", zoneId="city", kind=kind)
                for row, kind in zip(self.rows, ("questhub", "portal"))]
        self.data["places"].extend(city)
        primary = trails._binding(self.data, self.rows)
        with self.assertRaises(TraceError):
            trails._binding(self.data, city)
        self.data["regionSha256"] = "c"*64
        regional = trails._binding(self.data, city)
        self.data["regionSha256"] = "d"*64
        self.assertNotEqual(regional, trails._binding(self.data, city))
        self.assertEqual(primary, trails._binding(self.data, self.rows))
        surface = RouteSurface(self.data)
        for last in (0, 1):
            # Even a route pretending that the city portal is just a
            # second anonymous local trail endpoint must be refused.
            with self.assertRaises(TraceError):
                list(trails._documents(self.data, surface, city, 0, last, [(30, 64), (121, 64)]))

    def test_missing_cells_bad_grades_and_exhaustion_never_imply_a_route(self):
        grid = self.data["terrain"][0]
        grid["invalidCells"] = [32*128+36]
        search = Search(RouteSurface(self.data))
        self.assertFalse(search.visible((30, 64), (121, 64)))
        self.assertEqual(search.find((30, 64), (121, 64), limit=0), [])
        del grid["invalidCells"]
        grid["heights"][32*129+38] += 1.01
        self.assertFalse(Search(RouteSurface(self.data)).visible((30, 64), (121, 64)))

    def test_optional_footprint_rejects_offline_bank_edge_and_never_reuses_wrong_cache(self):
        # The ordinary centerline has complete support. Its north foot
        # touches a missing cell that the stricter ground check must catch.
        self.data["terrain"][0]["invalidCells"] = [31*128+35]
        surface = RouteSurface(self.data)
        plain = Search(surface)
        dry = Search(surface, footprints=True)
        self.assertIsNotNone(plain.point((71, 64)))
        self.assertIsNone(dry.point((71, 64)))
        self.assertFalse(dry.visible((30, 64), (121, 64)))
        with self.assertRaises(TraceError):
            Search(surface, footprints=True, shared=plain)
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            folder = Path(directory)
            trails._write(self.data, surface, self.rows, folder)
            ordinary = trails.plans(self.data, surface, folder=folder)
            self.assertEqual(len(ordinary), 4)
            # The editor now checks the width of actual motion even on
            # ordinary proposals. It therefore takes a visible detour.
            self.assertGreater(len(ordinary[0]["points"]), 2)
            self.assertTrue(any(p["xyz"][2] != 64 for p in ordinary[0]["points"]))
            checked = trails.plans(self.data, surface, folder=folder, footprints=True)
            self.assertEqual(checked, ordinary)
            with patch.object(surface, "validate_footprint", side_effect=TraceError("dry guard")):
                self.assertEqual(trails.plans(self.data, surface, folder=folder, footprints=True), [])
            self.assertEqual(len(trails.plans(self.data, surface, folder=folder)), 4)

    def test_footprint_checks_authored_chords_and_rehearsed_step_sizes(self):
        # A false result from either the long guide or short actual
        # steps must independently veto the complete reversible pair.
        surface = RouteSurface(self.data)
        for chord in (False, True):
            def veto(a, b):
                length = math.dist(a[::2], b[::2])
                if length > 0 and (length > .5) == chord:
                    raise TraceError("unsupported terrain edge")

            with patch.object(surface, "validate_footprint", side_effect=veto):
                docs, runs = trails._check(self.data, surface, self.rows, 0, 1,
                                           [(30, 64), (121, 64)], footprints=True)
            self.assertEqual(docs, [])
            self.assertIn("footprint", runs[0])
            self.assertFalse(runs[0]["accepted"])

    def test_reverse_cannot_inherit_forward_success(self):
        # The actual model reaches both endpoints. Remove only the return
        # release receipt: the editor must withhold the *pair*.
        original = trails.prototype_run.run

        def deny_reverse(raw, data, *, surface):
            result = original(raw, data, surface=surface)
            if json.loads(raw)["points"][0]["xyz"][0] == 121:
                result["model"]["releasedAtEnd"] = False
            return result

        with patch.object(trails.prototype_run, "run", side_effect=deny_reverse):
            docs, runs = trails._check(self.data, RouteSurface(self.data), self.rows, 0, 1,
                                       [(30, 64), (121, 64)])
        self.assertEqual(docs, [])
        self.assertEqual([r["accepted"] for r in runs], [True, False])

    def test_private_cache_rebinds_pins_and_replays_instead_of_trusting_results(self):
        self.data["features"].append(barrier(68, 78))
        surface = RouteSurface(self.data)
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            folder = Path(directory)
            self.assertEqual(trails.plans(self.data, surface, folder=folder), [])
            self.assertEqual(trails._write(self.data, surface, self.rows, folder), 2)
            plans = trails.plans(self.data, surface, folder=folder)
            self.assertEqual(len(plans), 4)
            plans[0]["points"][0]["name"] = "User edit"
            with patch.object(trails.prototype_run, "run", side_effect=AssertionError):
                refreshed = trails.plans(self.data, surface, folder=folder)
                self.assertEqual(refreshed[0]["points"][0]["name"], self.rows[0]["name"])
            file, = folder.glob("*.json")
            report = json.loads(file.read_bytes())
            # Keep the old success labels, but remove every rock detour.
            report["checks"][0]["result"]["path"] = [[30, 64], [121, 64]]
            file.write_text(json.dumps(report), encoding="utf-8")
            valid = trails.plans(self.data, surface, folder=folder)
            self.assertEqual(len(valid), 2)
            self.assertTrue(all(self.rows[0]["name"] not in doc["name"] for doc in valid))
            with patch.dict(self.data, adventureSha256="c"*64):
                self.assertEqual(trails.plans(self.data, RouteSurface(self.data), folder=folder), [])
            with patch.dict(self.rows[0], x=31):
                self.assertEqual(trails.plans(self.data, surface, folder=folder), [])
            file.write_text('{"bad":1,"bad":2}', encoding="utf-8")
            self.assertEqual(trails.plans(self.data, surface, folder=folder), [])

    def test_only_explicit_distinct_bank_alternatives_survive_replay(self):
        # Keep the original pair independent of a farther approach used
        # for another connected journey. Repeating or relabelling the
        # original geometry cannot create a second item.
        surface = RouteSurface(self.data)
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            folder = Path(tmp)
            trails._write(self.data, surface, self.rows, folder)
            file, = folder.glob("*.json")
            report = json.loads(file.read_bytes())
            extra = dict(alternate=True, result=dict(first=1, last=2, wide=True,
                                                      path=[[148, 64], [216, 64]]))
            report["checks"].append(extra)

            def replay():
                file.write_text(json.dumps(report), encoding="utf-8")
                return trails.plans(self.data, surface, folder=folder, footprints=True)

            checked = replay()
            self.assertEqual(len(checked), 6)
            self.assertEqual(checked[2]["points"][0]["name"], self.rows[1]["name"])
            self.assertIn("nearby trail (27.0 away)", checked[4]["name"])
            for flag in (False, 1):
                extra["alternate"] = flag
                self.assertEqual(replay(), [])
            extra.update(alternate=True, result=report["checks"][1]["result"])
            self.assertEqual(replay(), [])

    def test_ambiguous_identity_distant_approach_and_invalid_paths_are_refused(self):
        with patch.dict(self.rows[0], zoneId=self.data["places"][-1]["zoneId"]):
            with self.assertRaises(TraceError):
                trails._binding(self.data, self.rows)
        surface = RouteSurface(self.data)
        for start, stop, path in ((0, 2, [[30, 64], [216, 64]]),
                                  (0, 1, [[55, 64], [121, 64]]),
                                  (0, 1, [[30, 64], [True, 64], [121, 64]]),
                                  (0, 1, [[30, 64], [80, None], [121, 64]]),
                                  (0, 0, [[30, 64], [130, 64]])):
            with self.subTest(path=path), self.assertRaises(TraceError):
                list(trails._documents(self.data, surface, self.rows, start, stop, path))

    def test_new_survey_does_not_duplicate_old_pairs_or_use_unbound_routes(self):
        # The first two pins already have a trail. Extra tiles can help a
        # new search between them, but there is only one planner entry.
        zone = self.rows[0]["zone"]
        old_pair = [p["name"] for p in self.rows[:2]]
        self.data.update(linkSha256="e"*64, outlineSha256="d"*64)
        with patch.object(link_targets, "LINKS", {zone: old_pair[::-1]}):
            self.assertEqual(trails._additional(self.data), {})
        extra = dict(self.rows[2], name="New settlement", x=159)
        self.data["places"].append(extra)
        pins = {zone: (self.rows[2]["name"], extra["name"])}
        with (TemporaryDirectory() as directory, redirect_stdout(StringIO()),
              patch.object(link_targets, "LINKS", pins)):
            folder = Path(directory)
            surface = RouteSurface(self.data)
            rows = trails._additional(self.data)[zone]
            self.assertEqual(trails._write(self.data, surface, rows, folder, connections_only=True), 1)
            self.assertEqual(trails.plans(self.data, surface, folder=folder), [])
            pair = trails.connections(self.data, surface, folder=folder)
            self.assertEqual(len(pair), 2)
            self.assertEqual(pair[0]["points"][-1]["name"], extra["name"])
            self.assertEqual(pair[0]["points"][-1]["xyz"], pair[1]["points"][0]["xyz"])
            for key in ("linkSha256", "outlineSha256", "adventureSha256"):
                with patch.dict(self.data, {key: "f"*64}):
                    self.assertEqual(trails.connections(self.data, RouteSurface(self.data), folder=folder), [])
            with patch.dict(extra, kind="portal"):
                self.assertEqual(trails.connections(self.data, surface, folder=folder), [])
            with patch.dict(self.data, linkSha256=None):
                self.assertEqual(trails.connections(self.data, RouteSurface(self.data), folder=folder), [])

    def test_connecting_survey_rechecks_existing_geometry_against_new_objects(self):
        # Loading an older, independent survey must not reuse its success
        # when the new objects block one of the two legs.
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            folder = Path(directory)
            surface = RouteSurface(self.data)
            trails._write(self.data, surface, self.rows, folder)
            self.assertEqual(len(trails.plans(self.data, surface, folder=folder)), 4)
            self.data.update(linkSha256="e"*64, features=[barrier(68, 78)])
            new = trails.plans(self.data, RouteSurface(self.data), folder=folder)
            self.assertEqual(len(new), 2)
            self.assertTrue(all(self.rows[0]["name"] not in doc["name"] for doc in new))
