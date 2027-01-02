"""Offline map selection from actual journal syntax and synthetic render cells."""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest

from rift_taxi.ia import journal, locations, map_profile
from rift_taxi.ia.catalog import Note, Origin
from rift_taxi.ia.discovery import Stage
from rift_taxi.ia.sight import Cell, Scene
from test_ia_locations import ROW, with_points
from test_ia_research import AREA1, AREA2, SURVEY, Z, Q


def mapped():
    fields = ('areaChoice=2,areaCount=2,areaEdge=0,areaGround="inside",areas={'+AREA1+','+AREA2+'},'
              'areaLead={x=8,z=21,source="map"},')
    return ROW.replace("marker=", fields+"marker=")


def reference(point, **kw):
    key = dict(zone=Z, quest=Q, slot="ridge", label="Kill guards 2/8", total=8)
    key.update(kw)
    return Note(Stage(**key), Origin("map", "1185", "a"*64, "private study"),
                "objective", point, "Guard")


class BuilderTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)/"saved.txt"

    def collect(self, text, notes=(), layers=None):
        from scripts.ia_field.map_build import build
        self.path.write_text(text, encoding="utf8")
        return build([self.path, self.path], notes=notes, layers=layers)

    def test_inert_history_keeps_geometry_and_advice_separate_from_evidence(self):
        doc = journal.literal(with_points(mapped()).encode())
        point = next(locations.changes(doc, "a"*64))[-1]
        self.assertEqual(point["map"]["areas"], [[400, None, 500, 20], [10, 5, 20, 60]])
        self.assertEqual(point["map"]["lead"], {"source": "map", "xyz": [8, None, 21]})
        self.assertEqual((point["map"]["choice"], point["map"]["edge"]), (2, 0))
        self.assertIsNone(point["unit"])
        for bad in ("areaChoice=1", "areaCount=5", "areaGround=4", "areaEdge=9",
                    'source="player"', "x=800,z=21", 'source="journal"'):
            old = {"areaChoice": "areaChoice=2", "areaCount": "areaCount=2",
                   "areaGround": 'areaGround="inside"', "areaEdge": "areaEdge=0",
                   "x": "x=8,z=21", "source": 'source="map"'}[bad.split("=")[0]]
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                corrupt = journal.literal(with_points(mapped().replace(old, bad)).encode())
                list(locations.changes(corrupt, "b"*64))

    def test_advice_and_feet_never_learn_themselves_as_unit_sightings(self):
        data = self.collect(with_points(mapped()))
        area = data["stages"][0]["areas"]
        self.assertEqual(len(area), 2)
        self.assertFalse(any(a["leads"] for a in area))
        self.assertNotIn("secretID", json.dumps(data))
        self.assertTrue(map_profile.compile_profile(json.dumps(data).encode()))

    def test_departure_removes_remote_offer_geometry_only_at_the_reviewed_site(self):
        # One stage can show the very same highlight on both sides of
        # travel. Preserve actual observations even in the departure zone.
        from scripts.ia_field.map_build import build
        from test_ia_research import CHANGE
        other = "z0000000000000033"
        remote = CHANGE.replace(AREA2, AREA1).replace("hits=9", "hits=0")
        home = dict(zone=Z, point=[4, 0, 12])
        self.path.write_text(with_points(remote, remote.replace(Z, other)), encoding="utf8")
        unfiltered = build([self.path])
        self.assertEqual(len(unfiltered["stages"]), 2)
        data = build([self.path], departures=[home])
        self.assertEqual([s["stage"]["zone"] for s in data["stages"]], [other])
        self.assertEqual(data["departures"], [home])
        self.assertTrue(map_profile.compile_profile(json.dumps(data).encode()))
        # A genuine local circle and another view of the distant area
        # from outside the hub must both survive, in the original zone.
        outside = remote.replace("at=20,x=4", "at=21,x=100")
        self.path.write_text(with_points(remote, outside, CHANGE.replace("at=20", "at=22")), encoding="utf8")
        stage, = build([self.path], departures=[home])["stages"]
        self.assertEqual(stage["stage"]["zone"], Z)
        self.assertEqual(len(stage["areas"]), 2)
        second = dict(zone=Z, point=[100, 0, 12])
        only, = build([self.path], departures=[home, second])["stages"]
        self.assertEqual([a["marker"] for a in only["areas"]], [[10, 5, 20, 60]])

    def test_departure_requires_actual_observer_and_zero_hits(self):
        from scripts.ia_field.map_build import build, _remote_offer
        from test_ia_research import CHANGE
        home = dict(zone=Z, point=[4, 0, 12])
        for x in (True, "4", None, float("nan")):
            self.assertFalse(_remote_offer([(Z, home["point"])], Z, [x, 0, 12], [[400, 0, 500, 20]]))
        older = CHANGE.replace(AREA2, AREA1).replace("hits=9,objectiveHits=0,", "")
        self.path.write_text(with_points(older, CHANGE.replace("at=20", "at=22")), encoding="utf8")
        stage, = build([self.path], departures=[home])["stages"]
        self.assertEqual(len(stage["areas"]), 2)

    def test_mixed_precise_point_is_not_the_chosen_search_circle(self):
        row = mapped().replace("marker=", 'marker={x=3,y=0,z=14},areaMarker=')
        point = next(locations.changes(journal.literal(with_points(row).encode()), "d"*64))[-1]
        self.assertEqual(point["marker"], [3, 0, 14, None])
        self.assertEqual(point["map"]["marker"], [10, 5, 20, 60])
        self.assertEqual(len(self.collect(with_points(row))["stages"][0]["areas"]), 2)

    def test_nonselected_circle_repeated_in_another_zone_is_also_flagged(self):
        from unittest.mock import patch
        from test_console import invoke
        other = ROW.replace(AREA2, AREA1).replace(Z, "z1111111111111111")
        self.path.write_text(with_points(mapped(), other), encoding="utf8")
        with patch("rift_taxi.ia.installation.run_directory", return_value=self.path.parent/"ia-runs"):
            code, out, err = invoke("ia", "research", "--journal", str(self.path), "--stage", "1", "--json")
            second = invoke("ia", "research", "--stage", "2", "--json")[1]
        self.assertEqual((code, err), (0, ""), out)
        for page in (out, second):
            alert, = json.loads(page)["stage"]["sharedMarkers"]
            self.assertEqual(alert["marker"], [400, None, 500, 20])

    def test_map_step_in_existing_cli_and_private_stage_report(self):
        from unittest.mock import patch
        from test_console import invoke
        self.path.write_text(with_points(mapped()), encoding="utf8")
        view = self.path.with_suffix(".html")
        with patch("rift_taxi.ia.installation.run_directory", return_value=self.path.parent/"ia-runs"):
            code, out, err = invoke("ia", "research", "--journal", str(self.path), "--stage", "1",
                                    "--report", str(view))
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("Area 2/2", out)
        self.assertIn("Historical map", out)
        self.assertIn("8, None, 21", out)
        raw = view.read_text(encoding="utf8")
        data = json.loads(raw.split('<script id="evidence" type="application/json">')[1].split("</script>")[0])
        point, = data["stages"][0]["points"]
        self.assertEqual(point["map"]["ground"], "inside")
        self.assertEqual(len(point["map"]["areas"]), 2)
        self.assertIsNone(point["unit"])
        self.assertNotIn("secretID", raw)

    def test_positioned_distant_match_has_its_own_circle_and_checked_distance(self):
        import math
        distance = math.dist((4, 0, 12), (401, 5, 501))
        text = mapped().replace("marker=", 'areaSight={x=401,y=5,z=501,name="Guard",area=1,distance='
                                +str(distance)+'},marker=')
        doc = journal.literal(with_points(text).encode())
        point = next(locations.changes(doc, "a"*64))[-1]
        self.assertIsNone(point["unit"])
        self.assertEqual(point["map"]["sighting"]["area"], 1)
        self.assertEqual(point["map"]["sighting"]["xyz"], [401, 5, 501])
        built = self.collect(with_points(text))
        leads = [v for a in built["stages"][0]["areas"] for v in a["leads"]]
        self.assertEqual([v["point"] for v in leads], [[401,5,501]])
        for bad in (text.replace(str(distance), "42"), text.replace("area=1", "area=2"),
                    text.replace("x=401", "x=500")):
            with self.assertRaises(ValueError):
                self.collect(with_points(bad))

    def test_real_unit_role_and_multiple_highlights_and_repeated_saves(self):
        agent = 'unit={x=401,y=9,z=502,role="objective"},'
        text = mapped().replace("marker=", agent+"marker=")
        data = self.collect(with_points(text, text))
        areas = {a["marker"][0]:a["leads"] for a in data["stages"][0]["areas"]}
        self.assertEqual(len(areas[400]), 1)
        self.assertEqual(areas[400][0]["point"], [401, 9, 502])
        self.assertEqual(areas[400][0]["origin"]["source"], "journal")
        self.assertEqual(areas[10], [])
        for bad in (text.replace('role="objective"', 'role="attacker"'),
                    text.replace('reason="objective"', 'reason="assist"')):
            self.assertFalse(any(a["leads"] for a in self.collect(with_points(bad))["stages"][0]["areas"]))

    def test_match_full_keys_and_intersect_each_area_without_reusing_unzoned_names(self):
        notes = [reference((400, None, 499)), reference((10, None, 20)),
                 reference((9, 7, 16), slot="1"), reference((10, 7, 15), quest="q1111111111111111"),
                 reference((1, None, -99)), reference((12, 7, 17), total=9),
                 reference((13, 7, 17), zone="z1111111111111111")]
        d = self.collect(SURVEY, notes)
        stage = next(s for s in d["stages"] if s["stage"]["slot"]=="ridge" and s["stage"]["zone"]==Z)
        sites = {tuple(a["marker"]): [v["point"] for v in a["leads"]] for a in stage["areas"]}
        self.assertEqual(sites[400, None, 500, 20], [[400, None, 499]])
        self.assertEqual(sites[10, 5, 20, 60], [[10, None, 20]])
        self.assertEqual(d, self.collect(SURVEY, list(reversed(notes))))
        self.assertNotIn("private-unit", json.dumps(d))

    def test_ground_covers_recorded_observers_and_complete_inset_ring_without_holes(self):
        def terrain(x, z):
            if (x,z)!=(2, 14):
                return Cell(-.04, 1.05, 2, 3.22)
        layers = {Z: Scene(terrain, lambda x,z: ())}
        doc = self.collect(with_points(mapped()), layers=layers)
        grid = {(x,z):(lo,hi) for x,z,lo,hi in doc["ground"][Z]}
        self.assertIn((1, 3), grid)
        self.assertNotIn((0, 3), grid, "a partial cell must never be considered supported")
        self.assertEqual(grid[1, 3], (-.1, 3.3))
        for key in ((103,125), (97,125), (100,128), (100,122), (-11,5)):
            self.assertIn(key, grid, "missed a cardinal or negative tangent")

    def test_coarse_height_range_cannot_hide_a_known_raised_platform(self):
        # At (4,12) the actual floor is 1 m below the recorded observer.
        # Another corner in that 4 m square reaches the observer's Y, so a
        # simple min/max test would incorrectly allow advice from the pad.
        layers = {Z: Scene(lambda x, z: Cell(-1, -1, 0, 0), lambda x, z: ())}
        on_ground = mapped().replace("x=4,y=0,z=12", "x=4,y=-1,z=12")
        good = self.collect(with_points(on_ground), layers=layers)
        self.assertIn([1, 3, -1, 0], good["ground"][Z])
        for order in [(mapped(), on_ground), (on_ground, mapped())]:
            doc = self.collect(with_points(*order), layers=layers)
            cells = {(i, j) for i, j, lo, hi in doc["ground"][Z]}
            self.assertNotIn((1, 3), cells)
            self.assertIn((2, 3), cells)
            self.assertEqual(len(doc["stages"][0]["areas"]), 2)

    def test_source_with_counts_per_area_never_invents_site_coordinates(self):
        base = reference(None)
        site = Note(base.stage, base.origin, base.role, None, base.name, (400, None, 500, 20))
        text = with_points(mapped())
        doc = self.collect(text, [site])
        areas = {a["marker"][0]:a for a in doc["stages"][0]["areas"]}
        self.assertEqual(areas[400]["reference"], asdict(site.origin))
        self.assertFalse(areas[400]["leads"])
        self.assertNotIn("reference", areas[10])
        self.assertTrue(map_profile.compile_profile(json.dumps(doc).encode()))
        self.path.write_text(json.dumps([asdict(site)]), encoding="utf8")
        from scripts.ia_field.map_build import references
        self.assertEqual(references(self.path), [site])

    def test_reject_old_build_wrong_role_and_unreviewed_reference_type(self):
        from scripts.ia_field.map_build import references
        note = asdict(reference((10, None, 20)))
        for mutation in ("role", "source", "build"):
            bad = json.loads(json.dumps(note))
            if mutation=="role":
                bad["role"]="giver"
            else:
                bad["origin"][mutation] = "journal" if mutation=="source" else "1179"
            self.path.write_text(json.dumps([bad]), encoding="utf8")
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                references(self.path)

    def test_reuse_valid_catalog_sightings_only_with_wire_precision_and_role(self):
        from rift_taxi.ia.catalog import Catalog, map_sites
        from scripts.ia_field.map_build import build
        path = self.path.with_name("catalog.sqlite")
        with self.assertRaises(ValueError):
            map_sites(path)
        self.assertFalse(path.exists())
        stage = reference(None).stage
        source = Origin("journal", "1185", "b"*64, "private study")
        area = (10+1/128, 5, 20, 60)
        with Catalog(path) as db:
            for i in range(19):
                db.sighting(Note(stage, source, "objective", (10, 5, i), "Guard", area))
            db.sighting(Note(stage, source, "attacker", (3, 5, 2), "Guard", area))
            db.sighting(Note(stage, source, "objective", (5, 5, 0), "Guard", (10.01, 5, 20, 60)))
            db.sighting(Note(stage, source, "objective", (6, 5, 0), "Guard", (10, None, 20, 60)))
            db.sighting(Note(stage, source, "objective", (9, None, 0), "Guard", area))
            db.reject(Note(stage, source, "objective", (8, 5, 0), "Guard", area), "owned")
        before = path.read_bytes()
        self.path.write_text(with_points(mapped()), encoding="utf8")
        data = build([self.path], notes=map_sites(path))
        self.assertEqual(path.read_bytes(), before)
        leads = [v for a in data["stages"][0]["areas"] for v in a["leads"]]
        self.assertEqual(sorted(v["point"] for v in leads), [[10,5,i] for i in range(19)])
        self.assertTrue(map_profile.compile_profile(json.dumps(data).encode()))
