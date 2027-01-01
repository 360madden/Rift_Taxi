"""Compare bracketing, player-owned journal copies without accessing a live client."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_console import invoke
from test_ia_hammer_results import saved
from rift_taxi.ia import installation, trial


def sample(*indices, name="Demo", comment=""):
    header, text = saved().split("completions={")
    row = text.split("},{")[0]+"}"
    header = header.replace('name="Demo"', f'name="{name}"')
    # Every event has the same title and key. Only the occurrence differs.
    entries = [row.replace("1782215000", str(1782215000+i)).replace("844.5", str(844.5+i))
               for i in indices]
    return (header+"completions={"+",".join(entries)+"}}"+comment).encode()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class JournalWindowTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before = self.root/"before.lua"
        self.after = self.root/"after.lua"
        self.note = self.root/"notes.json"
        self.before.write_bytes(sample(0))
        self.after.write_bytes(sample(0, 10, 20))
        for module, name in ((installation, "run_directory"), (trial, "execute"), (trial, "read_current")):
            self.enterContext(patch.object(module, name, side_effect=AssertionError(name)))

    def compare(self, notes=None, *args, error=False):
        extra = ()
        if notes is not None:
            self.note.write_text(json.dumps(notes), encoding="utf8")
            extra = (str(self.note),)
        code, text, err = invoke("ia", "research", "--journal", str(self.after),
                                 "--since-journal", str(self.before), "--outcome", *extra, *args, "--json")
        self.assertEqual((code, err), (2 if error else 0, ""), text[:320])
        for word in ("secretID", "private-unit", "before.lua", "after.lua", "Demo", "World", str(self.root)):
            self.assertNotIn(word, text)
        return json.loads(text)

    def notes(self):
        return dict(baseline=sha(self.before), snapshot=sha(self.after),
                    bars=[[36, 100, 5000], [36, 885, 5000], [36, 2300, 5000]],
                    barTimes=[1782215001, 1782215015, 1782215061])

    def test_exclude_earlier_history_and_preserve_event_numbers_for_receipts(self):
        event_data = self.compare()
        self.assertFalse(event_data["gameInputSent"])
        self.assertEqual(event_data["snapshot"], sha(self.after))
        self.assertEqual(event_data["baseline"], sha(self.before))
        self.assertEqual(event_data["retained"], 1)
        self.assertNotIn("credit", event_data)
        self.assertEqual([e["event"] for e in event_data["events"]], [2, 3])
        data = self.compare(dict(self.notes(), receipts=[dict(event=2, evidence="cache")],
                                 finale=dict(event=3, evidence="reward", xp=1900)))
        self.assertEqual(data["credit"]["questsCompleted"], 2)
        self.assertEqual(data["credit"]["questsCredited"], 1)
        self.assertTrue(data["credit"]["chainCredited"])
        self.assertEqual(data["credit"]["xpUnassigned"], 300)
        self.assertEqual(data["timing"]["intervals"][1]["events"], [3])
        self.assertEqual(set(self.root.iterdir()), {self.before, self.after, self.note})

    def test_gains_without_a_new_shared_event_never_imply_any_quest_or_finale(self):
        self.after.write_bytes(sample(0, comment="\n"))
        self.assertEqual(self.compare()["events"], [])
        data = self.compare(self.notes())
        book = data["credit"]
        self.assertEqual((book["questsCompleted"], book["questsCredited"], book["questsDenied"]), (0, 0, 0))
        self.assertEqual((book["xpGained"], book["xpAttributed"], book["xpUnassigned"]), (2200, 0, 2200))
        self.assertEqual((book["chainCompleted"], book["chainCredit"]), (False, "unknown"))
        self.assertIsNone(book["personalActions"])
        self.assertEqual(data["events"], book["events"])
        timing = data["timing"]
        self.assertEqual(timing["xpPerMinute"], 2200)
        self.assertEqual(timing["xpInFinishIntervals"], 0)
        self.assertEqual(timing["xpOutsideFinishIntervals"], 2200)
        code, out, err = invoke("ia", "research", "--journal", str(self.after), "--since-journal",
                                str(self.before), "--outcome", str(self.note), width=56)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("No new shared completion", out)
        self.assertIn("2200", out)
        self.assertLessEqual(max(map(len, out.splitlines())), 56)
        for change in (dict(receipts=[dict(event=1, evidence="cache")]),
                       dict(finale=dict(event=1, evidence="reward", xp=400))):
            self.compare(dict(self.notes(), **change), error=True)

    def test_empty_baseline_and_missing_or_rolled_over_bars(self):
        self.before.write_bytes(sample())
        self.assertEqual(len(self.compare()["events"]), 3)
        self.after.write_bytes(sample(comment="\n"))
        self.assertIsNone(self.compare(dict(snapshot=sha(self.after), baseline=sha(self.before)))["credit"]["xpGained"])
        notes = dict(self.notes(), bars=[[35, 80, 100], [36, 20, 170], [37, 5, 200]])
        self.assertEqual(self.compare(notes)["credit"]["xpGained"], 195)
        notes["bars"][1][0] = 38
        self.assertIsNone(self.compare(notes)["timing"]["xpPerMinute"])
        self.after.write_bytes(sample(*range(128)))
        self.compare(error=True)

    def test_ring_rollover_needs_a_contiguous_suffix_and_a_retained_anchor(self):
        self.before.write_bytes(sample(*range(128)))
        self.after.write_bytes(sample(*range(3, 131)))
        data = self.compare()
        self.assertEqual(data["retained"], 125)
        self.assertEqual([e["event"] for e in data["events"]], [126, 127, 128])
        for rows in (range(128, 256), range(3, 129), [*range(3, 130), 0],
                     [*range(3, 126), 127, 126, 128, 129, 130]):
            self.after.write_bytes(sample(*rows))
            self.compare(error=True)

    def test_never_stitch_different_owners_disjoint_events_reordered_or_repeated_data(self):
        for before, after in ((sample(0), sample(0, 10, name="Other")),
                              (sample(name="Other"), sample(0)),
                              (sample(0), sample(20)), (sample(0), sample(0)),
                              (sample(0, 10), sample(0)), (sample(0), sample(0, 10, 10)),
                              (sample(10), sample(10, 0)), (sample(0, 10), sample(10, 20))):
            self.before.write_bytes(before)
            self.after.write_bytes(after)
            self.compare(error=True)

    def test_invalid_baseline_options_do_not_fall_through_to_import_or_change_scope(self):
        for bad in (dict(first=2, last=3), dict(baseline="0"*64), dict(snapshot="0"*64),
                    dict(receipts=[dict(event=1, evidence="denied")]),
                    dict(barTimes=[1782214999, 1782215015, 1782215061])):
            self.compare(dict(self.notes(), **bad), error=True)
        notes = self.notes()
        del notes["baseline"]
        self.compare(notes, error=True)
        for extra in (("--sync",), ("--check",), ("--journal", str(self.before))):
            self.compare(None, *extra, error=True)
        code, _, _ = invoke("ia", "research", "--journal", str(self.after),
                            "--since-journal", str(self.before), "--json")
        self.assertEqual(code, 2)
