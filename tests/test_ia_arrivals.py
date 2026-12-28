"""Synthetic offline arrival comparisons. No installation, live game, or retained assets."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.ia_field import arrivals
from test_ia_research import AREA1, AREA2, CHANGE, SURVEY, Z


HOME = "z0000000100000003"
FIRST = CHANGE.replace("1/8", "0/8").replace("done=1", "done=0")
PRE = FIRST.replace(Z, HOME).replace("at=20", "at=12")


def journal(*rows):
    return SURVEY.split("changes={")[0]+"changes={"+",".join(rows)+"}}"


class ArrivalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.count = 0

    def file(self, text):
        self.count += 1
        path = self.root/f"{self.count}.txt"
        path.write_text(text, encoding="utf8")
        return path

    def test_change_order_same_stage_and_separate_marker_origins(self):
        result = arrivals.review([self.file(journal(PRE, FIRST))])
        self.assertEqual(result["summary"]["bothZero"], 1)
        self.assertFalse(result["executionEligible"])
        entry, = result["pairs"]
        self.assertEqual((entry["previous"]["zone"], entry["first"]["zone"]), (HOME, Z))
        self.assertTrue(entry["markerRepeated"])
        self.assertEqual(entry["gap"], 8)
        self.assertEqual(entry["first"]["feet"], [4, 0, 12])
        area = entry["area"]
        self.assertEqual(area["horizontal"], 10)
        self.assertAlmostEqual(area["spatial"], 125**.5)
        self.assertEqual(area["toEdge"], 0)
        self.assertEqual(entry["savedAreas"][1]["horizontal"], 10)
        self.assertIsNone(entry["savedAreas"][0]["spatial"])
        self.assertIsNone(entry["savedAreas"][0]["rise"])
        self.assertNotIn("terrain", area)
        for secret in (str(self.root), "secretID", "Demo", "World"):
            self.assertNotIn(secret, json.dumps(result))

    def test_never_bridge_unrelated_rows_saves_clocks_or_variants(self):
        other = FIRST.replace("instant", "personal")
        for after in (FIRST.replace("ridge", "else"), FIRST.replace("at=20", "at=12"),
                      FIRST.replace("at=20", "at=11"), FIRST.replace("at=20,", ""),
                      FIRST.replace("Ridge", "Other"), FIRST.replace("total=8", "total=9"),
                      FIRST.replace("Kill guards", "Aid guards"), FIRST.replace('index="ridge"', 'index=5'),
                      FIRST.replace("observed", "confirmed"), FIRST.replace(Z, HOME)):
            self.assertFalse(arrivals.review([self.file(journal(PRE, after))])["pairs"])
        self.assertFalse(arrivals.review([self.file(journal(PRE, other, FIRST))])["pairs"])
        self.assertFalse(arrivals.review([self.file(journal(PRE)), self.file(journal(FIRST))])["pairs"])
        self.assertFalse(arrivals.review([self.file(journal(PRE, FIRST))], origin=Z)["pairs"])
        with self.assertRaises(ValueError):
            arrivals.review([self.file(journal(PRE, FIRST))], origin="home")
        with self.assertRaises(ValueError):
            arrivals.review([self.file("RiftTaxiJournal=print(1)")])

    def test_identical_observations_across_files_merge_without_union_of_conflicting_areas(self):
        saved = journal(PRE, FIRST)
        path = self.file(saved)
        other = self.file(saved.replace(AREA1, "{x=200,z=500,radius=20}"))
        copies = arrivals.review([path, path, self.file(saved+" "), other], origin=HOME)
        entry, = copies["pairs"]
        self.assertEqual(copies["journals"], 3)
        self.assertEqual(len(entry["sources"]), 3)
        self.assertTrue(entry["areaConflict"])
        self.assertEqual(entry["savedAreas"], [])
        self.assertEqual(entry["area"]["marker"], [10, 5, 20, 60])
        different = self.file(saved.replace("secretID", "otherID"))
        self.assertEqual(len(arrivals.review([path, different])["pairs"]), 2)

    def test_shared_progress_is_independent_of_range_and_zero_requirements(self):
        after = CHANGE.replace(AREA2, "{x=154,z=12,radius=30}")
        result = arrivals.review([self.file(journal(PRE, after))])
        entry, = result["pairs"]
        self.assertEqual(entry["progress"], "positive_after")
        self.assertEqual(entry["area"]["toEdge"], 120)
        self.assertEqual(result["summary"]["centerBeyond120"], 1)
        self.assertEqual(result["summary"]["edgeBeyond120"], 0)
        self.assertEqual(entry["savedAreas"], [])
        self.assertFalse(entry["markerRepeated"])
        self.assertEqual(result["summary"]["bothZero"], 0)
        value = journal(PRE, FIRST).replace("total=8", "total=0")
        entry, = arrivals.review([self.file(value)])["pairs"]
        self.assertEqual(entry["progress"], "unknown")
        entry, = arrivals.review([self.file(journal(PRE, FIRST.replace(",marker="+AREA2, "")))])["pairs"]
        self.assertIsNone(entry["area"])
        self.assertEqual(entry["savedAreas"], [])

    def test_only_compatible_later_saves_can_supply_an_extra_area(self):
        original = journal(PRE, FIRST)
        without = original.replace("at=142", "at=14")
        wrong_title = original.replace('name="Ridge",categoryName', 'name="Other",categoryName')
        late = self.file(original)
        result = arrivals.review([self.file(without), self.file(wrong_title), late])
        entry, = result["pairs"]
        self.assertEqual(len(entry["sources"]), 3)
        self.assertEqual(entry["areaSources"], [hashlib.sha256(late.read_bytes()).hexdigest()])
        self.assertEqual(len(entry["savedAreas"]), 2)

    def test_unmatched_and_missing_ground_are_distinct_from_a_failed_height_check(self):
        path = self.file(journal(PRE, FIRST.replace(AREA2, "{x=154,y=500,z=28,radius=24}")))
        pack = self.pack()
        data = json.loads(pack.read_bytes())
        grid = data["tiles"][0]["grid"]
        grid["invalidCells"] = [6*128+2]
        pack = self.file(json.dumps(data))
        with patch.object(arrivals, "GROUND_SHA256", hashlib.sha256(pack.read_bytes()).hexdigest()):
            entry, = arrivals.review([path], ground=pack)["pairs"]
            self.assertEqual(entry["groundAtObserver"], "missing_ground")
            self.assertEqual(entry["area"]["terrain"]["status"], "missing_ground")
        grid["invalidCells"] = []
        grid["heights"] = [50 if i%129 > 30 else 0 for i in range(129**2)]
        pack = self.file(json.dumps(data))
        with patch.object(arrivals, "GROUND_SHA256", hashlib.sha256(pack.read_bytes()).hexdigest()):
            entry, = arrivals.review([path], ground=pack)["pairs"]
            self.assertEqual(entry["groundAtObserver"], "matched")
            self.assertEqual(entry["area"]["terrain"]["status"], "outside_height")
            self.assertNotIn("route", entry["area"]["terrain"])

    def test_reset_and_missing_counts_never_qualify_as_both_zero(self):
        prior = PRE.replace("done=0", "done=6")
        result = arrivals.review([self.file(journal(prior, FIRST)), self.file(journal(PRE.replace("done=0,", ""), FIRST))])
        self.assertEqual({v["progress"] for v in result["pairs"]}, {"reset", "unknown"})
        self.assertEqual(result["summary"]["bothZero"], 0)
        self.assertEqual(result["summary"]["progress"], {"reset":1, "unknown":1})

    def test_missing_and_capped_radius_cannot_measure_an_edge(self):
        for m in ("{x=159,z=12}", "{x=159,y=5,z=12,radius=255}"):
            result = arrivals.review([self.file(journal(PRE, FIRST.replace(AREA2,m)))])
            self.assertIsNone(result["pairs"][0]["area"]["toEdge"])
            self.assertEqual(result["summary"]["measuredEdges"], 0)

    def pack(self, zone=Z, elevation=0):
        grid = dict(xMin=0,zMin=0,step=2,cols=129,rows=129,heights=[elevation]*129**2,invalidCells=[])
        content = dict(schema="taxi.ia-arrival-terrain/1", build=arrivals.terrain_study.BUILD,
                       frame="rift-source-xyz", manifest=arrivals.terrain_study.MANIFEST,
                       executionEligible=False, obstacles=False, tiles=[dict(world="world",zones=[zone],grid=grid)])
        return self.file(json.dumps(content))

    def test_review_both_observers_without_transferring_the_origin_ground(self):
        path = self.file(journal(PRE, FIRST, PRE.replace("at=12", "at=34")))
        pack = self.pack(HOME)
        with patch.object(arrivals, "GROUND_SHA256", hashlib.sha256(pack.read_bytes()).hexdigest()):
            report = arrivals.review([path], ground=pack)
        out, back = report["pairs"]
        self.assertEqual(out["groundAtPrevious"], "matched")
        self.assertEqual(out["groundAtObserver"], "zone_unavailable")
        self.assertEqual(back["groundAtPrevious"], "zone_unavailable")
        self.assertEqual(back["groundAtObserver"], "matched")
        self.assertEqual(report["summary"]["previousGround"], {"matched":1, "zone_unavailable":1})

    def test_pinned_optional_ground_uses_only_the_destination_zone_and_keeps_unknown_y(self):
        path = self.file(journal(PRE, FIRST.replace(AREA2, "{x=154,z=28,radius=24}")))
        pack = self.pack()
        with self.assertRaises(ValueError):
            arrivals.review([path], ground=pack)
        for pack, expected in ((pack,"modeled_lane"), (self.pack(HOME),"zone_unavailable"),
                               (self.pack(elevation=10),"observer_mismatch")):
            with patch.object(arrivals,"GROUND_SHA256",hashlib.sha256(pack.read_bytes()).hexdigest()):
                entry, = arrivals.review([path], ground=pack)["pairs"]
                self.assertEqual(entry["area"]["terrain"]["status"], expected)
                if expected == "modeled_lane":
                    self.assertIsNone(entry["area"]["terrain"]["centerMatches"])
                self.assertIsNone(entry["area"]["marker"][1])
                self.assertIsNone(entry["area"]["rise"])
                self.assertFalse(entry["area"]["terrain"]["executionEligible"])
                with pack.open("ab") as f:
                    f.write(b" ")
                with self.assertRaises(ValueError):
                    arrivals.review([path], ground=pack)
