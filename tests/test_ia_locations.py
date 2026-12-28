"""Stage location regressions using the real offline CLI and private temporary files.

Run python -B -m unittest discover -s tests -p test_ia_locations.py.
The synthetic character, quest and survey come from test_ia_research.
These are observations, never simulated personal credit or input grants.
"""
from contextlib import closing
import json
import sqlite3
import unittest

from test_console import invoke
import test_ia_research as history


def with_points(*rows):
    return history.BASE.replace("changes={}", "changes={"+",".join(rows)+"}")


ROW = history.CHANGE.replace("hits=9", 'reason="objective",target="Gate warden",hits=9')
OTHER = ROW.replace("at=20", "at=24").replace("x=4,", "x=44,").replace("done=1", "done=2")


class LocationTests(unittest.TestCase):
    setUp = history.StudyTests.setUp
    cli = history.StudyTests.cli

    def save(self, text, *args):
        self.journal.write_text(text, encoding="utf8")
        return self.cli("--journal", self.journal, *args)

    def test_repeated_and_partially_overlapping_history_preserves_full_stage_and_sources(self):
        self.save(with_points(ROW))
        data = self.save(with_points(ROW, OTHER), "--stage", 1)
        self.assertEqual((data["totals"]["stages"], data["totals"]["journalSamples"]), (1, 2))
        self.assertEqual(data["totals"]["matchedTrips"], 0)
        brief, = data["stages"]
        self.assertNotIn("points", brief)
        self.assertEqual((brief["slot"], brief["label"], brief["samples"]), ("ridge", "Kill guards #/#", 2))
        stage = data["stage"]
        self.assertEqual((stage["quest"], stage["zone"], stage["total"]), (history.Q, history.Z, 8))
        a, b = stage["points"]
        self.assertEqual((a["feet"], b["feet"]), ([4, 0, 12], [44, 0, 12]))
        self.assertEqual((a["name"], a["role"], a["unit"]), ("Gate warden", "objective", None))
        self.assertEqual((a["copies"], b["copies"]), (2, 1))
        self.assertEqual(a["marker"], [10, 5, 20, 60])
        self.assertEqual((a["done"], b["done"], a["hits"], b["objectiveHits"]), (1, 2, 9, 0))
        self.assertEqual(stage["sources"], 2)
        self.assertIsNone(stage["beforePoint"])
        before = self.db.read_bytes()
        self.cli("--journal", self.journal, "--check")
        self.cli("--journal", self.journal)
        self.assertEqual(before, self.db.read_bytes())
        code, out, _ = invoke("ia", "research", "--stage", "1")
        self.assertEqual(code, 0)
        self.assertIn("Gate warden", out)
        self.assertIn("Ridge", out)

    def test_stage_scoping_does_not_join_people_zones_slots_counts_or_personal_rows(self):
        data = self.save(with_points(ROW, ROW.replace("instant", "personal"),
                                     ROW.replace("ridge", "other"),
                                     ROW.replace("total=8", "total=9"),
                                     ROW.replace(history.Z, "z1000000100000002"),
                                     ROW.replace(history.Q, "q0000000300000005"),
                                     ROW.replace("Kill guards", "Heal allies")))
        self.assertEqual(data["totals"]["stages"], 6)
        self.assertEqual(data["totals"]["journalSamples"], 6)
        data = self.save(with_points(ROW).replace("secretID", "secretID2"))
        self.assertEqual(data["totals"]["stages"], 7)
        self.assertEqual(len(self.cli("--limit", 2, "--offset", 3)["stages"]), 2)
        for field in (("--stage", 0), ("--stage", 27), ("--stage", 1, "--case", 1),
                      ("--before-point", 1), ("--stage", 1, "--before-point", 0)):
            self.cli(*field, error=True)

    def test_named_classification_is_distinct_from_actual_unit_coordinates(self):
        one = ROW.replace('reason="objective"', 'reason="attacker"').replace(
            "hits=9", 'unit={role="attacker",x=12,y=17,z=99,id="private-unit"},hits=9')
        two = OTHER.replace('reason="objective",target="Gate warden"', 'target="private-unit"')
        three = OTHER.replace("x=44,", "x=57,").replace('kind="observed"', 'kind="confirmed"')
        record = self.save(with_points(one, two, three), "--stage", 1)["stage"]
        a, b, c = record["points"]
        self.assertEqual(a["unit"], {"role":"attacker", "xyz":[12, 17, 99]})
        self.assertEqual(a["feet"], [4, 0, 12])
        self.assertIsNone(b["name"])
        self.assertIsNone(b["unit"])
        self.assertEqual((c["kind"], c["feet"]), ("confirmed", [57, 0, 12]))
        self.assertEqual(self.cli()["totals"]["journalEvents"], 1)
        self.assertNotIn(b"private-unit", self.db.read_bytes())
        self.assertNotIn(b"secretID", self.db.read_bytes())

    def test_page_older_points_by_stable_id_and_export_selected_once(self):
        # More samples than a single Lua book can hold. Avoid a hidden
        # last-visit limit and never extrapolate an unmeasured route.
        self.save(with_points(*(ROW.replace("at=20", "at="+str(i)) for i in range(192))))
        data = self.save(with_points(ROW.replace("at=20", "at=201")), "--stage", 1)
        stage = data["stage"]
        self.assertEqual((stage["samples"], len(stage["points"])), (193, 192))
        self.assertEqual(stage["points"][0]["id"], stage["beforePoint"])
        dest = self.root/"sites.html"
        selected = self.cli("--stage", 1, "--before-point", stage["beforePoint"], "--offset", 500,
                            "--report", dest)
        self.assertEqual(selected["stages"], [])
        self.assertEqual(selected["report"]["stages"], 1)
        self.assertIsNone(selected["stage"]["beforePoint"])
        payload = json.loads(dest.read_text(encoding="utf8").split(
            '<script id="evidence" type="application/json">')[1].split("</script>")[0])
        stage, = payload["stages"]
        self.assertEqual(payload["selectedStage"], 1)
        point, = stage["points"]
        self.assertEqual(point["at"], 0)
        self.assertEqual(point["id"], 1)

    def test_verify_rejects_changed_samples_and_missing_origin_links(self):
        self.save(with_points(ROW, OTHER))
        original = self.db.read_bytes()
        for sql in ("DELETE FROM point_sources WHERE point=1",
                    "UPDATE journal_points SET body='{}' WHERE id=2",
                    "UPDATE journal_points SET stage=42 WHERE id=2"):
            self.db.write_bytes(original)
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute(sql)
            before = self.db.read_bytes()
            self.cli("--journal", self.journal, "--check", error=True)
            self.assertEqual(before, self.db.read_bytes())
