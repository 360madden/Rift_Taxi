"""Offline regressions for comparing recorded IA viewpoints. Synthetic data only."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.ia_field import viewpoints
from test_ia_footprint import flat
from test_ia_locations import WINDOW
from test_ia_research import Q, Z


class ViewTests(unittest.TestCase):
    def test_different_views_can_have_equal_counts_and_no_common_cells(self):
        # On the 8 m subgrid these circles have one sample each. The
        # duplicate counts separately in its area but only once in union.
        a, b = (1, 0, 1), (201, 0, 1)
        areas = [[9, None, 1, 4], [193, 0, 1, 4], [9, 0, 1, 4]]
        scene = flat()
        with patch.object(scene, "predict", wraps=scene.predict) as calls:
            result = viewpoints.compare(scene, [a, b, a, a], areas, step=8)
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(result["distinctPositions"], 2)
        self.assertEqual(result["union"]["samples"], 2)
        self.assertEqual(result["union"]["everOpen"], 2)
        self.assertEqual(result["union"]["bestPair"], {"indices": [0, 1], "open": 2})
        rows = result["union"]["views"]
        self.assertEqual([r["open"] for r in rows], [1, 1, 1, 1])
        self.assertEqual([r["newOpen"] for r in rows], [1, 1, 0, 0])
        self.assertEqual([r["lostOpen"] for r in rows], [0, 1, 1, 0])
        self.assertEqual([r["gainedOpen"] for r in rows], [1, 1, 1, 0])
        self.assertEqual([r["additionalToLast"] for r in rows], [0, 1, 0, 0])
        self.assertEqual([r["views"][0]["open"] for r in result["areas"]], [1, 0, 1])

    def test_range_does_not_establish_sight_and_a_repeat_is_not_a_pair(self):
        view = (1, 0, 1)
        x = viewpoints.compare(flat(), [view, view], [[105, 0, 1, 4]], step=8)["union"]
        self.assertEqual(x["views"][0]["within120"], 1)
        self.assertEqual(x["views"][0]["sight"], {"outside": 1})
        self.assertEqual(x["everOpen"], 0)
        self.assertIsNone(x["bestSingle"])
        self.assertIsNone(x["bestPair"])

    def test_intersection_survives_a_step_back_and_two_correlated_points_add_nothing(self):
        # 9 and 25 are open at both stops. 105 is beyond the local horizon
        # from 1, but inside it at 17. Correct gain is one, not three.
        rows = viewpoints.compare(flat(), [(1, 0, 1), (17, 0, 1), (1, 0, 1)],
                                  [[x, 0, 1, 4] for x in (9, 25, 105)], step=8)["union"]
        self.assertEqual(rows["everOpen"], 3)
        self.assertEqual(rows["bestSingle"], {"index": 1, "open": 3})
        self.assertIsNone(rows["bestPair"])
        self.assertEqual([v["additionalToLast"] for v in rows["views"]], [0, 1, 0])
        self.assertEqual([v["retainedOpen"] for v in rows["views"]], [0, 2, 2])
        self.assertEqual([v["sharedWithLast"] for v in rows["views"]], [2, 2, 2])

    def test_unsupported_position_does_not_erase_or_invent_visibility(self):
        a = (1, 0, 1)
        result = viewpoints.compare(flat(), [a, (1, 80, 1), a], [[9, 0, 1, 4]], step=8)
        self.assertEqual(result["support"][1], "observer_mismatch")
        first, missing, last = result["union"]["views"]
        self.assertIsNone(missing)
        self.assertIsNone(last["lostOpen"])
        self.assertIsNone(last["gainedOpen"])
        self.assertEqual(last["newOpen"], 0)
        self.assertEqual(first["open"], 1)
        missing = viewpoints.compare(None, [a], [[9, 0, 1, 4]], step=8)["union"]
        self.assertIsNone(missing["everOpen"])
        self.assertIsNone(missing["bestSingle"])

    def test_bounded_work_and_ambiguous_endpoint(self):
        from rift_taxi.ia.sight import Scene, Cell
        layer = Scene(lambda *_: Cell(0, .25, .25, 0), lambda *_: ())
        a = (1, 0, 1)
        marker = [97, None, 1, 4]
        row = viewpoints.compare(layer, [a], [marker], step=8)["union"]["views"][0]
        self.assertEqual(row["sight"], {"unknown": 1})
        self.assertEqual(row["open"], 0)
        for points, areas, step in (([], [marker], 2), ([a]*33, [marker], 8),
                                    ([a], [marker]*9, 4), ([a], [], 2),
                                    ([a], [marker], True), ([a], [marker], 3)):
            with self.assertRaises(ValueError):
                viewpoints.compare(layer, points, areas, step=step)


class FieldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = WINDOW.replace("changedMarker=true,", "").replace(
            "x=6,y=2,z=18,ageMs", "x=4,y=0,z=12,mx=10,my=5,mz=20,radius=60,ageMs"
        ).replace("done=2,health=422", "done=1,health=422").encode()
        self.route = [dict(record=name, utc=f"2026-12-28T01:00:0{i}+00:00", playerXYZ=point)
                      for i, (name, point) in enumerate(zip(("landing", "observer", "after-survey"),
                                                          ([3, 0, 10], [4, 0, 12], [4, 0, 12])))]
        self.field = dict(quest=Q, zone=Z, objective="Kill guards #/#", slot="ridge", total=8,
                          locationType="player", eligibleForNavigation=False, done=[1, 1],
                          areasXYZRadius=[[400, None, 500, 20], [10, 5, 20, 60]], route=self.route)
        self.enterContext(patch("scripts.ia_field.arrivals._layers", return_value={Z: flat()}))

    def save(self):
        sources = {"field.json": json.dumps(self.field).encode(), "survey-journal.lua.txt": self.raw}
        for row in self.route:
            sources[row["record"]+".json"] = json.dumps(dict(position=row["playerXYZ"], utc=row["utc"],
                actorMatches=True, controls=False, comparisonOnly=True)).encode()
        for name, raw in sources.items():
            (self.root/name).write_bytes(raw)
        files = {n: hashlib.sha256(raw).hexdigest() for n, raw in sources.items()}
        raw = json.dumps(dict(build=1185, quest=Q, observationComplete=True, files=files)).encode()
        (self.root/"receipt.json").write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def review(self, digest):
        return viewpoints.review(self.root, digest, ground="base", step=8)

    def test_replay_uses_survey_entry_layout_and_matching_observer_only(self):
        result = self.review(self.save())
        self.assertFalse(result["executionEligible"])
        self.assertEqual(result["distinctPositions"], 2)
        self.assertEqual(result["records"], ["landing", "observer", "after-survey"])
        self.assertNotIn("secretID", json.dumps(result))
        for key, value in (("zone", "z0000000100000003"), ("slot", 1), ("total", 99),
                           ("areasXYZRadius", self.field["areasXYZRadius"][::-1]),
                           ("objective", "Kill others #/#"), ("locationType", "unit")):
            with self.subTest(key=key), patch.dict(self.field, {key: value}), self.assertRaises(ValueError):
                self.review(self.save())

    def test_tampering_cross_session_order_and_displaced_observer(self):
        for name in ("receipt.json", "field.json", "landing.json", "survey-journal.lua.txt"):
            digest = self.save()
            with (self.root/name).open("ab") as f:
                f.write(b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.review(digest)
        for row in ({"utc": self.route[0]["utc"]}, {"playerXYZ": [14, 0, 12]}):
            with patch.dict(self.route[1], row), self.assertRaises(ValueError):
                self.review(self.save())

    def test_unknown_record_names_and_typed_progress_fail_closed(self):
        for name in ("../elsewhere", "aux", "receipt", "landing"):
            with patch.dict(self.route[1], record=name), self.assertRaisesRegex(ValueError, "observation key"):
                viewpoints._positions(self.root, {}, self.route)
        self.field["done"] = [True, True]
        with self.assertRaises(ValueError):
            self.review(self.save())
