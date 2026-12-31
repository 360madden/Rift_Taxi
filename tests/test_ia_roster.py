"""Synthetic roster receipts through the real bounded IA readers.

Run python -B -m unittest discover -s tests -p test_ia_roster.py.
No Lua runtime, client or recorded player files. The installed wheel
tests separately check that survey.lua emits this same literal format.
The only writable catalog lives in a disposable directory.
"""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi.ia import installation, journal, survey, survey_record
from rift_taxi.ia.catalog import Catalog, Origin
from test_console import invoke


BASE = '{kind="baseline",state="complete",player=0,strings=0,numeric=0,other=0}'
COMPARE = BASE.replace("baseline", "comparison")
SCENE = ('{zone="z0000000000000001",quest="q0000000000000002",slot=1,label="Kill guards",'
         'rows=0,named=0,sweeps=1,candidate=0,distant=0,roster={%s}}')


def book(*calls, lists=1, comparisons=0, errors=0, sweeps=1):
    """Use inert bytes so sparse numeric keys, booleans and floats reach the real grammar."""
    scene = (SCENE % ",".join(calls)).replace("sweeps=1", f"sweeps={sweeps}")
    return ('RiftTaxiJournal={version=2,player={id="test",name="Owner",shard="World"},'
            'discovery={version=1,rows={},stats={lists=%s,comparisons=%s,errors=%s},'
            'stages={%s}}}' % (lists, comparisons, errors, scene)).encode()


def inspect(raw):
    origin = Origin("survey", "1185", hashlib.sha256(raw).hexdigest(), "local only")
    return survey.inspect_survey(journal.literal(raw), origin)


