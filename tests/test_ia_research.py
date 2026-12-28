"""Offline regression cases for private IA history and development replay.

Use temporary synthetic character journals, real Taxi frame validation and
the release-ledger fixtures. Never open a game, send input or use player data.
Run via python -B -m unittest discover -s tests -p test_ia_research.py.
"""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from test_console import invoke
import test_ia_verification as verification
from rift_taxi.ia import installation
from rift_taxi.ia.link import fingerprint, Source
from rift_taxi.ia.guard import Scope
from test_ia_policy import combat

Z, Q = "z0000000100000002", "q0000000300000004"
BASE = '''RiftTaxiJournal={version=2,player={id="secretID",name="Demo",shard="World"},
completions={{id="q0000000300000004",zone="z0000000100000002",name="Camp",
source="Event.Quest.Complete",started=842,at=844.5,hits=3,damage=119,
objectiveHits=0,objectiveDamage=0}},
turnIns={{id="other",source="Event.Quest.Complete"}},changes={}}'''
ENDPOINTS = '''firstStage={index=3,label="Use devices 0/1",done=0,total=1,
feet={x=17.5,y=-9.25,z=3},marker={x=100,z=38,radius=50}},
lastStage={index=3,label="Use devices 0/1",done=0,total=1,feet={x=22,y=-8,z=3},
unit={x=19,y=-8,z=3,role="attacker",id="private-unit"}},
finishFeet={x=23,y=-9,z=1},serverTime=1782215000,addonVersion="0.7.12",'''


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.managed = self.root/"ia-runs"
        self.db = self.root/"ia-research.sqlite3"
        self.journal = self.root/"RiftTaxi.lua"
        self.journal.write_text(BASE, encoding="utf8")
        self.enterContext(patch.object(installation, "run_directory", return_value=self.managed))
        self.enterContext(patch("rift_taxi.ia.trial.inspect_desktop", side_effect=AssertionError))
        self.enterContext(patch("rift_taxi.ia.trial.WindowsControls", side_effect=AssertionError))

    def cli(self, *fields, error=False):
        code, out, err = invoke("ia", "research", *map(str, fields), "--json")
        self.assertEqual((code, err), (2 if error else 0, ""), (out[:250], err))
        for private in ("secretID", "Demo", "World", "private-unit", "91238", str(self.root)):
            self.assertNotIn(private, out)
        return json.loads(out)

    def fixture(self):
        # Use the same full working replay as 'ia last --verify'.
        fixture = verification.CheckRunTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def test_read_only_empty_and_history_commands_remain_separate(self):
        self.assertEqual(self.cli()["totals"]["attempts"], 0)
        self.assertFalse(self.db.exists())
        self.assertFalse(self.managed.exists())
        self.cli("--case", 42, error=True)
        self.cli("--limit", 50000, error=True)
        self.assertEqual(invoke("ia", "history", "--json")[0], 0)
        self.assertFalse(self.db.exists())

    def test_preserve_locations_without_promoting_a_shared_event(self):
        self.journal.write_text(BASE.replace("hits=3", ENDPOINTS+"hits=3"), encoding="utf8")
        data = self.cli("--journal", self.journal)
        self.assertEqual(data["totals"]["journalEvents"], 1)
        self.assertEqual(data["totals"]["matchedTrips"], 0)
        event, = data["events"]
        self.assertEqual(event["quest"], Q)
        self.assertEqual(event["observedSeconds"], 2.5)
        self.assertEqual(event["firstStage"]["feet"], [17.5, -9.25, 3])
        self.assertEqual(event["firstStage"]["marker"], [100, None, 38, 50])
        self.assertEqual(event["lastStage"]["unit"], {"role": "attacker", "xyz": [19, -8, 3]})
        self.assertEqual(event["finishFeet"], [23, -9, 1])
        self.assertEqual(event["lastStage"]["done"], 0)
        self.assertEqual(event["serverTime"], 1782215000)
        self.assertEqual(event["objectiveHits"], 0)
        before = self.db.read_bytes()
        self.cli("--journal", self.journal)
        self.assertEqual(self.db.read_bytes(), before)
        for private in (b"secretID", b"private-unit", b"Demo", b"World"):
            self.assertNotIn(private, before)

    def test_repeated_snapshots_and_title_collisions_keep_distinct_visits(self):
        self.cli("--journal", self.journal)
        for previous, new in [(Q, Q[:-1]+"5"), ("at=844.5", "at=849.5"),
                              ("secretID", "different"), ("hits=3", "historical=true,hits=3")]:
            self.journal.write_text(BASE.replace(previous, new), encoding="utf8")
            report = self.cli("--journal", self.journal)
        self.assertEqual(report["totals"]["journalEvents"], 4)
        self.assertEqual(report["totals"]["variants"], 2)
        self.assertEqual(len(self.cli("--limit", 2)["events"]), 2)
        self.assertEqual(len(self.cli("--limit", 2, "--offset", 2)["events"]), 2)
        # Never accept a changed contribution total for one event.
        self.journal.write_text(BASE.replace("hits=3", "hits=4"), encoding="utf8")
        self.cli("--journal", self.journal, error=True)
        self.assertEqual(self.cli()["totals"]["journalEvents"], 4)

    def test_recover_endpoints_only_from_an_exact_confirmed_change(self):
        # Older snapshots lose the original changes when the UI reloads.
        restored = BASE.replace("started=842", "historical=true,started=842")
        self.journal.write_text(restored, encoding="utf8")
        self.assertIsNone(self.cli("--journal", self.journal)["events"][0]["lastStage"])
        old = BASE.replace("version=2", "version=1").replace(",\nobjectiveHits=0,objectiveDamage=0", "")
        row = ('id="'+Q+'",zone="'+Z+'",index=3,label="Use devices 0/1",total=1,done=0,x=5,y=2,z=3')
        changes = ('changes={{kind="observed",at=842,'+row+'},{kind="confirmed",at=844.5,'+row+'}}')
        # Version 2 shares the change ring with personal quests. Version
        # 1 had no domain field and is exercised separately below.
        original = BASE.replace("changes={}", changes.replace("kind=", 'domain="instant",kind='))
        self.journal.write_text(original, encoding="utf8")
        event = self.cli("--journal", self.journal)["events"][0]
        self.assertEqual(event["lastStage"]["feet"], [5, 2, 3])
        # An entry with the same label on a different quest cannot inherit a location.
        self.journal.write_text(old.replace("at=844.5", "at=844.3").replace("changes={}", changes),
                                encoding="utf8")
        legacy = self.cli("--journal", self.journal)["events"][0]
        self.assertIsNone(legacy["objectiveHits"])
        self.assertIsNone(legacy["lastStage"])
        self.assertNotIn("serverTime", {k:v for k, v in legacy.items() if v is not None})

    def test_untrusted_inputs_and_rollback(self):
        self.cli("--journal", self.journal)
        prior = self.db.read_bytes()
        bad = self.root/"broken.lua"
        other = self.root/"next.lua"
        other.write_text(BASE.replace("at=844.5", "at=856"), encoding="utf8")
        for broken in [BASE+" launch()", BASE.replace("hits=3", "hits=false"),
                       BASE.replace("objectiveHits=0", "objectiveHits=4"),
                       BASE.replace("Event.Quest.Complete", "observed"),
                       BASE.replace("hits=3", "finishFeet={x=1,y=false,z=3},hits=3"),
                       BASE.replace("hits=3", "at=844.2,hits=3"), "Z"*2_000_001]:
            bad.write_text(broken, encoding="utf8")
            self.cli("--journal", other, "--journal", bad, error=True)
            self.assertEqual(self.db.read_bytes(), prior)

    def test_no_overwrite_of_an_unrelated_file(self):
        db = sqlite3.connect(self.db)
        db.execute("CREATE TABLE unrelated(private TEXT)")
        db.close()
        before = self.db.read_bytes()
        self.cli("--journal", self.journal, error=True)
        self.assertEqual(self.db.read_bytes(), before)

    def test_completed_use_keeps_target_marker_and_player_separate(self):
        # Rebind the synthetic actor so it is present in both independent
        # data sources. No simulation can qualify a physical live run.
        trial = self.bound()
        original = {p:p.read_bytes() for p in trial.root.rglob("*") if p.is_file()}
        data = self.cli("--folder", trial.root, "--journal", self.journal)
        self.assertEqual(data["totals"]["attempts"], 1)
        self.assertEqual(data["totals"]["linkedEvents"], 1)
        run, = data["runs"]
        self.assertEqual(run["quest"], Q)
        self.assertEqual(run["review"], "matched_steps")
        self.assertEqual(data["totals"]["matchedTrips"], 0)
        self.assertEqual(data["totals"]["journalEvents"], 1)
        item = self.cli("--case", run["id"])["case"]
        self.assertEqual(item["frames"], 4)
        self.assertEqual(item["stages"][0]["done"], 0)
        self.assertEqual(item["stages"][0]["last"], 1)
        self.assertEqual(item["stages"][0]["total"], 1)
        self.assertEqual(item["sourceCounts"]["interaction"], 2)
        self.assertEqual(item["actions"][0]["role"], "interaction")
        self.assertEqual(item["actions"][0]["feet"], [17.5, -9.25, 3])
        self.assertEqual(item["actions"][0]["point"], [18, -9, 3])
        # Same coordinate can play two different roles.
        by_role = {r["role"]:r for r in item["locations"]}
        for role in ("interaction", "marker", "verified_use"):
            self.assertEqual(by_role[role]["xyz"], [18, -9, 3])
        self.assertEqual(by_role["finish"]["xyz"], [17.5, -9.25, 3])
        self.assertNotIn("attacker", by_role)
        self.assertEqual(original, {p:p.read_bytes() for p in original})
        # Reimport from a copy should not inflate a success baseline.
        copy = self.root/"different-name"
        shutil.copytree(trial.root, copy)
        self.assertEqual(self.cli("--folder", copy)["totals"]["attempts"], 1)
        before = self.db.read_bytes()
        self.assertEqual(self.cli("--folder", copy, "--check")["checked"], 1)
        self.assertEqual(self.db.read_bytes(), before)
        (copy/"trial/release.jsonl").write_text("{}", encoding="utf8")
        self.cli("--folder", copy, "--check", error=True)
        self.cli("--folder", copy, error=True)
        self.assertEqual(self.db.read_bytes(), before)

    def test_damaged_release_and_group_credit_cannot_produce_verified_sites(self):
        trial = self.fixture()
        trial.interaction(1)
        trial.ledger[2]["action"] = "reserve"
        trial.flush()
        run, = self.cli("--folder", trial.root)["runs"]
        self.assertEqual(run["review"], "event_only")
        item = self.cli("--case", run["id"])["case"]
        self.assertNotIn("verified_use", {r["role"] for r in item["locations"]})

    def test_stopped_replay_holds_position_and_reason_separately_from_shared_credit(self):
        trial = self.fixture()
        trial.interaction(1)
        trial.events.pop(-2)  # No terminal completion frame.
        trial.result.update(completed=False, reason="no usable interaction target for 30 seconds")
        trial.flush()
        run, = self.cli("--folder", trial.root)["runs"]
        self.assertEqual(run["review"], "stopped")
        self.assertEqual(run["reason"], "no_interaction")
        visit = self.cli("--case", run["id"])["case"]
        self.assertEqual(visit["locations"][-1]["role"], "stop")
        self.assertEqual(visit["stages"][0]["last"], 1)
        self.assertEqual(visit["stats"]["interactions"], 1)
        self.assertFalse(visit["event"])
        self.assertFalse(visit["replay"])
        self.assertEqual(self.cli()["totals"]["matchedTrips"], 0)

    def test_death_on_a_shared_event_preserves_stop_site_without_credit(self):
        # A legacy result could claim a clear on the frame reporting death.
        # The final frame can carry another quest and unrelated counters.
        # Keep the last player point, never the new quest's contribution.
        for flag, reason in ((0, "player_down"), (64, "health")):
            with self.subTest(flag=flag):
                trial = self.fixture()
                # Distinct admission bytes keep the two synthetic runs
                # separate in the append-only archive.
                trial.interaction(2 if flag else 1)
                final = trial.events[-2]["frame"]
                final.update(health=0, flags=flag, position=[18., -9., 3.])
                trial.flush()
                run = next(row for row in self.cli("--folder", trial.root)["runs"]
                           if row["reason"] == reason)
                visit = self.cli("--case", run["id"])["case"]
                self.assertFalse(visit["event"])
                self.assertFalse(visit["replay"])
                self.assertEqual(visit["locations"][-1]["role"], "stop")
                self.assertEqual(visit["locations"][-1]["xyz"], final["position"])
                self.assertEqual(visit["minimumHealth"] == 0, not flag)
                self.assertEqual(visit["review"], "stopped")

    def test_travel_only_location_never_becomes_field_admission(self):
        trial = self.root/"skipped"
        (trial/"travel").mkdir(parents=True)
        origin = combat(done=0, total=5)
        landing = combat(zone=202, done=1, total=5, position=(400., 20., -1.))
        (trial/"departure.json").write_text(json.dumps(dict(scope=asdict(Scope.from_frame(origin)),
            frame=asdict(origin), desktop={})))
        result = dict(arrived=True, attempted=True, clicked=True, released=True, origin=asdict(origin),
                      landing=asdict(landing), lostZero=asdict(landing))
        (trial/"travel/result.json").write_text(json.dumps(result))
        run, = self.cli("--folder", trial)["runs"]
        self.assertEqual(run["reason"], "lost_zero")
        self.assertEqual(run["review"], "transfer_only")
        item = self.cli("--case", run["id"])["case"]
        self.assertEqual(item["frames"], 0)
        self.assertEqual([p["role"] for p in item["locations"]], ["departure", "landing"])
        self.assertNotEqual(item["locations"][0]["zoneTag"], item["locations"][1]["zoneTag"])
        self.assertEqual(item["travel"]["lostZero"]["xyz"], [400, 20, -1])
        self.assertEqual(item["travel"]["lostZero"]["done"], 1)
        self.assertEqual(item["travel"]["landingDone"], 1)

    def test_managed_sync_never_uses_pending_or_practice(self):
        trial = self.fixture()
        self.managed.mkdir()
        first = self.managed/"20261225-161515-111111111111"
        shutil.copytree(trial.root, first)
        shutil.copytree(trial.root, self.managed/"practice")
        (first/"launch.json").write_text('{"utc":1234}')
        self.assertEqual(self.cli("--sync")["totals"]["attempts"], 0)
        (first/"exit.json").write_text('{"code":0}')
        result = self.cli("--sync")
        self.assertEqual(result["totals"]["attempts"], 1)
        self.assertEqual(result["runs"][0]["review"], "matched_steps")
        self.assertEqual(self.cli("--sync", "--check")["checked"], 1)

    def test_corrupt_frames_rejected_and_no_ambiguous_event_link(self):
        trial = self.fixture()
        trial.frames[3]["zone"] = 0
        trial.flush()
        self.cli("--folder", trial.root, error=True)
        self.assertEqual(self.cli()["totals"]["attempts"], 0)
        self.cli("--check", error=True)


    def bound(self):
        """The same approved synthetic actor and stage as the saved journal."""
        trial = self.fixture()
        trial.interaction(1)
        actor = fingerprint("secretID")
        trial.scope["actor"] = actor
        for frame in trial.frames:
            frame["actor"] = actor
        admission = json.loads((trial.root/"admission.json").read_text())
        admission["scope"]["actor"] = admission["frame"]["actor"] = actor
        trial.save(trial.root/"admission.json", admission)
        trial.flush()
        return trial

    def test_discard_ambiguous_clock_residues_and_explicit_link_off(self):
        trial = self.bound()
        for epoch in (0, trial.scope["epoch"]+1):
            self.journal.write_text(BASE.replace("hits=3", f"linkEpoch={epoch},hits=3"), encoding="utf8")
            data = self.cli("--journal", self.journal, "--folder", trial.root)
            self.assertEqual(data["totals"]["linkedEvents"], 0)
        explicit = BASE.replace("hits=3", f'linkEpoch={trial.scope["epoch"]},hits=3')
        self.journal.write_text(explicit, encoding="utf8")
        self.assertEqual(self.cli("--journal", self.journal)["totals"]["linkedEvents"], 1)
        # Add another plausible entry for the very same 100 ms interval.
        # The previously unique association now has to disappear.
        self.journal.write_text(explicit.replace("at=844.5", "at=844.52"), encoding="utf8")
        self.assertEqual(self.cli("--journal", self.journal)["totals"]["linkedEvents"], 0)
        self.assertIsNone(self.cli("--case", 1)["case"]["journalEvent"])

    def test_same_event_overlapping_two_attempts_never_counts_twice(self):
        trial = self.bound()
        other = self.bound()
        rec = json.loads((other.root/"admission.json").read_text())
        rec["observed"] -= .01
        other.save(other.root/"admission.json", rec)
        data = self.cli("--journal", self.journal, "--folder", trial.root, "--folder", other.root)
        self.assertEqual(data["totals"]["attempts"], 2)
        self.assertEqual(data["totals"]["linkedEvents"], 0)
        self.assertEqual(data["totals"]["journalEvents"], 1)
        self.assertTrue(all(r["quest"] is None for r in data["runs"]))

    def test_modular_clock_and_wall_clock_veto(self):
        trial = self.bound()
        # The event at residue zero lies between 2**24 - 7 and 3.
        for i, frame in enumerate(trial.frames):
            frame["clock"] = (3+(i-3)*10) % 2**24
        trial.flush()
        trial.save(trial.root/"launch.json", dict(utc=1782214800))
        trial.save(trial.root/"exit.json", dict(code=0))
        source = BASE.replace("at=844.5", "at=167772.16").replace("started=842", "started=167771")
        for stamp, expected in [(1782220000, 0), (1782214802, 1)]:
            self.journal.write_text(source.replace("hits=3", f"serverTime={stamp},hits=3"), encoding="utf8")
            data = self.cli("--journal", self.journal, "--folder", trial.root)
            self.assertEqual(data["totals"]["linkedEvents"], expected)

    def test_unknown_marker_height_and_turn_while_advancing(self):
        # A release can flush older observed frames. Preserve their real
        # sample times, count applied turns, exclude cancelled reservations.
        trial = self.fixture()
        trial.interaction(1)
        trial.frames[2]["destination"] = [18., 0., 3.]
        rows = trial.events
        proposal = next(r for r in rows if r["event"] == "proposal")
        proposal["action"] = {"key":"W", "seconds":.18}
        release = next(r for r in rows if r["event"] == "released")
        rows.remove(release)
        turn = dict(sequence=trial.frames[2]["sequence"], key="A", down=10.21, up=10.24)
        release.update(key="W", at=10.28, duration=.14, button=0,
                       run=dict(down=10.12, up=10.26, turns=[turn, dict(cancelled=True)]))
        rows.insert(-2, release)
        rows[-4].update(at=10.27, observed=10.2)
        trial.flush()
        data = self.cli("--folder", trial.root, "--case", 1)["case"]
        self.assertEqual(len(data["actions"]), 2)
        self.assertTrue(data["actions"][0]["running"])
        self.assertEqual(data["actions"][0]["t"], .24)
        self.assertEqual(data["progress"][0]["t"], .2)
        marker = data["stages"][0]["firstMarker"]
        self.assertIsNone(marker["vertical"])
        self.assertIsNone(marker["xyz"][1])
        self.assertIsNone(data["actions"][0]["point"][1])

    def test_historical_source_check_and_comparison_never_rewrite(self):
        trial = self.fixture()
        self.cli("--journal", self.journal, "--folder", trial.root)
        before = self.db.read_bytes()
        self.cli("--journal", self.journal, "--check")
        self.journal.write_text(BASE+"\n", encoding="utf8")
        # An exact-source check detects even edits that preserve meaning.
        self.cli("--journal", self.journal, "--check", error=True)
        with patch("rift_taxi.ia.audit.verify", return_value={}):
            error = self.cli("--folder", trial.root, "--check", error=True)
            self.assertIn("matched_steps to event_only", error["error"])
            self.assertIn("replay", error["error"])
        self.assertEqual(before, self.db.read_bytes())

    def test_report_stages_use_exact_scope_area_and_keep_group_progress(self):
        trial = self.bound()
        trial.result.update(completed=False, lateQuestEvent=True, actions=1)
        trial.events.pop(-2)
        trial.flush()
        change = ('{domain="instant",id="'+Q+'",zone="'+Z+'",quest="A new stage",'
                  'index=3,label="Use devices 1/1",total=1,done=1,marker={x=18,y=-9,z=3,radius=40}}')
        self.journal.write_text(BASE.replace("changes={}", "changes={"+change+"}"), encoding="utf8")
        data = self.cli("--folder", trial.root, "--journal", self.journal, "--case", 1)
        self.assertEqual(data["case"]["name"], "A new stage")
        self.assertIsNone(data["case"]["journalEvent"])
        self.assertEqual(data["case"]["stages"][0]["label"], "Use devices #/#")
        self.assertEqual(data["case"]["progress"][0]["done"], 1)
        self.assertEqual(data["case"]["review"], "stopped")
        self.assertIsNone(data["events"][0]["attempt"])
        self.assertFalse(data["case"]["replay"])

    def test_only_full_trip_evidence_can_raise_trip_count(self):
        trial = self.fixture()
        admission = json.loads((trial.root/"admission.json").read_text())
        start = admission["frame"].copy()
        admission["observed"] = 7.
        admission["scope"]["zone"] = admission["frame"]["zone"] = 503
        x, y, z = start["position"]
        admission["frame"]["position"] = [x+50, y, z]
        trial.save(trial.root/"departure.json", admission)
        travel = trial.root/"travel"
        travel.mkdir()
        meta = dict(started=8., deadline=70., attempted=True, clicked=True, clickedAt=8.3,
                    released=True, arrived=True, arrivedAt=8.95, distance=50., origin=admission["frame"],
                    prior=dict(start, sequence=start["sequence"]-1, clock=start["clock"]-10))
        trial.save(travel/"result.json", meta)
        rows = [dict(row, monotonicSeconds=at) for row, at in
                zip(trial.ledger[:3]+trial.ledger[-2:], [8.1, 8.2, 8.26, 8.33, 8.34])]
        rows[1]["status"] = dict(rows[1]["status"], deadlineMonotonicSeconds=8.9)
        (travel/"release.jsonl").write_text("".join(json.dumps(row)+"\n" for row in rows))
        good = self.cli("--folder", trial.root)
        self.assertEqual(good["totals"]["matchedTrips"], 1)
        self.assertEqual(good["runs"][0]["review"], "matched_trip")

    def test_unreported_old_hits_reconstructed_from_the_actual_frames(self):
        trial = self.fixture()
        trial.result.pop("observations")
        trial.flush()
        item = self.cli("--folder", trial.root, "--case", 1)["case"]
        self.assertNotIn("objectiveHits", item["stats"])
        self.assertEqual(item["observed"]["objectiveHits"], 2)
        self.assertEqual(item["observed"]["playerHits"], 2)
        self.assertEqual(item["observed"]["distinctObjectiveTargets"], 2)
        self.assertEqual(sum(change["hits"] for change in item["hitChanges"]), 2)
        self.assertEqual(item["hitChanges"][0]["feet"], [17.5, -9.25, 3])
        self.assertEqual(item["actions"][0]["subject"], 1)
        self.assertEqual(item["actions"][1]["subject"], 2)
        self.assertEqual(item["review"], "event_only")
        self.assertFalse(item["replay"])

    def test_launch_context_and_source_bytes_exclude_arbitrary_exit_fields(self):
        trial = self.fixture()
        trial.save(trial.root/"launch.json", dict(utc=1782214800, seconds=360))
        trial.save(trial.root/"exit.json", dict(code=0, development=dict(
            policySHA256="a"*64, addonOnDisk="0.7.12", freshRequested=True, character="Demo")))
        data = self.cli("--folder", trial.root)["runs"][0]
        self.assertEqual(data["development"]["limitSeconds"], 360)
        self.assertEqual(data["development"]["policySHA256"], "a"*64)
        self.assertEqual(data["development"]["addonOnDisk"], "0.7.12")
        self.assertTrue(data["development"]["freshRequested"])
        self.assertNotIn("character", data["development"])


    def test_portable_report_is_inert_private_paginated_and_exclusive(self):
        # Names are data even when they resemble closing HTML or JavaScript.
        title = 'Camp </script><script>alert(99)</script>&'
        self.journal.write_text(BASE.replace("Camp", title), encoding="utf8")
        trial = self.bound()
        self.cli("--folder", trial.root, "--journal", self.journal)
        archive = self.db.read_bytes()
        dest = self.root/"review.html"
        result = self.cli("--report", dest)
        self.assertEqual(result["report"]["attempts"], 1)
        self.assertEqual(result["report"]["journalEvents"], 1)
        html = dest.read_text(encoding="utf8")
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn(title, html)
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("secretID", html)
        self.assertNotIn("private-unit", html)
        self.assertNotIn("91238", html)
        self.assertNotIn("Demo", html)
        self.assertNotIn(str(self.root), html)
        payload = json.loads(html.split('<script id="evidence" type="application/json">', 1)[1].split("</script>",1)[0])
        self.assertEqual(payload["events"][0]["name"], title)
        self.assertEqual(payload["runs"][0]["locations"][-1]["role"], "finish")
        self.assertTrue(payload["runs"][0]["actions"])
        self.cli("--report", dest, error=True)
        self.cli("--report", self.root/"review.exe", error=True)
        self.assertEqual(dest.read_text(encoding="utf8"), html)
        self.assertEqual(self.db.read_bytes(), archive)
        # A selected attempt is included once even outside the current page.
        out = self.cli("--report", self.root/"case.html", "--case", 1, "--offset", 100)
        self.assertEqual(out["report"]["attempts"], 1)
        self.assertEqual(out["report"]["journalEvents"], 1)

    def test_empty_report_declares_absence_and_does_not_create_an_archive(self):
        dest = self.root/"empty.html"
        summary = self.cli("--report", dest)["report"]
        self.assertEqual(summary["attempts"], 0)
        self.assertEqual(summary["journalEvents"], 0)
        self.assertFalse(self.db.exists())
        self.assertTrue(dest.exists())

    def test_private_human_view_includes_target_area_and_observed_contribution(self):
        trial = self.bound()
        self.cli("--folder", trial.root)
        code, out, err = invoke("ia", "research", "--case", "1")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Area XYZ", out)
        self.assertIn("radius 40", out)
        self.assertIn("objective hits", out)
        self.assertNotIn("Demo", out)

    def test_unknown_quest_count_cannot_block_a_different_valid_completion(self):
        # No progress fraction is available for some escort instructions.
        # The live model stores an explicit zero count on such a change.
        uncounted = ('{domain="instant",id="'+Q+'",zone="'+Z+'",quest="Escort",'
                     'index=3,label="Wait for an ally",total=0,done=0}')
        self.journal.write_text(BASE.replace("changes={}", "changes={"+uncounted+"}"), encoding="utf8")
        self.assertEqual(self.cli("--journal", self.journal)["totals"]["journalEvents"], 1)
