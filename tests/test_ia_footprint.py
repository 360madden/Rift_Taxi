"""Offline IA search-area geometry and journal regression tests.

Run python -B -m unittest discover -s tests -p test_ia_footprint.py.
Only synthetic journals and numerical scenes in memory or private temporary
files. No add-on loading, actor, game, network or terrain installation.
"""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi.ia import map_profile
from rift_taxi.ia.sight import Cell, Scene
from scripts.ia_field import footprint
from test_ia_locations import WINDOW
from test_ia_research import AREA2, Q, Z, CHANGE, SURVEY


def flat(y=0):
    """Unbounded, complete ground without objects. Never a real zone."""
    return Scene(lambda x, z: Cell(y, y, y, y), lambda x, z: ())


class GeometryTests(unittest.TestCase):
    def test_horizontal_area_is_continuous_not_a_vote_by_the_center(self):
        # Exact tangencies, concentric containment and the known lens
        # of two equal circles a radius apart. Sample counts are separate.
        self.assertEqual(footprint.horizontal_fraction(0, 10), 1)
        self.assertEqual(footprint.horizontal_fraction(110, 10), 1)
        self.assertEqual(footprint.horizontal_fraction(130, 10), 0)
        self.assertEqual(footprint.horizontal_fraction(0, 240), .25)
        self.assertEqual(footprint.horizontal_fraction(120, 240), .25)
        self.assertAlmostEqual(footprint.horizontal_fraction(120, 120),
                               2/3-math.sqrt(3)/(2*math.pi))
        for d in (110+1e-9, 130-1e-9):
            self.assertTrue(0 <= footprint.horizontal_fraction(d, 10) <= 1)

    def test_disjoint_and_overlapping_centers_count_once_in_union(self):
        # Grid centers are odd even at negative coordinates. Each disk
        # has 13 centers. Only (1,1) belongs to both tangent disks.
        areas = [[-3, None, 1, 4], [5, 900, 1, 4]]
        result = footprint.measure(flat(), (1, 0, 1), areas)
        self.assertEqual(result["union"]["samples"], 25)
        self.assertEqual(result["union"]["within120"], 25)
        self.assertEqual(result["sharedSamples"], 1)
        self.assertEqual([a["samples"] for a in result["areas"]], [13, 13])
        self.assertEqual(result["areas"][0]["marker"], areas[0])
        self.assertEqual(result["areas"][1]["within120"], 13)
        self.assertNotIn("sight", result["union"])
        tripled = footprint.measure(flat(), (1, 0, 1), areas[:1]*3)
        self.assertEqual(tripled["sharedSamples"], 13)
        self.assertEqual(tripled["union"]["samples"], 13)

    def test_holes_height_and_ambiguous_diagonal_remain_distinct(self):
        # The 120 m boundary is inclusive. One diagonal has ground at
        # exactly 120 m, the other lies well outside. Never average them.
        cells = {(118, 0): Cell(40, 40, 40, 40), (120, 0): Cell(0, 5, 5, 0)}
        scene = Scene(lambda x, z: cells.get((x,z)), lambda x, z: ())
        feet = (1, 0, 1)
        self.assertEqual(footprint.classify(scene, feet, (119, 1)), "beyond120")
        self.assertEqual(footprint.classify(scene, feet, (121, 1)), "split")
        self.assertEqual(footprint.classify(scene, feet, (117, 1)), "missing")
        self.assertEqual(footprint.classify(flat(), feet, (121, 1)), "within120")
        self.assertEqual(footprint.classify(flat(), feet, (123, 1)), "beyond120")
        self.assertEqual(footprint.classify(flat(), (1, 30, 1), (119, 1)), "beyond120")

    def test_missing_or_mismatched_observer_keeps_only_horizontal_evidence(self):
        for layer, status in ((None, "zone_unavailable"), (flat(6), "observer_mismatch"),
                              (Scene(lambda *_: None, lambda *_: ()), "missing_ground")):
            row = footprint.measure(layer, (1, 0, 1), [[9, 10, 1, 4]], sight_step=8)
            self.assertEqual(row["support"], status)
            self.assertEqual(row["areas"][0]["horizontalFraction"], 1.)
            self.assertEqual(row["areas"][0]["edge"], 4.)
            self.assertIsNone(row["union"])
            self.assertNotIn("within120", row["areas"][0])

    def test_sight_respects_shorter_horizon_and_missing_cells(self):
        # An 8 m subgrid has just one probe at each of these centers.
        # Terrain between endpoints matters even when both heights agree.
        feet = (1, 0, 1)
        circles = [[17, None, 1, 4], [105, None, 1, 4]]
        row = footprint.measure(flat(), feet, circles, sight_step=8)
        self.assertEqual(row["union"]["sight"], {"open":1, "outside":1})
        for ridge, key in ((None, "unknown"), (Cell(9,9,9,9), "blocked")):
            scene = Scene(lambda x,z: ridge if x == 8 else Cell(0,0,0,0), lambda *_: ())
            row = footprint.measure(scene, feet, circles, sight_step=8)
            self.assertEqual(row["areas"][0]["sight"], {key:1})
            self.assertEqual(row["areas"][0]["within120"], 13)

    def test_dense_probes_use_the_same_centers_and_never_multiply_in_an_overlap(self):
        # The 8 m subset contains one point, 4 m adds four tangencies,
        # and 2 m covers all 13 centers of each duplicate disk.
        circles = [[17, None, 1, 4]] * 2
        for spacing, count in ((8, 1), (4, 5), (2, 13)):
            layer = flat()
            with patch.object(layer, "predict", wraps=layer.predict) as predict:
                row = footprint.measure(layer, (1, 0, 1), circles, sight_step=spacing)
                self.assertEqual(predict.call_count, count)
            self.assertEqual(row["union"]["sight"], {"open": count})
            self.assertEqual(row["union"]["within120"], 13)
        for step in (0, 1, True, 2.0, 3, 16):
            with self.assertRaises(ValueError):
                footprint.measure(flat(), (1, 0, 1), circles, sight_step=step)

    def test_sight_horizon_and_split_cannot_be_resolved_by_averaging(self):
        # At exactly 96 m horizontally, 0 m rise is just in scope.
        # A tiny rise at the other split is already outside the model.
        scene = Scene(lambda x, z: Cell(0, .25, .25, 0), lambda *_: ())
        row = footprint.measure(scene, (1, 0, 1), [[97, None, 1, 4]], sight_step=8)
        self.assertEqual(row["union"]["sight"], {"unknown": 1})
        self.assertEqual(row["union"]["within120"], 13)