class RosterTests(unittest.TestCase):
    def test_archive_replay_and_terminal_keep_the_issue_order(self):
        # A comparison can see a different shape than its baseline. A
        # partial numeric prefix must never become an exact list size.
        raw = book(BASE.replace("numeric=0", "numeric=130"),
                   COMPARE.replace("complete", "partial").replace("numeric=0", "numeric=32"),
                   lists=2, comparisons=1)
        with tempfile.TemporaryDirectory() as folder, patch.object(
                installation, "run_directory", return_value=Path(folder)/"ia-runs"):
            path = Path(folder)/"study.lua"
            path.write_bytes(raw)
            args = ("ia", "research", "--journal", str(path), "--survey", "1")
            code, text, err = invoke(*args)
            self.assertEqual((code, err), (0, ""), text)
            self.assertIn("130 numeric keys", text)
            self.assertIn("partial", text)
            self.assertIn("32", text)
            self.assertLess(text.index("baseline"), text.index("comparison"))
            self.assertEqual(invoke(*args, "--check")[0], 0)

    def test_the_five_zero_row_cases_survive_both_readers(self):
        # A high count has to survive a chunk boundary. Never infer the
        # list size from sweeps, detail calls or only the first visited key.
        for player, number, label in ((0, 0, "empty"), (1, 0, "player only"), (0, 1, "1 numeric key"),
                                      (1, 1, "player + 1 numeric key"), (0, 130, "130 numeric keys")):
            with self.subTest(label=label):
                row = BASE.replace("player=0", f"player={player}").replace("numeric=0", f"numeric={number}")
                raw = book(row.replace("other=0", 'other=0,id="private",shape="forged"'))
                result, pending = inspect(raw)
                scene, = result["coverage"]
                self.assertIn("roster", scene)
                self.assertEqual(scene["roster"], [dict(kind="baseline", state="complete", player=player,
                                                        numeric=number, strings=0, other=0, shape=label)])
                self.assertFalse(scene["rosterLimited"])
                self.assertEqual(scene["search"], "no_rows")
                self.assertEqual(pending, [])
                _, _, private = survey_record.extract(journal.literal(raw), hashlib.sha256(raw).hexdigest())
                self.assertEqual(private["stages"][0]["roster"], scene["roster"])
                self.assertNotIn("private", str(private))

    def test_legacy_unknown_and_unattempted_are_distinct_from_empty(self):
        raw = book(lists=0, sweeps=0)
        prior = inspect(raw.replace(b",roster={}", b""))[0]["coverage"][0]
        self.assertNotIn("roster", prior)
        self.assertNotIn("rosterLimited", prior)
        fresh = inspect(raw)[0]["coverage"][0]
        self.assertEqual(fresh.get("roster"), [])
        self.assertEqual(fresh["search"], prior["search"])

    def test_no_shape_for_failed_or_unfinished_walks(self):
        # A successful comparison may finish before its own baseline.
        # Preserve issuance order even for explicitly keyed saved tables.
        raw = book("[3]="+COMPARE, "[1]="+BASE.replace("complete", "failed"),
                   "[2]="+BASE.replace("complete", "partial").replace("strings=0", "strings=64"),
                   lists=3, errors=1, comparisons=1, sweeps=0)
        stage = inspect(raw)[0]["coverage"][0]
        self.assertIn("roster", stage)
        a, b, c = stage["roster"]
        self.assertEqual([a["state"], b["state"], c["state"]], ["failed", "partial", "complete"])
        self.assertNotIn("shape", a)
        self.assertNotIn("shape", b)
        self.assertEqual(b["strings"], 64)
        self.assertEqual((c["kind"], c["shape"]), ("comparison", "empty"))

    def test_comparison_failure_spends_one_attempt_but_no_successful_comparison(self):
        # Only equality with the observer is known. Another string key
        # may belong to another player. It cannot establish NPC status.
        raw = book(BASE.replace("strings=0", "strings=1"), COMPARE.replace("complete", "failed"),
                   lists=2, errors=1)
        first, second = inspect(raw)[0]["coverage"][0]["roster"]
        self.assertEqual(first["shape"], "1 other string key")
        self.assertEqual(second["state"], "failed")
        self.assertNotIn("shape", second)

    def test_rollover_is_required_to_explain_missing_lists_without_a_limit(self):
        # The 16-scene journal can roll independently of the roster
        # limit. A complete unwrapped save must account for every call.
        raw = book(BASE, lists=2)
        with self.assertRaises(ValueError):
            inspect(raw)
        retained = (SCENE % BASE).encode()
        wrapped = book(BASE, lists=17).replace(b"stages={", b"stages={"+(retained+b",")*15)
        self.assertEqual(len(inspect(wrapped)[0]["coverage"]), 16)
        for bad in (b"15", b"16", b"16.5"):
            with self.subTest(resets=bad), self.assertRaises(ValueError):
                inspect(wrapped.replace(b"stats={", b"stats={resets="+bad+b","))
        with self.assertRaises(ValueError):
            inspect(book(BASE).replace(b"stats={", b"stats={resets=2,"))

    def test_selected_membership_cannot_come_from_failed_or_empty_lists(self):
        # A selected string ID can be known by direct lookup before
        # the traversal reaches it. A partial prefix can lack that ID.
        add = (b'partial=0,detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,'
               b'noZone=0,wrongZone=0,unnamed=0,namedNoZone=0,namedWrongZone=0},'
               b'selection={checks=1,listed=1,hints=0,listedHints=0,requests=0,sameName=0,noZone=0},')
        raw = book(BASE, sweeps=0).replace(b"roster=", add+b"roster=").replace(b"stats={", b"stats={batches=0,")
        with self.assertRaises(ValueError):
            inspect(raw)
        with self.assertRaises(ValueError):
            inspect(raw.replace(b"complete", b"failed").replace(b"errors=0", b"errors=1").replace(
                b"listed=1", b"listed=0"))
        self.assertEqual(inspect(raw.replace(b"complete", b"partial"))[0]["coverage"][0]["selection"]["listed"], 1)

    def test_unscannable_or_incomplete_membership_cannot_create_a_failed_site(self):
        # One usable name from a bystander or event cannot vouch for
        # keys the scanner skipped. Retain independent actual matches.
        def named(data):
            return data.replace(b"rows=0,named=0", b"rows=1,named=1")

        normal = BASE.replace("strings=0", "strings=1")
        baseline = named(book(normal))
        self.assertEqual(inspect(baseline)[0]["coverage"][0]["search"], "no_candidate")
        for raw in (book(normal.replace("numeric=0", "numeric=1")),
                    book(normal.replace("other=0", "other=1")),
                    book(normal, COMPARE.replace("complete", "partial"), lists=2, comparisons=1),
                    book(BASE)):
            result, pending = inspect(named(raw))
            self.assertEqual(result["coverage"][0]["search"], "inconclusive")
            self.assertFalse(pending)
            positive = inspect(named(raw).replace(b"candidate=0", b"candidate=1"))
            self.assertEqual(positive[0]["coverage"][0]["search"], "observed_match")

    def test_limit_and_eviction_keep_lower_bounds_only(self):
        # Later scenes can evict older list attempts from the 16-slot
        # ring. A prefix marked limited implies at least one more call.
        rows = [BASE.replace("strings=0", "strings=1")]*12
        raw = book(*rows, lists=17).replace(b"roster=", b"rosterLimited=true,roster=")
        raw = raw.replace(b"rows=0,named=0", b"rows=1,named=1")
        result, pending = inspect(raw)
        stage, = result["coverage"]
        self.assertIn("roster", stage)
        self.assertEqual(len(stage["roster"]), 12)
        self.assertTrue(stage["rosterLimited"])
        self.assertEqual(stage["search"], "inconclusive")
        self.assertFalse(pending)
        with self.assertRaises(ValueError):
            inspect(raw.replace(b"lists=17", b"lists=12"))

    def test_malformed_evidence_is_rejected_before_writing_catalog(self):
        # Queue a valid rejection first. A corrupt secondary scene must
        # roll back the whole import, even with a plausible first row.
        reject = (b'rows={{zone="z0000000000000001",quest="q0000000000000002",'
                  b'slot=1,label="Kill guards",reason="spelling",name="Example"}},last=1')
        good = book(BASE).replace(b"rows={}", reject)
        self.assertEqual(inspect(good)[1][0][0], "reject")
        invalid = [book(BASE.replace(key, bad)) for key, bad in (
            ("player=0", "player=2"), ("strings=0", "strings=true"), ("numeric=0", "numeric=-1"),
            ("other=0", "other=0.5"), ("other=0", "missing=0"), ("baseline", "invalid"),
            ("complete", "stopped"), ("numeric=0", "numeric=1e15"))]
        invalid.extend([
            book(BASE, BASE), book("[2]="+BASE), book(*([BASE]*13), lists=13),
            book(BASE.replace("complete", "partial")), book(BASE.replace("complete", "failed"), sweeps=0),
            book(BASE.replace("complete", "failed").replace("numeric=0", "numeric=1"), errors=1, sweeps=0),
            book(COMPARE, comparisons=1, sweeps=0), book(BASE, COMPARE, lists=2),
            book(BASE, lists=1, comparisons=1), book(BASE, lists="1.5"),
            book(BASE).replace(b"roster=", b"rosterLimited=true,roster="),
            book(BASE).replace(b"roster=", b"rosterLimited=1,roster="),
            book(BASE).replace(b"roster=", b"rosterLimited=true,unused="),
            book(BASE).replace(b"stages={", b"stages={"+(SCENE % BASE).encode()+b","),
        ])
        with tempfile.TemporaryDirectory() as folder, Catalog(Path(folder)/"test.db") as db:
            for raw in invalid:
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    survey.load_survey(db, raw.replace(b"rows={}", reject), "1185")
            self.assertFalse(any(db.counts().values()))
