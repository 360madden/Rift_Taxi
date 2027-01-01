"""A private, source-bound outcome review of a real-format cumulative journal."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_console import invoke
from test_ia_research import BASE, ENDPOINTS
from rift_taxi.ia import installation, trial


def saved():
    first = BASE.split("completions={")[1].split("},\nturnIns=")[0]
    first = first.replace("source=", ENDPOINTS+"source=")
    second = first.replace("1782215000", "1782215060").replace("844.5", "904.5")
    return BASE[:BASE.index("completions=")]+"completions={"+first+","+second+"}}"


class OutcomeTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.journal = self.root/"private-file.lua"
        self.notes = self.root/"notes.json"
        self.journal.write_bytes(saved().encode())
        self.digest = hashlib.sha256(self.journal.read_bytes()).hexdigest()
        for module, key in ((installation, "run_directory"), (trial, "execute"), (trial, "read_current")):
            self.enterContext(patch.object(module, key, side_effect=AssertionError(key)))
        self.data = dict(snapshot=self.digest, first=1, last=2, bars=[[34, 90, 100], [35, 60, 120]],
                         receipts=[dict(event=1, evidence="denied", notice=True),
                                   dict(event=2, evidence="reward", xp=25)])

    def check(self, notes=False, *extra, error=False):
        path = ()
        if notes:
            if notes is not True:
                self.notes.write_text(json.dumps(notes), encoding="utf8")
            path = (str(self.notes),)
        code, out, err = invoke("ia", "research", "--journal", str(self.journal),
                                "--outcome", *path, *extra, "--json")
        self.assertEqual((code, err), (2 if error else 0, ""), out[:300])
        for field in ("secretID", "private-unit", "private-file", "Demo", "World", str(self.root)):
            self.assertNotIn(field, out)
        return json.loads(out)

    def test_journal_only_describes_shared_events_and_locations_without_creating_archive(self):
        data = self.check()
        self.assertEqual(data["snapshot"], self.digest)
        self.assertFalse(data["gameInputSent"])
        self.assertEqual(data["scope"], "journal")
        self.assertEqual([e["event"] for e in data["events"]], [1, 2])
        self.assertEqual(data["events"][1]["feet"], [23, -9, 1])
        self.assertEqual(data["events"][0]["objectiveHits"], 0)
        self.assertEqual(data["events"][0]["name"], "Camp")
        self.assertNotIn("credit", data)
        self.assertEqual(list(self.root.iterdir()), [self.journal])

    def test_recent_ia_death_survives_a_quest_change_without_becoming_credit(self):
        field = 'zone="z0000000100000002"'
        city = 'zone="z0000000100000003"'
        note = ('at=924,recovery={afterIA={' + field + ',at=905,quest="q0000000300000004",slot="3",'
                'health=125000,healthMax=125000,x=2,y=1,z=3},returnedHurt={' + city +
                ',at=910,health=870,healthMax=1000},down={' + city +
                ',at=922,health=0,healthMax=1000,location="Town",x=30,y=10,z=25}},')
        self.journal.write_text(saved().replace("player=", note+"player="), encoding="utf8")
        report = self.check()
        self.assertEqual(len(report["events"]), 2)
        self.assertNotIn("credit", report)
        incident = report["postIADeath"]
        self.assertEqual(incident["afterIA"]["slot"], "3")
        self.assertEqual(incident["afterIA"]["feet"], [2, 1, 3])
        self.assertEqual(incident["down"]["feet"], [30, 10, 25])
        self.assertEqual(incident["down"]["location"], "Town")
        self.assertEqual(incident["returnedHurt"]["health"], 870)
        self.assertNotIn("home", incident)
        code, text, _ = invoke("ia", "research", "--journal", str(self.journal), "--outcome")
        self.assertEqual(code, 0)
        self.assertIn("17.0 s", text)
        self.assertIn("Town", text)
        for old, new in (("at=905", "at=890"), ("at=910", "at=923"), ("at=922", "at=925"),
                         ("health=0", "health=1"), ("health=870", "health=1000"), ("x=30", "junk=30"),
                         ("q0000000300000004", "invalid"), ("Town", "hidden\\nline"),
                         ("slot=\"3\"", "slot=false"), (city, field)):
            with self.subTest(old=old):
                self.journal.write_text(saved().replace("player=", note.replace(old, new)+"player="),
                                        encoding="utf8")
                self.check(error=True)
        # Older records can describe a death with an active quest.
        self.journal.write_text(saved().replace("player=", "recovery={down={at=3}},player="), encoding="utf8")
        self.assertNotIn("postIADeath", self.check())

    def test_measured_xp_independent_from_a_paid_quest_a_denial_and_the_chain(self):
        data = self.check(self.data)
        self.assertEqual(data["scope"], "observed window")
        book = data["credit"]
        self.assertEqual([e["credit"] for e in book["events"]], ["denied", "confirmed"])
        self.assertEqual(book["questsCompleted"], 2)
        self.assertEqual(book["questsCredited"], 1)
        self.assertTrue(book["events"][0]["participationNotice"])
        self.assertIsNone(book["personalActions"])
        self.assertIsNone(book["events"][0]["personalActions"])
        self.assertFalse(book["chainCompleted"])
        self.assertEqual((book["xpGained"], book["xpAttributed"], book["xpUnassigned"]), (70, 25, 45))
        final = dict(self.data, finale=dict(event=2, evidence="unknown"))
        self.assertTrue(self.check(final)["credit"]["chainCompleted"])
        self.assertFalse(self.check(final)["credit"]["chainCredited"])
        final["finale"] = dict(event=2, evidence="reward", xp=40)
        data = self.check(final)
        self.assertTrue(data["credit"]["chainCredited"])
        self.assertEqual(data["credit"]["xpUnassigned"], 5)
        self.assertEqual(data["credit"]["terminalQuestXP"], 25)
        code, out, err = invoke("ia", "research", "--journal", str(self.journal),
                                "--outcome", str(self.notes), width=54)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("70", out)
        self.assertIn("confirmed", out)
        self.assertLessEqual(max(map(len, out.splitlines())), 54)

    def test_repeated_key_selects_only_one_occurrence_and_handles_multiple_level_ups(self):
        notes = dict(self.data, first=2, bars=[[34, 90, 100], [35, 60, 120], [36, 20, 150]],
                     receipts=[dict(event=2, evidence="cache")])
        scoped = self.check(notes)
        self.assertEqual([e["event"] for e in scoped["events"]], [2])
        self.assertEqual(scoped["credit"]["xpGained"], 150)
        self.assertEqual(scoped["credit"]["xpUnassigned"], 150)
        self.assertIsNone(scoped["credit"]["events"][0]["xp"])
        for bars in ([], [[34, 90, 100]], [[34, 90, 100], [36, 20, 150]],
                     [[34, 90, 100], [34, 80, 100], [35, 58, 120]]):
            self.assertIsNone(self.check(dict(notes, bars=bars))["credit"]["xpGained"])

    def test_invalid_overlap_unknown_receipt_or_colliding_foreign_notes_fail_closed(self):
        for change in (dict(snapshot="0"*64), dict(first=3), dict(last=True), dict(last=3),
                       dict(unknown=1), dict(bars=[[1, 99, 2]]),
                       dict(finale=dict(event=1, evidence="reward", xp=4)),
                       dict(receipts=self.data["receipts"]*2),
                       dict(receipts=[dict(event=1, evidence="denied", xp=2)]),
                       dict(receipts=[dict(event=1, evidence="notice")]),
                       dict(receipts=[dict(event=2, evidence="reward", xp=True)]),
                       dict(receipts=[dict(event=2, evidence="cache", xp=5)]),
                       dict(receipts=[dict(event=0, evidence="denied")]),
                       dict(receipts=[dict(event=True, evidence="reward", xp=5)])):
            with self.subTest(change=change):
                self.check(dict(self.data, **change), error=True)
        self.notes.write_text('{"first":1,"first":2}', encoding="utf8")
        self.check(True, error=True)
        self.journal.write_bytes(self.journal.read_bytes()+b"\n")
        self.check(self.data, error=True)

    def test_duplicate_or_reverse_chronology_cannot_form_a_run(self):
        for tampered in (saved().replace("1782215060", "1782214000"),
                         saved().replace("1782215060", "1782215000").replace("904.5", "844.5")):
            self.journal.write_bytes(tampered.encode())
            self.check(dict(self.data, snapshot=hashlib.sha256(tampered.encode()).hexdigest()), error=True)

    def test_measured_window_includes_waiting_and_counts_a_shared_interval_only_once(self):
        # The observed times are 5000 and 5060. Both are in the middle
        # interval, inclusive of its right endpoint. That gain includes
        # a level-up and need not be the listed quest award.
        notes = dict(self.data, barTimes=[1782214900, 1782214990, 1782215060, 1782215080],
                     bars=[[34, 90, 100], [34, 95, 100], [35, 40, 120], [35, 60, 120]])
        data = self.check(notes)
        timed = data["timing"]
        self.assertEqual(timed["seconds"], 180)
        self.assertEqual(timed["xpPerMinute"], 23.33)
        self.assertEqual(timed["finishIntervals"], 1)
        self.assertEqual(timed["finishSeconds"], 70)
        self.assertEqual(timed["xpInFinishIntervals"], 45)
        self.assertEqual(timed["xpOutsideFinishIntervals"], 25)
        self.assertEqual(timed["eventsWithoutTime"], [])
        self.assertEqual([p["events"] for p in timed["intervals"]], [[], [1, 2], []])
        self.assertEqual([p["gain"] for p in timed["intervals"]], [5, 45, 20])
        self.assertEqual(data["credit"], self.check(self.data)["credit"])
        # The ordinary text report exposes the same net rate and scope.
        self.check(notes)
        code, out, err = invoke("ia", "research", "--journal", str(self.journal),
                                "--outcome", str(self.notes))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("23.33", out)
        self.assertIn("XP per minute", out)
        self.assertIn("can include other XP", out)

    def test_boundary_warning_shifts_all_finishes_together_and_preserves_net_gain(self):
        # One shared second is also the last bar before the visible change
        # of quest. A one-second offset moves the finish to a different bar.
        notes = dict(self.data, first=2, receipts=[], barTimes=[1782215038, 1782215060, 1782215066, 1782215200],
                     bars=[[36, 100, 9000], [36, 166, 9000], [36, 2121, 9000], [36, 6501, 9000]])
        report = self.check(notes)
        timing = report["timing"]
        self.assertEqual(timing["xpInFinishIntervals"], 66)
        self.assertEqual(timing["clockSensitivity"], dict(events=[2], earlierXP=66, laterXP=1955,
                                                          earlierCoverage=True, laterCoverage=True))
        self.assertEqual(report["credit"]["xpGained"], 6401)
        self.assertEqual(report["credit"]["questsCredited"], 0)
        code, text, _ = invoke("ia", "research", "--journal", str(self.journal),
                               "--outcome", str(self.notes), width=60)
        self.assertEqual(code, 0)
        self.assertIn("one second", text)
        self.assertIn("1955", text)
        self.assertIn("Unconfirmed", text)
        self.assertLessEqual(max(map(len, text.splitlines())), 60)
        # The event stays in the same interval. No warning is needed.
        notes["barTimes"][1] -= 2
        self.assertNotIn("clockSensitivity", self.check(notes)["timing"])

    def test_time_shift_never_borrows_a_finish_from_another_window(self):
        late = dict(self.data, first=2, receipts=[], barTimes=[1782215000, 1782215060])
        timing = self.check(late)["timing"]
        # Moving earlier finish 1 forward would include an unselected
        # event. Moving finish 2 forward would also lose a selected one.
        self.assertEqual(timing["clockSensitivity"], dict(events=[1, 2], earlierXP=70, laterXP=None,
                                                          earlierCoverage=True, laterCoverage=False))
        self.assertEqual(timing["intervals"][0]["events"], [2])
        self.assertEqual(timing["xpPerMinute"], 70)
        r = self.check(dict(late, bars=[[34, 90, 100], [36, 80, 130]]))
        self.assertIsNone(r["timing"]["clockSensitivity"]["earlierXP"])

    def test_two_finishes_cannot_double_count_shifted_bars(self):
        notes = dict(self.data, barTimes=[1782214900, 1782215000, 1782215090],
                     bars=[[34, 90, 100], [34, 95, 100], [35, 60, 120]])
        timing = self.check(notes)["timing"]
        self.assertEqual(timing["xpInFinishIntervals"], 70)
        self.assertEqual(timing["clockSensitivity"]["laterXP"], 65)
        self.assertEqual(timing["clockSensitivity"]["events"], [1])

    def test_invalid_time_bounds_cannot_reassign_an_event_or_omit_it_from_coverage(self):
        self.assertNotIn("timing", self.check(self.data))
        for times in ([], [1782214900], "bad", None, [1782214900, True], [1, 1],
                      [1782215000, 1782215100], [1782214900, 1782215059], [1782214900, 1782214899],
                      [1782214900, 1782215100.5], [0, 1782215100], [1782214900, 253402300800]):
            with self.subTest(times=times):
                self.check(dict(self.data, barTimes=times), error=True)
        for first, last in [(1, 1), (2, 2)]:
            self.check(dict(self.data, first=first, last=last, receipts=[],
                            barTimes=[1782214900, 1782215100]), error=True)
        # Selecting just the last interval keeps the source event number.
        late = self.check(dict(self.data, first=2, receipts=[], barTimes=[1782215000, 1782215100]))
        self.assertEqual(late["timing"]["intervals"][0]["events"], [2])

    def test_simultaneous_finishes_do_not_duplicate_the_xp_or_a_finale(self):
        body = saved().replace("1782215060", "1782215000").encode()
        self.journal.write_bytes(body)
        notes = dict(self.data, snapshot=hashlib.sha256(body).hexdigest(),
                     barTimes=[1782214999, 1782215000, 1782215010],
                     bars=[[34, 90, 100], [34, 95, 100], [35, 60, 120]],
                     finale=dict(event=2, evidence="reward", xp=20))
        result = self.check(notes)
        self.assertEqual(result["credit"]["xpAttributed"], 45)
        self.assertEqual(result["credit"]["xpGained"], 70)
        self.assertEqual(result["timing"]["xpInFinishIntervals"], 5)
        self.assertEqual(result["timing"]["xpOutsideFinishIntervals"], 65)
        self.assertEqual(result["timing"]["finishSeconds"], 1)
        self.assertEqual(result["timing"]["intervals"][0]["events"], [1, 2])
        self.assertEqual(result["timing"]["intervals"][1]["events"], [])
        self.check(dict(notes, barTimes=[1782214999, 1782215000, 1782215000]), error=True)

    def test_missing_or_reversed_bars_never_produce_an_invented_rate(self):
        notes = dict(self.data, barTimes=[1782214900, 1782215100])
        for bars in ([[34, 90, 100], [36, 60, 120]], [[34, 90, 100], [34, 85, 100]]):
            timed = self.check(dict(notes, bars=bars))["timing"]
            self.assertIsNone(timed["xpPerMinute"])
            self.assertIsNone(timed["xpInFinishIntervals"])
        flat = self.check(dict(notes, bars=[[34, 90, 100]]*2, receipts=[]))["timing"]
        self.assertEqual(flat["xpPerMinute"], 0)
        self.assertEqual(flat["xpInFinishIntervals"], 0)

    def test_missing_server_clock_preserves_rate_but_leaves_the_split_unknown(self):
        altered = saved().replace("serverTime=1782215000,", "").encode()
        self.journal.write_bytes(altered)
        data = self.check(dict(self.data, snapshot=hashlib.sha256(altered).hexdigest(),
                               barTimes=[1782214900, 1782215100]))
        timed = data["timing"]
        self.assertEqual(timed["xpPerMinute"], 21)
        self.assertEqual(timed["eventsWithoutTime"], [1])
        self.assertIsNone(timed["finishSeconds"])
        self.assertIsNone(timed["xpInFinishIntervals"])
        self.assertIsNone(timed["xpOutsideFinishIntervals"])
        self.assertEqual(timed["intervals"][0]["events"], [2])

    def test_outcome_review_is_never_an_alternate_import_or_live_entry(self):
        for args in (("--sync",), ("--check",), ("--folder", str(self.root)),
                     ("--journal", str(self.journal)), ("--report", str(self.root/"new.html")),
                     ("--stage", "1"), ("--case", "1"), ("--start",)):
            self.check(False, *args, error=True)
        self.assertEqual(list(self.root.iterdir()), [self.journal])
        self.assertEqual(invoke("ia", "research", "--outcome", "--json")[0], 2)