class JournalTests(unittest.TestCase):
    """The initial survey and a change are independent simultaneous layouts."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"journal.txt"
        self.enterContext(patch("scripts.ia_field.arrivals._layers", return_value={Z:flat()}))

    def review(self, text, *more):
        self.path.write_text(text, encoding="utf-8")
        return footprint.review([self.path, self.path, *more], zone=Z, quest=Q, ground="base")

    def test_timed_first_only_never_later_save_last_sample_or_unit_example(self):
        doc = WINDOW.split("changes={")[0]+"changes={},discovery="+WINDOW.split("discovery=")[1]
        report = self.review(doc)
        self.assertFalse(report["executionEligible"])
        self.assertEqual(len(report["journals"]), 1)
        row, = report["observations"]
        self.assertEqual(row["kind"], "survey_entry")
        self.assertEqual(row["feet"], [4,0,12])
        self.assertEqual(row["keys"], [1,"ridge"])
        self.assertEqual(row["stage"]["slot"], "ridge")
        self.assertEqual(row["elapsedMs"], 0)
        self.assertEqual(row["rows"], 2)
        self.assertEqual(len(row["areas"]), 2)
        for secret in ("secretID", "private-unit", "Demo", "World", "East bank", str(self.path)):
            self.assertNotIn(secret, json.dumps(report))
        self.assertFalse(self.review(doc.replace(Q, "q0000000300000008"))["observations"])

    def test_reordered_survey_slots_keep_both_source_links_for_matching_stage(self):
        # Two copies of the same survey can serialize the stage table in
        # different orders. Only one scene matches the requested quest.
        prefix, rest = WINDOW.split("stages={")
        scene = rest[:-3]
        other = scene.replace(Q, "q0000000300000008")
        prefix = prefix.replace("batches=2,rows=2", "batches=4,rows=4")
        saved = self.path.with_name("reordered")
        saved.write_text(prefix+"stages={[2]="+other+",[1]="+scene+"}}}", encoding="utf8")
        doc = prefix+"stages={[1]="+scene+",[2]="+other+"}}}"
        row, = [o for o in self.review(doc, saved)["observations"] if o["kind"]=="survey_entry"]
        self.assertEqual(len(row["sources"]), 2)
        self.assertEqual(row["stage"]["quest"], Q)

    def test_limited_entry_retains_omitted_nearest_without_inventing_its_key(self):
        doc = WINDOW.replace(',{key="ridge",x=10,y=5,z=20,radius=60}}', '},areasLimited=true')
        row, = [o for o in self.review(doc)["observations"] if o["kind"]=="survey_entry"]
        self.assertTrue(row["limited"])
        self.assertEqual(row["keys"], [1,None])
        self.assertEqual(row["areas"][1]["marker"], [10,5,20,60])

    def test_copies_owners_slots_and_limited_maps_stay_separate(self):
        # The later saved circles and selection contain other coordinates.
        # A capped list can establish only its own retained choice here.
        change = CHANGE.replace("marker=", 'areaChoice=6,areaCount=45,areaEdge=0,'
                                'areaGround="inside",areasLimited=true,marker=')
        doc = SURVEY.split("changes={")[0]+"changes={"+",".join((
            change, change.replace('index="ridge"', "index=1"),
            change.replace(Z, "z1000000100000002"), CHANGE.replace("observed","confirmed")))+"}}"
        other = self.path.with_name("other")
        other.write_text(doc+" ", encoding="utf8")
        observations = self.review(doc, other)["observations"]
        self.assertEqual(len(observations), 2)
        self.assertEqual({o["stage"]["slot"] for o in observations}, {"ridge", 1})
        for row in observations:
            self.assertEqual(len(row["sources"]), 2)
            self.assertTrue(row["limited"])
            self.assertEqual((row["choice"],row["count"]), (6,45))
            self.assertEqual(len(row["areas"]), 1)
        other.write_text(doc.replace("secretID", "alternate"), encoding="utf8")
        self.assertEqual(len(self.review(doc, other)["observations"]), 4)

    def test_legacy_marker_is_never_expanded_from_a_later_save(self):
        doc = SURVEY.split("changes={")[0]+"changes={"+CHANGE+"}}"
        row, = self.review(doc)["observations"]
        self.assertEqual(row["kind"], "marker_only")
        self.assertEqual(len(row["areas"]), 1)
        for marker in ("{x=1,z=2}", "{x=1,z=2,radius=3}", "{x=1,z=2,radius=255}"):
            self.assertFalse(self.review(doc.replace(AREA2, marker))["observations"])
        with self.assertRaises(ValueError):
            self.review("RiftTaxiJournal=print(1)")

    def test_limited_map_keeps_a_distant_hit_in_its_own_circle(self):
        # Older layouts retain the distant match's geometry separately.
        # Reject two different markers claiming the same original index.
        item = CHANGE.replace("marker=", 'areaChoice=6,areaCount=45,areaEdge=0,'
                              'areaGround="inside",areasLimited=true,areaSight={x=204,y=0,z=12,'
                              'name="Guard",area=2,distance=200,marker={x=210,z=12,radius=10}},marker=')
        doc = SURVEY.split("changes={")[0]+"changes={"+item+"}}"
        row, = self.review(doc)["observations"]
        self.assertEqual(row["retainedIndices"], [2, 6])
        self.assertEqual(row["sighting"], dict(area=2, xyz=[204, 0, 12], distance=200))
        self.assertEqual(row["areas"][0]["marker"], [210, None, 12, 10])
        self.assertEqual(row["areas"][0]["within120"], 0)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.review(doc.replace("area=2,", "area=6,"))


class ProfileTests(unittest.TestCase):
    """A retrospective lead is separate from both terrain and actual units."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.journal = Path(folder.name)/"journal.txt"
        self.journal.write_text(SURVEY.split("changes={")[0]+"changes={"+CHANGE+"}}", encoding="utf8")
        self.path = Path(folder.name)/"profile.json"
        self.origin = dict(source="journal", build="1185", sha256="a"*64, terms="private")
        self.stage = dict(quest=Q, zone=Z, slot="ridge", label="Kill guards 0/8", total=8)
        self.area = dict(marker=[10, 5, 20, 60], leads=[
            dict(point=[7, 0, 16], origin=self.origin),
            dict(point=[6, 40, 16], origin=self.origin),
            dict(point=[6, None, 18], origin=dict(self.origin, source="map"))])
        self.enterContext(patch("scripts.ia_field.arrivals._layers", return_value={Z: flat()}))

    def report(self):
        profile = dict(schema="taxi.ia-map/1", build=map_profile.BUILD, manifest=map_profile.MANIFEST,
                       stages=[dict(stage=self.stage, areas=[self.area])], ground={})
        self.path.write_text(json.dumps(profile), encoding="utf8")
        return footprint.review([self.journal], zone=Z, quest=Q, ground="base", profile=self.path)

    def test_history_cannot_fill_missing_y_or_replace_mismatched_feet(self):
        report = self.report()
        self.assertEqual(report["profileSHA256"], hashlib.sha256(self.path.read_bytes()).hexdigest())
        row, = report["observations"]
        area, = row["areas"]
        first, high, unmeasured = area["history"]["sites"]
        self.assertEqual(first["origin"], self.origin)
        self.assertEqual((first["spatial"], first["support"]), (5, "matched"))
        self.assertEqual(high["support"], "height_mismatch")
        self.assertEqual(high["point"][1], 40)
        self.assertIsNone(unmeasured["spatial"])
        self.assertEqual(unmeasured["support"], "unknown_height")
        self.assertIsNone(unmeasured["point"][1])
        self.assertEqual(row["support"], "matched")
        self.assertNotIn("unit", row)

    def test_cannot_reuse_geometry_cache_for_history_on_another_stage(self):
        # Identical feet and circles may share a terrain calculation. A
        # second typed objective cannot inherit a previous lead through it.
        other = CHANGE.replace('index="ridge"', 'index=1')
        self.journal.write_text(SURVEY.split("changes={")[0]+"changes={"+CHANGE+","+other+"}}", encoding="utf8")
        left, right = self.report()["observations"]
        self.assertEqual(left["union"], right["union"])
        self.assertIsNotNone(left["areas"][0]["history"])
        self.assertIsNone(right["areas"][0]["history"])
        self.area["marker"][1] = None
        self.assertIsNone(self.report()["observations"][0]["areas"][0]["history"])

    def test_area_only_reference_never_supplies_coordinates_and_invalid_profile_fails(self):
        self.area.update(leads=[], reference=dict(self.origin, source="map"))
        entry = self.report()["observations"][0]["areas"][0]["history"]
        self.assertEqual(entry["reference"], self.area["reference"])
        self.assertEqual(entry["sites"], [])
        self.area["reference"]["build"] = "1182"
        with self.assertRaises(ValueError):
            self.report()
