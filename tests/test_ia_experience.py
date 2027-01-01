"""Net readings around an IA event remain different from a personal award."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_console import invoke
from test_ia_research import BASE
from rift_taxi.ia import installation, journal

SAMPLES = ('listed=42,pulses=3,first={at=842,accumulated=700,needed=1000},'
           'prior={at=843.25,accumulated=711,needed=1000},'
           'finish={at=844.5,accumulated=753,needed=1000},'
           'follow={at=846,accumulated=757,needed=1000},overlap=true')


def saved(fields=SAMPLES):
    return BASE.replace("started=842,", 'experience={'+fields+'},started=842,').encode()


def entry(fields=SAMPLES):
    return journal.evidence(saved(fields))[0][0][-1]


class ExperienceTests(TestCase):
    def test_optional_measurements_do_not_rekey_the_completion_or_reinterpret_older_books(self):
        old = journal.evidence(BASE.encode())[0][0]
        fresh = journal.evidence(saved())[0][0]
        self.assertEqual(old[:-1], fresh[:-1])
        self.assertNotIn("experience", old[-1])
        snap = fresh[-1]["experience"]
        self.assertEqual((snap["first"]["accumulated"], snap["finish"]["needed"]), (700, 1000))
        self.assertEqual((snap["listed"], snap["pulses"], snap["follow"]["at"]), (42, 3, 846))
        self.assertTrue(snap["overlap"])

    def test_ingest_rejects_impossible_or_unbound_bars(self):
        for part in ("first={at=841,accumulated=1,needed=5}",
                     "prior={at=845,accumulated=1,needed=5}",
                     "finish={at=844,accumulated=1,needed=5}",
                     "follow={at=844.5,accumulated=1,needed=5}",
                     "follow={at=848,accumulated=1,needed=5}",
                     "follow={at=846,accumulated=1,needed=5}",
                     "first={at=842,accumulated=9,needed=5}",
                     "first={at=842,accumulated=true,needed=5}",
                     "first={at=842,accumulated=1.5,needed=5}",
                     "first={at=842,accumulated=0,needed=0}",
                     "listed=-1", "pulses=0.1", "listed=1,reset=1", "listed=1,overlap=true",
                     'listed=1,personal="credited"', 'listed=1,first={at=842,accumulated=1,needed=2,id="u"}'):
            with self.subTest(part=part), self.assertRaises(ValueError):
                entry(part)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_a_later_snapshot_can_add_the_missing_follow_up_without_a_second_event(self):
        self.enterContext(patch.object(installation, "run_directory", return_value=self.root/"ia-runs"))
        copy = self.root/"sample.lua"
        archive = self.root/"ia-research.sqlite3"

        def index(body, *args, code=0):
            copy.write_bytes(body)
            status, out, err = invoke("ia", "research", "--journal", str(copy), *args, "--json")
            self.assertEqual((status, err), (code, ""), out[:240])

        # Optional observations are absent in older books. A save at the
        # event may have no follow-up yet. Both must remain verifiable.
        at_event = saved(SAMPLES.split(",follow=")[0])
        index(BASE.encode())
        index(at_event)
        index(saved())
        with closing(sqlite3.connect(archive.as_uri()+"?mode=ro", uri=True)) as db:
            [(row,)] = db.execute("SELECT body FROM events")
        self.assertEqual(json.loads(row).get("experience"), entry()["experience"])
        before = archive.read_bytes()
        for body in (saved(), BASE.encode(), at_event):
            index(body, "--check")
        index(saved(SAMPLES.replace("757", "758")), code=2)
        self.assertEqual(archive.read_bytes(), before)

    def review(self, fields=SAMPLES, *, notes=False, raw=False):
        copy = self.root/"private.lua"
        copy.write_bytes(saved(fields))
        cmd = ["ia", "research", "--journal", str(copy), "--outcome"]
        if notes:
            import hashlib
            key = hashlib.sha256(copy.read_bytes()).hexdigest()
            p = self.root/"notes.json"
            p.write_text(json.dumps(dict(snapshot=key, first=1, last=1,
                                         bars=[[34, 700, 1000], [34, 757, 1000]])), encoding="utf8")
            cmd.append(str(p))
        code, out, err = invoke(*cmd, *([] if raw else ["--json"]))
        self.assertEqual((code, err), (0, ""), out[:350])
        return out if raw else json.loads(out)

    def test_even_an_exact_match_is_a_bar_interval_never_automatic_credit(self):
        data = self.review(notes=True)
        m = data["events"][0]["experience"]
        self.assertEqual((m["observedXP"], m["latestXP"], m["laterXP"]), (53, 42, 4))
        self.assertEqual((m["listed"], m["pulses"]), (42, 3))
        self.assertTrue(m["overlap"])
        summary = data["credit"]
        self.assertEqual((summary["questsCredited"], summary["xpAttributed"]), (0, 0))
        self.assertEqual((summary["xpGained"], summary["xpUnassigned"]), (57, 57))
        self.assertEqual(summary["chainCredit"], "unknown")
        self.assertNotIn("credit", self.review())
        output = self.review(raw=True)
        self.assertIn("53 XP", output)
        self.assertIn("another IA", output)
        self.assertNotIn("secretID", output)

    def test_gaps_rollovers_and_reused_xp_thresholds_are_not_net_gains(self):
        examples = [
            (SAMPLES.replace("753", "11"), None, None, 746),
            (SAMPLES.replace("711", "650"), None, 103, 4),
            (SAMPLES.replace("753,needed=1000", "753,needed=1150"), None, None, None),
            (SAMPLES.replace("pulses=3", "pulses=3,reset=true"), None, None, 4),
            (SAMPLES+",lateReset=true", 53, 42, None),
            ("listed=0", None, None, None),
            ("first={at=842,accumulated=700,needed=1000},finish={at=844.5,accumulated=700,needed=1000}", 0, 0, None),
        ]
        for fields, a, b, c in examples:
            with self.subTest(fields=fields):
                measurement = self.review(fields)["events"][0]["experience"]
                self.assertEqual([measurement[k] for k in ("observedXP", "latestXP", "laterXP")], [a, b, c])
