"""Offline regression cases for private IA history and development replay.

Use temporary synthetic character journals, real Taxi frame validation and
the release-ledger fixtures. Never open a game, send input or use player data.
Run via python -B -m unittest discover -s tests -p test_ia_research.py.
"""
from __future__ import annotations

from contextlib import closing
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


# Two simultaneous circles. The player moved after the survey. A transfer
# and same-title decoys must never become part of this scene's footprint.
AREA1 = '{x=400,z=500,radius=20}'
AREA2 = '{x=10,y=5,z=20,radius=60}'
CHANGE = ('{domain="instant",id="'+Q+'",zone="'+Z+'",quest="Ridge",index="ridge",'
          'label="Kill guards 1/8",done=1,total=8,kind="observed",at=20,x=4,y=0,z=12,'
          'hits=9,objectiveHits=0,marker='+AREA2+'}')
SURVEY = BASE.replace('shard="World"', 'shard="World",zone="'+Z+'",locationName="Cliffs",'
                      'coordX=8,coordY=3,coordZ=19,health=0,healthMax=500').replace("changes={}", '''
at=142,quests={{domain="instant",id="q0000000300000004",name="Ridge",categoryName="Peaks",
objective={ridge={description="Kill guards 2/8",countDone=2,count=8,indicator={'''+AREA1+','+AREA2+'''}}}}},
changes={'''+CHANGE+','+CHANGE.replace(Z, "z1000000100000002")+','+CHANGE.replace(
    'index="ridge"', "index=1")+','+CHANGE.replace("x=10,", "x=15,")+'''},
discovery={version=1,stop="time_limit",events=true,stats={elapsed=60,windowSeconds=60,
lists=4,batches=2,rows=2,timed=4,maxSliceUs=0},rows={},stages={{
zone="z0000000100000002",quest="q0000000300000004",slot="ridge",label="Kill guards #/#",
total=8,mode="hunt",rows=2,named=0,partial=0,candidate=0,distant=0,sweeps=2,
marker={x=10,y=5,z=20,radius=60,distance=10,elevation=5},
detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,noZone=2,wrongZone=0,
unnamed=0,namedNoZone=2,namedWrongZone=0},unzoned={distinctIDs=1,limitedIDs=false,xz=2,
xyz=1,farXZ=0,far3D=0,inside=2,checked=2,hints=1,variants=0,hintXYZ=0,hintInside=1,
examples={{name="Guard",reason="subject",id="private-unit",x=8,z=15,px=4,py=0,pz=12}}},
selection={checks=1,listed=0,hints=1,listedHints=0,requests=0,sameName=0,noZone=0,
example={name="Guard",reason="subject",listed=false,zoneKnown=false,id="private-unit",
x=9,y=6,z=14,px=4,py=0,pz=12,mx=10,my=5,mz=20,radius=60}}}}}''')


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

    def test_group_events_keep_defense_zero_and_legacy_hits_distinct(self):
        # A shared completion can follow a credit denial. The converse
        # is also possible for a contribution without combat. No one of
        # these hit summaries can be promoted to an eligibility verdict.
        for i, (contents, expected) in enumerate((
                (BASE, "hits without an objective match"),
                (BASE.replace("objectiveHits=0", "objectiveHits=2"), "objective hits 2"),
                (BASE.replace("hits=3,damage=119", "hits=0,damage=0"), "no hits recorded"),
                (BASE.replace(",\nobjectiveHits=0,objectiveDamage=0", ""), "hit type unknown"))):
            raw = contents.replace("at=844.5", f"at={850+i}").replace('name="Camp"', f'name="Wave {i}"')
            self.journal.write_text(raw, encoding="utf8")
            self.cli("--journal", self.journal)
            code, out, err = invoke("ia", "research")
            self.assertEqual((code, err), (0, ""))
            line, = (row for row in out.splitlines() if f"Wave {i}" in row)
            self.assertIn(expected, line)
            self.assertIn("personal credit", " ".join(out.split()))
        self.assertEqual(self.cli()["totals"]["matchedTrips"], 0)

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

    def test_prop_clue_is_distinct_from_harvest_and_enforces_the_shared_budget(self):
        # Disjoint counters preserve older Harvest receipts. A second
        # object category must never buy a second retry or hover budget.
        raw = SURVEY.replace("Kill guards", "Smash open the Red Chests").replace('mode="hunt"', '''mode="operate",
zoneRetry={queued=1,confirmed=0,prop=1},
prop={checks=4,hover=1,hints=1,zoned=0,examples={{name="Red Chest",id="private-unit",
x=9,y=5,z=15,px=4,py=0,pz=12,mx=10,my=5,mz=20,radius=60,zoneKnown=false,hover=true}}}''')
        self.journal.write_text(raw, encoding="utf8")
        result, = self.cli("--journal", self.journal)["surveys"]
        scene, = self.cli("--survey", result["id"])["survey"]["stages"]
        self.assertEqual(scene["search"], "prop_hint")
        self.assertNotIn("harvest", scene)
        self.assertEqual(scene["zoneRetry"]["prop"], 1)
        self.assertEqual(scene["prop"]["examples"][0]["observer"], [4, 0, 12])
        code, text, err = invoke("ia", "research", "--survey", str(result["id"]))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Prop clue   Red Chest   zone unknown", text)
        for old, new in (("prop=1", "prop=2"), ("prop=1", "prop=1,harvest=1"),
                         ("prop={checks", "harvest={},prop={checks"), ("checks=4", "checks=5"),
                         ('mode="operate"', 'mode="collect"'), ("Smash open", "Destroy"),
                         ("x=9,y=5", "x=999,y=5"), ("zoneKnown=false,hover", "zoneKnown=true,hover")):
            with self.subTest(new=new):
                self.journal.write_text(raw.replace(old, new), encoding="utf8")
                self.cli("--journal", self.journal, error=True)

    def test_intrepid_prop_is_bound_to_the_instruction_title_slot_and_observed_name(self):
        label = "Restore the Desecrated Monuments of Hammerknell to their former glory"
        raw = SURVEY.replace('slot="ridge",label="Kill guards #/#"',
                             f'slot=1,questName="Restored Glory",label="{label} #/#"').replace(
            'mode="hunt"', '''mode="operate",areas={{x=10,y=5,z=20,radius=60}},
observer={samples=1,first={elapsedMs=0,ageMs=0,x=4,y=0,z=12,health=100,healthMax=100,
mx=10,my=5,mz=20,radius=60}},
prop={checks=4,hover=1,hints=1,zoned=0,examples={{name="Desecrated Monument",
x=9,y=5,z=15,px=4,py=0,pz=12,mx=10,my=5,mz=20,radius=60,zoneKnown=false,hover=true}}}''')
        self.journal.write_text(raw, encoding="utf8")
        result, = self.cli("--journal", self.journal)["surveys"]
        stage, = self.cli("--survey", result["id"])["survey"]["stages"]
        self.assertEqual(stage["search"], "prop_hint")
        self.assertEqual(stage["prop"]["examples"][0]["name"], "Desecrated Monument")
        for old, new in (("Restored Glory", "Restored Glory II"), ("slot=1", "slot=2"),
                         ("slot=1", 'slot="1"'), ("slot=1", "slot=true"), ("operate", "collect"),
                         ("former glory", "former glory using a wand"), ("Hammerknell", "Sanctum"),
                         ('name="Desecrated Monument"', 'name="Monument"')):
            with self.subTest(new=new):
                self.journal.write_text(raw.replace(old, new), encoding="utf8")
                self.cli("--journal", self.journal, error=True)

    def test_plain_smash_can_yield_a_private_prop_without_changing_the_combat_mode(self):
        raw = SURVEY.replace("Kill guards", "Smash Glass Vessels in the Hall").replace(
            'mode="hunt"', '''mode="destructible",
prop={checks=4,hover=1,bound=2,listed=1,lookupErrors=1,hints=1,zoned=0,examples={{name="Glass Vessel",
x=9,y=5,z=15,px=4,py=0,pz=12,mx=10,my=5,mz=20,radius=60,zoneKnown=false,hover=true}}}''')
        self.journal.write_text(raw, encoding="utf8")
        result, = self.cli("--journal", self.journal)["surveys"]
        stage, = self.cli("--survey", result["id"])["survey"]["stages"]
        self.assertEqual(stage["search"], "prop_hint")
        self.assertEqual(stage["prop"]["examples"][0]["xyz"], [9, 5, 15])
        self.assertEqual(stage["prop"]["bound"], 2)
        self.assertEqual(stage["prop"]["listed"], 1)
        self.assertEqual(stage["prop"]["lookupErrors"], 1)
        code, text, err = invoke("ia", "research", "--survey", str(result["id"]))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Mouseover   bound 2   listed 1   no ID 1   errors 1", text)
        for old, new in (("Smash", "Destroy"), ("Smash", "Smash open"), ("Smash", "Kill"),
                         ("Smash", "Sabotage"), ("Smash", "Smash with a hammer"),
                         ("in the Hall", "using the Hammer"), ("destructible", "operate"),
                         ("destructible", "hunt"), ("bound=2", "bound=1"), ("bound=2", "bound=4"),
                         ("bound=2", "bound=true"), ("listed=1,lookupErrors", "listed=2,lookupErrors"),
                         ("lookupErrors=1,", ""), ("lookupErrors=1", "lookupErrors=0.5")):
            with self.subTest(new=new):
                self.journal.write_text(raw.replace(old, new), encoding="utf8")
                self.cli("--journal", self.journal, error=True)

    def test_harvest_position_keeps_its_own_zone_status_and_checks_circle(self):
        # Project into the second highlight without treating coordinates
        # or a delayed zone notification as proof of a matching zone.
        raw = SURVEY.replace("Kill guards", "Harvest Irises").replace('mode="hunt"', '''mode="collect",
zoneRetry={queued=1,confirmed=0},
harvest={checks=4,hover=1,hints=1,zoned=0,examples={{name="Iris",id="private-unit",
x=9,y=5,z=15,px=4,py=0,pz=12,mx=10,my=5,mz=20,radius=60,zoneKnown=false,hover=true}}}''')
        self.journal.write_text(raw, encoding="utf8")
        result, = self.cli("--journal", self.journal)["surveys"]
        scene, = self.cli("--survey", result["id"])["survey"]["stages"]
        self.assertEqual(scene["search"], "harvest_hint")
        clue, = scene["harvest"]["examples"]
        self.assertFalse(clue["zoneKnown"])
        self.assertEqual(clue["xyz"], [9, 5, 15])
        code, text, err = invoke("ia", "research", "--survey", str(result["id"]))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Harvest clue   Iris   zone unknown", text)
        self.assertIn("Zone refreshes   0 confirmed of 1 queued", text)
        for old, new in (("x=9,y=5", "x=300,y=5"), ("queued=1", "queued=9"),
                         ("confirmed=0", "confirmed=1"), ("checks=4", "checks=5"),
                         ("hover=true", "hover=1"), ("hover=true", "hover=true,zone='invented'"),
                         ("zoneKnown=false,hover=true", "zoneKnown=true,hover=true")):
            with self.subTest(new=new):
                self.journal.write_text(raw.replace(old, new), encoding="utf8")
                self.cli("--journal", self.journal, error=True)

    def test_survey_context_never_fills_missing_unit_fields_or_proves_credit(self):
        self.journal.write_text(SURVEY, encoding="utf8")
        data = self.cli("--journal", self.journal)
        self.assertEqual((data["totals"]["surveyRecords"], data["totals"]["surveySnapshots"]), (1, 1))
        self.assertEqual(data["totals"]["matchedTrips"], 0)
        self.assertEqual(data["totals"]["journalEvents"], 1)
        row, = data["surveys"]
        self.assertEqual(row["stages"][0]["name"], "Ridge")
        self.assertEqual(row["stages"][0]["search"], "unverified_zone")
        self.assertNotIn("history", str(row))
        record = self.cli("--survey", row["id"])["survey"]
        self.assertEqual(record["cost"]["elapsed"], 60)
        self.assertIsNone(record["slice_targets"])
        self.assertNotIn("interruption", record)
        stage, = record["stages"]
        self.assertEqual((stage["zone"], stage["quest"], stage["slot"], stage["total"]), (Z, Q, "ridge", 8))
        self.assertEqual(stage["marker"], [10, 5, 20, 60])
        self.assertEqual(stage["unzoned"]["distinctIDs"], 1)
        self.assertFalse(stage["selection"]["exampleListed"])
        context = stage["context"]
        self.assertEqual(context["areas"], [[400, None, 500, 20], [10, 5, 20, 60]])
        self.assertEqual(context["done"], 2)
        self.assertEqual(context["observer"]["xyz"], [8, 3, 19])
        self.assertEqual(context["observer"]["health"], 0)
        self.assertEqual(context["observer"]["location"], "Cliffs")
        earlier, = context["history"]
        self.assertEqual((earlier["xyz"], earlier["area"], earlier["done"]), ([4, 0, 12], 2, 1))
        self.assertEqual((earlier["hits"], earlier["objectiveHits"]), (9, 0))
        hints = {ex["role"]: ex for ex in stage["examples"]}
        self.assertEqual(hints["missing_zone"]["xyz"], [8, None, 15])
        self.assertEqual(hints["selected"]["xyz"], [9, 6, 14])
        for hint in hints.values():
            self.assertIsNone(hint["zone"])
            self.assertEqual(hint["observer"], [4, 0, 12])
        for value in (b"Demo", b"World", b"secretID", b"private-unit"):
            self.assertNotIn(value, self.db.read_bytes())
        code, out, _ = invoke("ia", "research", "--survey", "1")
        self.assertEqual(code, 0)
        self.assertIn("unverified_zone", out)
        self.assertIn("Ridge", out)

    def test_survey_in_another_snapshot_is_one_record_with_distinct_save_context(self):
        self.journal.write_text(SURVEY, encoding="utf8")
        self.cli("--journal", self.journal)
        before = self.db.read_bytes()
        self.cli("--journal", self.journal)
        self.assertEqual(before, self.db.read_bytes())
        # The same book can survive a zone transfer, a marker change, or
        # an entirely different stage. Never substitute the current player.
        for old, new in [('shard="World",zone="'+Z, 'shard="World",zone="z1000000100000002'),
                         ("count=8", "count=9"), ("ridge={", "other={"),
                         (AREA2, AREA1), ("Kill guards 2", "Kill wolves 2")]:
            self.journal.write_text(SURVEY.replace(old, new, 1), encoding="utf8")
            data = self.cli("--journal", self.journal)
            self.assertEqual(data["totals"]["surveyRecords"], 1)
            row = data["surveys"][0]
            self.assertEqual(row["study"], 1)
            scene, = self.cli("--survey", row["id"])["survey"]["stages"]
            self.assertIsNone(scene["context"])
            self.assertEqual(scene["marker"], [10, 5, 20, 60])
        self.assertEqual(data["totals"]["surveySnapshots"], 6)
        self.assertEqual(len(self.cli("--limit", 1, "--offset", 2)["surveys"]), 1)
        for key in ("0", "-1", "42"):
            self.cli("--survey", key, error=True)

    def test_survey_backfill_and_check_of_legacy_archive_are_transactional(self):
        self.journal.write_text(SURVEY, encoding="utf8")
        self.cli("--journal", self.journal)
        # Simulate an old archive that has already seen the raw digest.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE surveys")
        before = self.db.read_bytes()
        self.assertFalse(self.cli()["surveys"])
        self.cli("--journal", self.journal, "--check", error=True)
        self.assertEqual(before, self.db.read_bytes())
        bad = self.root/"bad.lua"
        bad.write_text(SURVEY.replace("hints=1,listedHints=0", "hints=1,listedHints=1"), encoding="utf8")
        self.cli("--journal", self.journal, "--journal", bad, error=True)
        self.assertEqual(before, self.db.read_bytes())
        self.cli("--journal", self.journal)
        self.cli("--journal", self.journal, "--check")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE surveys SET detail='{}'")
        before = self.db.read_bytes()
        self.cli("--journal", self.journal, "--check", error=True)
        self.assertEqual(before, self.db.read_bytes())

    def test_survey_stop_and_saved_positions_stay_distinct_in_private_export(self):
        text = SURVEY.replace('stop="time_limit"', 'stop="combat",interruption={zone="'+Z+
                              '",x=19,y=12,z=1,health=4,healthMax=500}').replace("elapsed=60", "elapsed=8.5")
        self.journal.write_text(text, encoding="utf8")
        self.cli("--journal", self.journal)
        dest = self.root/"survey.html"
        data = self.cli("--survey", 1, "--offset", 50, "--report", dest)
        self.assertEqual(data["report"]["surveys"], 1)
        self.assertFalse(data["surveys"])
        html = dest.read_text(encoding="utf8")
        payload = json.loads(html.split('<script id="evidence" type="application/json">', 1)[1].split("</script>", 1)[0])
        entry, = payload["surveys"]
        self.assertEqual(payload["selectedSurvey"], 1)
        self.assertEqual(entry["stop"], "combat")
        self.assertEqual(entry["interruption"]["xyz"], [19, 12, 1])
        self.assertEqual(entry["interruption"]["zone"], Z)
        self.assertEqual(entry["stages"][0]["context"]["observer"]["health"], 0)
        self.assertNotIn("secretID", html)
        self.assertNotIn("private-unit", html)

    def test_area_review_uses_saved_xz_and_independent_height_in_each_circle(self):
        # The observer is inside both horizontal footprints. There is
        # no height on the first. An unknown radius cannot imply "outside".
        text = SURVEY.replace(AREA1, '{x=8,z=20,radius=1},{x=40,y=2,z=3}')
        self.journal.write_text(text, encoding="utf8")
        row = self.cli("--journal", self.journal, "--survey", 1)["survey"]["stages"][0]
        one, two, three = row["context"]["areaReview"]
        self.assertEqual((one["xz"], one["dy"], one["inside"]), (1.0, None, True))
        self.assertEqual((two["dy"], two["inside"]), (-1, None))
        self.assertAlmostEqual(three["xz"], 5**.5)
        self.assertEqual((three["dy"], three["inside"]), (2, True))
        self.assertEqual([v["historySamples"] for v in (one, two, three)], [0, 0, 1])
        self.assertEqual(three["historyInside"], 1)
        self.assertEqual(three["selectedInside"], 1)
        self.assertEqual(three["missingZoneInside"], 1)
        self.assertEqual(row["marker"], [10, 5, 20, 60])
        # A partial observer at save never borrows the earlier sample.
        self.journal.write_text(text.replace("coordY=3,", ""), encoding="utf8")
        later = self.cli("--journal", self.journal, "--survey", 2)["survey"]["stages"][0]
        last = later["context"]["areaReview"][-1]
        self.assertIsNone(last["xz"])
        self.assertIsNone(last["inside"])
        self.assertEqual(last["historyInside"], 1)

    def test_multi_scene_hint_and_independent_ring_preserve_each_actual_source(self):
        # A stage that already rolled out of the summary still has a
        # paired distant sample. Its marker height and radius are absent.
        prior = ('{zone="'+Z+'",quest="'+Q+'",slot=19,label="Elites",name="Elite",'
                 'reason="distant",x=151,y=3,z=2,horizontal=150,spatial=150,dy=0,mx=1,mz=2,'
                 'template="t0000000000000002",paired=true,elapsed=0.12,motion=2.5}')
        decoy = ('{zone="'+Z+'",quest="'+Q+'",slot=20,label="Guard",name="private-unit",'
                 'reason="owned",x=9,y=0,z=0}')
        extra = ('{zone="'+Z+'",quest="'+Q+'",slot=1,label="Guard",rows=0,named=0,candidate=0,'
                 'distant=0,sweeps=0,mode="marker"}')
        text = SURVEY.replace("rows={},stages={", 'rows={'+prior+','+decoy+'},last=2,stages={'+extra+',')
        text = text.replace("zoneKnown=false", "zoneKnown=true")
        self.journal.write_text(text, encoding="utf8")
        record = self.cli("--journal", self.journal, "--survey", 1)["survey"]
        self.assertEqual([s["slot"] for s in record["stages"]], [1, "ridge"])
        self.assertIsNone(record["stages"][0]["context"])
        self.assertEqual(record["stages"][1]["examples"][1]["zone"], Z)
        sample, rejected = record["samples"]
        self.assertEqual((sample["slot"], sample["xyz"], sample["marker"]),
                         (19, [151, 3, 2], [1, None, 2, None]))
        self.assertEqual((sample["motion"], sample["elapsed"], sample["spatial"]), (2.5, 0.12, 150))
        self.assertIsNone(rejected["name"])
        self.assertEqual(rejected["reason"], "owned")

    def test_survey_keeps_legacy_journal_and_refuses_bad_hint_or_unknown_source(self):
        self.cli("--journal", self.journal)
        before = self.db.read_bytes()
        for old, new in [("py=0,pz=12", "py=false,pz=12"), ("x=8,z=15", "z=15"),
                         ("hints=1,variants=0,hintXYZ=0", "hints=1,variants=0,hintXYZ=1"),
                         ("x=8,z=15", "x=8,y=1,z=15"), ("rows={},stages=", "rows={},last=4,stages="),
                         ("discovery={version=1", "discovery={version=99")]:
            self.journal.write_text(SURVEY.replace(old, new, 1), encoding="utf8")
            self.cli("--journal", self.journal, error=True)
            self.assertEqual(before, self.db.read_bytes())

    def test_sparse_survey_keys_preserve_types_and_never_evaluate_lua(self):
        # Lua's [7] and ["7"] are two distinct objectives in the same
        # quest. An unrelated sparse marker key is not a stage ordinal.
        text = SURVEY.replace('ridge={description=', '[7]={count=3},["7"]={description=')
        text = text.replace('slot="ridge"', 'slot="7"').replace('index="ridge"', 'index="7"')
        text = text.replace('indicator={'+AREA1+','+AREA2, 'indicator={[42]='+AREA1+',["East"]='+AREA2)
        self.journal.write_text(text, encoding="utf8")
        record = self.cli("--journal", self.journal, "--survey", 1)["survey"]
        stage, = record["stages"]
        self.assertEqual(stage["slot"], "7")
        self.assertEqual(stage["context"]["areaKeys"], [42, "East"])
        self.assertEqual(len(stage["context"]["history"]), 1)
        self.journal.write_text(text.replace('slot="7"', "slot=7"), encoding="utf8")
        wrong = self.cli("--journal", self.journal, "--survey", 2)["survey"]["stages"][0]
        self.assertIsNone(wrong["context"])
        before = self.db.read_bytes()
        for key in ('[7]', '[true]', '[7.0]', '[1e6]', '[a]', '[1+1]', '[9999999999999999999999]',
                    '[{}]', '[os.execute("no")]', '[]', '["7"'):
            self.journal.write_text(text.replace('["7"]', key), encoding="utf8")
            self.cli("--journal", self.journal, error=True)
            self.assertEqual(before, self.db.read_bytes())

    def test_sparse_lists_still_refused_outside_objective_and_marker_maps(self):
        for value in (BASE.replace("changes={}", "changes={[2]={}}"),
                      BASE.replace("changes={}", 'changes={[1]={},{}}'),
                      BASE.replace("changes={}", 'changes={},["changes"]={}'),
                      SURVEY.replace("rows={},stages={{", "rows={},stages={[2]={")):
            self.journal.write_text(value, encoding="utf8")
            self.cli("--journal", self.journal, error=True)
            self.assertFalse(self.db.exists())

    def test_survey_identity_and_hostile_text_are_private_and_literal_in_export(self):
        # Text that looks like a script boundary must remain inert.
        text = SURVEY.replace('name="Ridge"', 'name="</script><script>attack()</script>"')
        self.journal.write_text(text, encoding="utf8")
        dest = self.root/"private.html"
        self.cli("--journal", self.journal, "--survey", 1, "--report", dest)
        html = dest.read_text(encoding="utf8")
        self.assertNotIn("<script>attack()", html)
        self.assertIn(r"\u003c/script\u003e", html)
        # Neither new indexes nor replay should accept an invented
        # link from a study to a different saved file with no study.
        self.journal.write_text(BASE, encoding="utf8")
        self.cli("--journal", self.journal)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE surveys SET digest=(SELECT digest FROM snapshots "
                       "WHERE digest NOT IN (SELECT digest FROM surveys))")
        before = self.db.read_bytes()
        self.cli("--journal", self.journal, "--check", error=True)
        self.assertEqual(before, self.db.read_bytes())
