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

    def test_shared_marker_requires_a_common_save_and_complete_stage_and_geometry(self):
        other_zone = "z1000000100000002"
        across = OTHER.replace(history.Z, other_zone)
        cases = (
            across.replace("ridge", "side"),
            across.replace("Ridge", "Plain"),
            across.replace("total=8", "total=9"),
            across.replace("Kill guards", "Aid guards"),
            across.replace(history.Q, "q0000000300000005"),
            across.replace("y=5,", ""),
            across.replace("radius=60", "radius=50"),
            across.replace("x=10,", "x=11,"),
        )
        self.save(with_points(ROW, *cases))
        # Separate files, and another character reporting the identical pair,
        # must never establish a transfer correlation for this stage.
        self.save(with_points(across))
        self.save(with_points(ROW, across).replace("secretID", "secretID2"))
        initial = self.cli("--stage", 1)["stage"]
        self.assertEqual(initial["sharedMarkers"], [])
        # Add a common file. A second unrelated marker and a copy of the
        # original observer must preserve both areas and all distinct points.
        moved = OTHER.replace("radius=60", "radius=45")
        stage = self.save(with_points(ROW, moved, across), "--stage", 1)["stage"]
        witness, = stage["sharedMarkers"]
        self.assertEqual(witness["marker"], [10,5,20,60])
        self.assertEqual(witness["otherZone"], other_zone)
        first, second = stage["points"]
        self.assertEqual(first["id"], initial["points"][0]["id"])
        self.assertEqual(first["copies"], 2)
        self.assertEqual(second["marker"][3], 45)
        peer = self.cli("--stage", witness["otherStage"])["stage"]
        self.assertEqual(peer["sharedMarkers"][0]["otherStage"], 1)
        # Warn even when the paired stage falls outside the selected page.
        before = self.db.read_bytes()
        code, out, _ = invoke("ia", "research", "--stage", "1", "--limit", "1")
        self.assertEqual(code, 0)
        self.assertIn("observer zone", out.lower())
        self.assertIn(other_zone, out)
        self.assertEqual(self.db.read_bytes(), before)

    def test_older_marker_witness_identifies_the_exact_point_on_another_page(self):
        peer = ROW.replace(history.Z, "z1000000100000002")
        self.save(with_points(ROW, peer))
        self.save(with_points(*(peer.replace("at=20", "at="+str(i)).replace("x=10,", "x=150,")
                                for i in range(192))))
        witness, = self.cli("--stage", 1)["stage"]["sharedMarkers"]
        page = self.cli("--stage", 2)["stage"]
        self.assertNotIn(witness["otherPoint"], [r["id"] for r in page["points"]])
        self.assertEqual(page["sharedMarkers"], [])
        earlier = self.cli("--stage", 2, "--before-point", page["beforePoint"])["stage"]
        self.assertEqual(earlier["points"][0]["id"], witness["otherPoint"])
        self.assertEqual(earlier["sharedMarkers"][0]["otherPoint"], 1)

    def test_full_marker_ring_checks_peer_sources_together(self):
        from rift_taxi.ia import locations
        self.save(with_points(*(ROW.replace("x=10,", f"x={100+i},") for i in range(192))))
        trace = []
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True)) as db:
            db.set_trace_callback(trace.append)
            stage = locations.detail(db, 1)
        self.assertEqual(len(stage["points"]), 192)
        self.assertEqual(stage["sharedMarkers"], [])
        # No per-indicator joins across every save in a full ring.
        self.assertLess(len(trace), 10)

    def test_different_markers_in_one_save_cannot_connect_matching_markers_in_two(self):
        self.save(with_points(ROW))
        other = ROW.replace(history.Z, "z1000000100000002")
        # A local row exists in the same save as the other observer zone.
        # Its geometry differs from the one that matched in the first save.
        second = OTHER.replace("radius=60", "radius=20")
        stage = self.save(with_points(second, other), "--stage", 1)["stage"]
        self.assertEqual(stage["sharedMarkers"], [])
        self.assertEqual(self.cli("--stage", 2)["stage"]["sharedMarkers"], [])
        stage = self.save(with_points(ROW, second, other), "--stage", 1)["stage"]
        self.assertEqual(len(stage["sharedMarkers"]), 1)
        self.assertEqual(stage["sharedMarkers"][0]["marker"][3], 60)

    def test_survey_links_follow_all_visible_source_memberships(self):
        # The representative digest of one shared point cannot link both
        # copies on its own. The third save has no same-zone change.
        self.save(history.SURVEY)
        self.save(history.SURVEY + "  ")
        report = self.root/"linked.html"
        # Drop every change. A matching active quest is insufficient.
        no_match = (history.SURVEY.split("changes={")[0] + "changes={},discovery={"
                    + history.SURVEY.split("discovery={")[1])
        self.save(no_match, "--stage", 1, "--report", report)
        payload = json.loads(report.read_text(encoding="utf8").split(
            '<script id="evidence" type="application/json">')[1].split("</script>")[0])
        stages = {v["id"]:v for v in payload["stages"]}
        self.assertEqual(stages[1]["surveySaves"], [1, 2])
        self.assertEqual(stages[2]["surveySaves"], [])
        self.assertEqual(stages[3]["surveySaves"], [])
        self.assertEqual(stages[1]["sharedMarkers"], [
            dict(marker=[10,5,20,60], otherStage=2, otherPoint=2, otherZone="z1000000100000002")])
        self.assertEqual(len({r["sourceSHA256"] for r in stages[1]["points"]}), 1)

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


