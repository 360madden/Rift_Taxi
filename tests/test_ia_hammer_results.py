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

    def test_outcome_review_is_never_an_alternate_import_or_live_entry(self):
        for args in (("--sync",), ("--check",), ("--folder", str(self.root)),
                     ("--journal", str(self.journal)), ("--report", str(self.root/"new.html")),
                     ("--stage", "1"), ("--case", "1"), ("--start",)):
            self.check(False, *args, error=True)
        self.assertEqual(list(self.root.iterdir()), [self.journal])
        self.assertEqual(invoke("ia", "research", "--outcome", "--json")[0], 2)