# Unlike a later character save, each observer position is copied from
# a fresh in-window sample. The entry areas are independent of the later
# active quest, and the marker can disappear before the last observation.
WINDOW = history.SURVEY.replace("version=1,stop=", 'version=1,addonVersion="0.7.18",stop=').replace(
    'mode="hunt"', '''mode="hunt",questName="Initial quest",region="Initial region",
    changedMarker=true,areas={{key=1,x=400,z=500,radius=20},{key="ridge",x=10,y=5,z=20,radius=60}},
    observer={samples=3,first={x=4,y=0,z=12,mx=10,my=5,mz=20,radius=60,ageMs=125,elapsedMs=0,
    done=1,health=300,healthMax=500,place="East bank"},
    last={x=6,y=2,z=18,ageMs=0,elapsedMs=57951,done=2,health=422,healthMax=500}}''')


class ObserverTests(unittest.TestCase):
    setUp = history.StudyTests.setUp
    cli = history.StudyTests.cli

    def test_window_and_save_are_independent_even_when_the_quest_disappears(self):
        self.journal.write_text(WINDOW, encoding="utf8")
        record = self.cli("--journal", self.journal, "--survey", 1)["survey"]
        self.assertEqual(record["addonVersion"], "0.7.18")
        s, = record["stages"]
        self.assertEqual(s["observer"]["samples"], 3)
        start, end = s["observer"]["first"], s["observer"]["last"]
        self.assertEqual(start["xyz"], [4, 0, 12])
        self.assertEqual(start["marker"], [10, 5, 20, 60])
        self.assertEqual(start["place"], "East bank")
        self.assertEqual((start["elapsedMs"], start["ageMs"], start["done"]), (0, 125, 1))
        self.assertEqual(end["xyz"], [6, 2, 18])
        self.assertIsNone(end["marker"])
        self.assertEqual((end["elapsedMs"], end["health"]), (57951, 422))
        self.assertEqual(s["context"]["observer"]["health"], 0)
        self.assertEqual(s["context"]["observer"]["xyz"], [8, 3, 19])
        # Losing current quest information or zoning before saving does
        # not lose either observer sample or require a guessed NPC zone.
        self.journal.write_text(WINDOW.replace("quests=", "unavailable=", 1), encoding="utf8")
        data = self.cli("--journal", self.journal, "--survey", 2)
        self.assertEqual(data["totals"]["surveyRecords"], 1)
        entry = data["survey"]["stages"][0]
        self.assertEqual(entry["observer"], s["observer"])
        self.assertIsNone(entry["context"])
        self.assertEqual(entry["questName"], "Initial quest")
        self.assertEqual(entry["region"], "Initial region")
        self.assertEqual(entry["entryAreas"], [[400, None, 500, 20], [10, 5, 20, 60]])
        self.assertEqual(entry["entryKeys"], [1, "ridge"])
        self.assertFalse(entry["areasLimited"])
        self.assertEqual(data["surveys"][0]["stages"][0]["name"], "Initial quest")
        self.assertIsNone(entry["examples"][0]["zone"])
        code, out, _ = invoke("ia", "research", "--survey", "2")
        self.assertEqual(code, 0)
        for term in ("0.7.18", "Initial quest", "East bank", "First observer XYZ [4, 0, 12]",
                     "Last observer XYZ [6, 2, 18]", "57951 ms"):
            self.assertIn(term, out)

    def test_endpoints_reject_malformed_timing_counts_and_geometry_before_writes(self):
        self.journal.write_text(history.BASE, encoding="utf8")
        self.cli("--journal", self.journal)
        before = self.db.read_bytes()
        for old,new in [('addonVersion="0.7.18"', 'addonVersion="private-unit"'),
                        ("ageMs=125", "ageMs=350"), ("ageMs=125", "ageMs=1.2"),
                        ("elapsedMs=57951", "elapsedMs=60000"), ("elapsedMs=0", "elapsedMs=58000"),
                        ("samples=3", "samples=1"), ("samples=3", "samples=false"),
                        ("changedMarker=true", "changedMarker=false"),
                        ("x=4,y=0,z=12,mx=10", "x=7,y=0,z=12,mx=10"),
                        ("x=4,y=0,z=12,mx=10", "x=4,y=2,z=12,mx=10"),
                        ("x=4,y=0,z=12,mx=10", "x=4,y=0,z=12,mx=16"),
                        ('key="ridge"', "key=1"), ("areas={{", "areasLimited=1,areas={{"),
                        ("key=1,x=400", "key=1,x=false"), ("done=1,health=300", "done=12,health=300"),
                        ("health=422", "health=0"), ("health=422", "health=99"),
                        ("healthMax=500,place", "other=500,place"), ("x=6,y=2,z=18", "x=6,z=18"),
                        ("elapsed=60,windowSeconds", "elapsed=45,windowSeconds")]:
            with self.subTest(old=old, new=new):
                self.journal.write_text(WINDOW.replace(old, new, 1), encoding="utf8")
                self.cli("--journal", self.journal, error=True)
                self.assertEqual(before, self.db.read_bytes())

    def test_timed_stop_cannot_precede_an_observer_and_single_sample_is_not_copied(self):
        text = WINDOW.replace('stop="time_limit"', 'stop="off"').replace('elapsed=60,', 'elapsed=12,')
        self.journal.write_text(text, encoding="utf8")
        self.cli("--journal", self.journal, error=True)
        # A single accepted sample is not a time series.
        head, tail = text.split(",\n    last={")
        single = head.replace("samples=3", "samples=1").replace("changedMarker=true,", "") + "}," + tail.split("}},", 1)[1]
        self.journal.write_text(single, encoding="utf8")
        record = self.cli("--journal", self.journal, "--survey", 1)["survey"]
        self.assertEqual(record["stages"][0]["observer"]["samples"], 1)
        self.assertIsNone(record["stages"][0]["observer"]["last"])
        self.assertEqual(record["cost"]["elapsed"], 12)

    def test_summary_shares_validation_and_omits_location_names_and_points(self):
        from scripts.ia_field.history import load_survey
        from rift_taxi.ia.catalog import Catalog
        with Catalog(self.root/"private.db") as db:
            info = load_survey(db, WINDOW.encode(), "synthetic")
            observer = info["coverage"][0]["observer"]
            self.assertEqual(observer, dict(samples=3, firstMs=0, lastMs=57951, areas=2, limited=False))
            for private in ("East bank", "Initial region", "Initial quest", "Cliffs", "Guard", "secretID"):
                self.assertNotIn(private, str(info))
            with self.assertRaises(ValueError):
                load_survey(db, WINDOW.replace("ageMs=125", "ageMs=350").encode(), "synthetic")
            self.assertFalse(any(db.counts().values()))
