"""Recheck a recorded encounter locally. Never accept the result file alone."""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_console import invoke
from test_ia_guard import sample
from test_ia_policy import combat
from rift_taxi.ia.guard import Scope
from rift_taxi.ia.link import Kind, Source


class CheckRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"old run"
        self.trial = self.root/"trial"
        self.trial.mkdir(parents=True)
        self.frames = []
        self.ledger = [dict(event="ready", pid=91238, dryRun=False, monotonicSeconds=9.99)]
        self.frame = combat(hover=0, flags=0, done=0, total=2, hits=0, named_hits=0)
        self.scope = asdict(Scope.from_frame(self.frame))
        self.save(self.root/"admission.json", dict(scope=self.scope, observed=9.,
                  desktop=dict(pid=91238, foreground=True), frame=asdict(self.frame)))
        self.events = [dict(event="start", at=10., deadline=70., scope=self.scope)]
        self.tick()
        for i in (1, 2):
            self.tick(hover=0, source=Source.OBJECTIVE, target=443+i, target_health=100,
                      destination=(25., -9., 14.), action=2, flags=0)
            self.events.append(dict(event="point", at=self.at+.01, button=2, sequence=self.frame.sequence))
            self.tick(hover=2)
            self.spell()
            self.tick(action=0, flags=131, hits=i, named_hits=i, target_health=4)
            if i == 1:
                self.tick(source=Source.MARKER, done=1, target=0, target_health=0, flags=0)
                self.tick()  # still inside the post-release cooldown
        self.tick(quest=0, objective=0, kind=Kind.IDLE, source=Source.NONE, target=0, target_health=0,
                  destination=None, flags=129, hits=0, named_hits=0, done=None, total=None,
                  finished=1, completed=self.scope["quest"])
        self.command("stop", None, self.at+.01, [], stopped=True)
        status = self.ledger[-1]["status"]
        self.ledger.append(dict(event="stop", monotonicSeconds=self.at+.02, **status))
        self.events.append(dict(event="stop", at=self.at+.03, status=status, released=True))
        # The older reporter missed a clear on the same update as completion.
        self.result = dict(admitted=True, foreground=True, completed=True, lateQuestEvent=False,
                           released=True, actions=2, casts=2, invalid=0, selections=0, heals=0,
                           placements=0, interactions=0, recoveries=0, observedTravel=0., missed=0,
                           observations=dict(samples=9, firstDone=0, firstTotal=2, lastDone=1,
                                             lastTotal=2, playerHits=2, objectiveHits=2,
                                             distinctObjectiveTargets=2, killStepsWithHits=1))
        self.flush()

    def save(self, path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def tick(self, **fields):
        self.at = 10.+.1*len(self.frames)
        self.frame = sample(self.frame, **fields)
        frame = asdict(self.frame)
        self.frames.append(frame)
        self.events.append(dict(event="frame", at=self.at, frame=frame))

    def command(self, action, key, when, held, *, stopped=False):
        status = dict(possibleHeld=held, stopped=stopped, releaseAttempts=[],
                      deadlineMonotonicSeconds=when+.7 if held else None,
                      reason="explicit-stop" if stopped else None, gameResponseVerified=False)
        self.ledger.append(dict(event="command", monotonicSeconds=when, action=action, key=key, status=status))

    def spell(self):
        n = self.frame.sequence
        self.events.append(dict(event="proposal", at=self.at+.01, sequence=n,
                                action=dict(button=2, reason="use ready ability")))
        self.command("reserve", "MOUSE_LEFT", self.at+.012, ["MOUSE_LEFT"])
        self.command("clear", "MOUSE_LEFT", self.at+.063, [])
        self.events.append(dict(event="released", at=self.at+.065, key="MOUSE_LEFT",
                                button=2, duration=.045, sequence=n, reason="use ready ability"))

    def flush(self):
        for key, rows in (("events", self.events), ("release", self.ledger)):
            (self.trial/(key+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in rows),
                                                   encoding="utf-8")
        self.save(self.trial/"result.json", self.result)

    def check(self, *args):
        return invoke("ia", "last", "--folder", str(self.root), "--verify", *args)

    def test_replays_without_modifying_private_files_or_opening_the_game(self):
        def snapshot():
            return {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        with patch("rift_taxi.ia.trial.inspect_desktop", side_effect=AssertionError), \
             patch("rift_taxi.ia.trial.WindowsControls", side_effect=AssertionError):
            code, out, err = self.check("--json")
            self.assertEqual(code, 0, (out, err))
            data = json.loads(out)
            self.assertEqual(data["run"]["stats"]["killStepsWithHits"], 1)
            reviewed = data["verification"]
            self.assertEqual(reviewed["killStepsWithHits"], 2)
            self.assertTrue(reviewed["allKillStepsMatched"])
            self.assertTrue(reviewed["combatAtCompletion"])
            self.assertEqual(reviewed["releasedInputs"], 2)
            self.assertEqual(reviewed["seconds"], .93)
            self.assertNotIn("91238", out)
            self.assertNotIn("actor", out)
            code, out, err = self.check()
            self.assertEqual(code, 0, err)
            self.assertIn("2/2", out)
            self.assertIn("combat", out.lower())
            self.assertNotIn("solo", out.lower())
        self.assertEqual(before, snapshot())

    def reject(self):
        code, out, err = self.check("--json")
        self.assertNotEqual(code, 0, out)
        self.assertNotIn("verification", json.loads(out))
        self.assertNotIn("91238", out+err)

    def test_missing_and_inconsistent_receipts_fail_closed(self):
        for obj, key, value in (
                (self.result, "released", False), (self.result, "actions", 42),
                (self.result, "lateQuestEvent", True), (self.result, "completed", False),
                (self.result, "combatAtCompletion", False),
                (self.result["observations"], "objectiveHits", 1),
                (self.frames[3], "actor", 91238), (self.frames[1], "clock", 0),
                (self.frames[1], "position", [5, 5, 5]), (self.frames[1], "hits", True),
                (self.frames[2], "hover", 0), (self.frames[2], "action", 1),
                (self.frames[-1], "completed", 91238), (self.frames[-1], "finished", 7),
                (self.ledger[0], "dryRun", True), (self.ledger[0], "pid", 60),
                (self.ledger[1], "key", "W"), (self.ledger[2]["status"], "possibleHeld", ["W"]),
                (self.ledger[1]["status"], "deadlineMonotonicSeconds", 10.24),
                (self.ledger[-1], "stopped", False), (self.events[0], "deadline", 10.5),
                (self.events[-1], "released", False)):
            with self.subTest(field=key, change=value), patch.dict(obj, {key:value}):
                self.flush()
                self.reject()
        self.flush()
        (self.trial/"release.jsonl").unlink()
        self.reject()

    def test_cannot_upgrade_a_failed_or_missing_launcher_exit(self):
        self.save(self.root/"launch.json", dict(seconds=60))
        self.reject()
        self.save(self.root/"exit.json", dict(code=1))
        self.reject()

    def test_truncation_trailing_records_and_malformed_rows_never_grant_verification(self):
        for filename in ("events.jsonl", "release.jsonl"):
            path = self.trial/filename
            original = path.read_bytes()
            for other in (original[:100], original+original, original+b'{"x":1,"x":2}\n',
                          b"0"*18000, b"[[]]\n", b"\xff\n"):
                with self.subTest(filename=filename, length=len(other)):
                    path.write_bytes(other)
                    self.reject()
            path.write_bytes(original)

    def test_unmatched_last_target_remains_partial_even_with_a_confirmed_group_finish(self):
        self.frames[-1].update(target=445, target_health=4)
        self.flush()
        code, out, err = self.check("--json")
        self.assertEqual(code, 0, (out, err))
        check = json.loads(out)["verification"]
        self.assertEqual(check["killStepsWithHits"], 1)
        self.assertFalse(check["allKillStepsMatched"])

    def test_full_hunt_requires_zero_at_admission_and_hits_on_every_step(self):
        # A successful party event and a valid replay can still cover
        # only part of the hunt. Keep that review available on failure.
        args = ("ia", "last", "--folder", str(self.root), "--verify-hunt")
        code, out, err = invoke(*args, "--json")
        self.assertEqual(code, 0, (out, err))
        self.assertTrue(json.loads(out)["verification"]["allKillStepsMatched"])
        admission = self.root/"admission.json"
        proof = json.loads(admission.read_bytes())
        for changes in (dict(done=1), dict(kind=Kind.DEFEND), dict(objective=651)):
            with self.subTest(change=changes), patch.dict(proof["frame"], changes):
                self.save(admission, proof)
                code, out, err = invoke(*args, "--json")
                self.assertEqual(code, 1, (out, err))
                self.assertIs(json.loads(out)["verification"]["allKillStepsMatched"], False)
        self.save(admission, proof)
        self.frames[-1].update(target=445, target_health=4)
        self.flush()
        code, out, err = invoke(*args)
        self.assertEqual(code, 1, (out, err))
        self.assertIn("1/2", out)
        self.assertIn("Partial", out)

    def test_other_quest_events_cannot_pass_as_verified_hunts(self):
        from test_ia_stride import recorded_road
        proof, self.result, self.events, self.ledger = recorded_road()
        self.save(self.root/"admission.json", proof)
        self.flush()
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 1, (out, err))
        self.assertIsNone(json.loads(out)["verification"]["allKillStepsMatched"])

    def test_counted_hunt_with_a_new_boss_needs_each_stage_from_zero(self):
        # Replay the full driver, independent release ledger and final
        # event. The first counter disappears at 5/6 on the last hit.
        from rift_taxi.ia.gustriders import Gustriders
        self.record_hunt(Gustriders("ranged"))
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        check = json.loads(out)["verification"]
        self.assertTrue(check["allKillStepsMatched"])
        self.assertEqual(check["killStageCounts"], [6, 1])
        self.assertNotIn("killStepsWithHits", check)
        code, out, err = self.check("--verify-hunt")
        self.assertEqual(code, 0, (out, err))
        self.assertIn("6/6, 1/1", out)
        # An otherwise valid replay cannot certify a run whose
        # preview was already in progress.
        path = self.root/"admission.json"
        proof = json.loads(path.read_bytes())
        proof["frame"]["done"] = 1
        self.save(path, proof)
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 1, (out, err))
        self.assertFalse(json.loads(out)["verification"]["allKillStepsMatched"])

    def test_immediate_target_swap_cannot_supply_missing_kill_evidence(self):
        # The synthetic server awards the kill. No empty frame separates
        # the first enemy from the cat, so the replay cannot confirm it.
        from rift_taxi.ia.gustriders import Gustriders
        game = Gustriders("ranged")
        game.ambush_ticks = 0
        self.record_hunt(game)
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 1, (out, err))
        self.assertIsNone(json.loads(out)["verification"]["allKillStepsMatched"])

    def test_replay_an_entire_synthetic_hunt_with_movement_and_independent_leases(self):
        from rift_taxi.ia.winterguard import Winterguard
        self.record_hunt(Winterguard("ranged"))
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        check = json.loads(out)["verification"]
        self.assertEqual((check["killStepsWithHits"], check["objectiveHits"]), (8, 16))
        self.assertGreater(check["runningTurns"], 0)
        for field, value in (("recoveries", 0), ("observedTravel", 0.), ("missed", 2)):
            with self.subTest(field=field), patch.dict(self.result, {field:value}):
                self.flush()
                self.reject()

    def record_hunt(self, game):
        # Build a disposable fixture from actual simulated edge times.
        # No production trial writer, installation or desktop is involved.
        from rift_taxi.ia.guard import Stop
        from rift_taxi.release_supervisor import ReleaseState
        driver, pilot = game.driver, game.driver.pilot
        self.events = []
        ledger = self.ledger = [dict(event="ready", pid=42, dryRun=False, monotonicSeconds=0.)]

        class RecordedLease(ReleaseState):
            def command(self, action, key=None):
                status = super().command(action, key)
                ledger.append(dict(event="command", action=action, key=key,
                                   status=status, monotonicSeconds=game.time))
                return status

        def log(event, **fields):
            self.assertFalse(game.held)
            self.events.append(dict(event=event, at=game.time, **fields))

        game.lease = RecordedLease(ttl_s=.7, clock=lambda: game.time, release=game._emergency)
        driver.log = log
        scope = asdict(driver.guard.scope)
        self.save(self.root/"admission.json", dict(scope=scope, observed=0.,
                  desktop=dict(pid=42, foreground=True), frame=asdict(game.frame)))
        log("start", scope=scope, deadline=driver.guard.deadline)
        with self.assertRaises(Stop) as stopped:
            while game.time <= driver.guard.deadline:
                driver.tick()
                game.advance(.023)
        self.assertTrue(stopped.exception.completed)
        status = game.lease.command("stop")
        ledger.append(dict(event="stop", monotonicSeconds=game.time, **status))
        log("stop", status=status, released=True)
        self.result = dict(admitted=True, foreground=True, completed=True, lateQuestEvent=False,
                           released=True, actions=driver.actions, invalid=driver.invalid,
                           selections=pilot.selections, casts=pilot.casts, missed=pilot.missed,
                           heals=pilot.heals, placements=pilot.placements, interactions=pilot.interactions,
                           recoveries=pilot.nav.recoveries, observedTravel=round(pilot.nav.travelled, 3),
                           observations=driver.observations.summary(completed=True))
        self.flush()

    def test_continuous_forward_and_turns_need_overlapping_release_coverage(self):
        from test_ia_stride import recorded_road
        proof, self.result, self.events, self.ledger = recorded_road()
        self.save(self.root/"admission.json", proof)
        self.flush()
        code, out, err = self.check("--json")
        self.assertEqual(code, 0, (out, err))
        reviewed = json.loads(out)["verification"]
        self.assertEqual(reviewed["releasedInputs"], self.result["actions"])
        self.assertEqual(reviewed["forwardPresses"], 1)
        self.assertGreater(reviewed["runningTurns"], 0)
        self.assertGreater(reviewed["forwardSeconds"], 4.)
        heartbeat = next(r for r in self.ledger if r.get("action") == "renew")
        first = next(r for r in self.events if "run" in r)["run"]["turns"][0]
        for row, key, change in ((heartbeat, "monotonicSeconds", 0.),
                                 (heartbeat["status"], "possibleHeld", []),
                                 (first, "up", 133.), (first, "key", "W"), (first, "sequence", 0)):
            with self.subTest(field=key), patch.dict(row, {key:change}):
                self.flush()
                self.reject()

    def test_cancelled_turn_uses_a_lease_but_does_not_count_as_an_input(self):
        from test_ia_stride import recorded_road
        proof, self.result, self.events, self.ledger = recorded_road(advance_during_reserve=True)
        self.save(self.root/"admission.json", proof)
        self.flush()
        code, out, err = self.check("--json")
        self.assertEqual(code, 0, (out, err))
        reviewed = json.loads(out)["verification"]
        self.assertEqual(reviewed["runningTurns"], self.result["actions"]-1)
        cancelled = next(r["run"]["turns"][0] for r in self.events if "run" in r)
        for field, bad in (("down", 1.), ("cancelled", False), ("key", "W")):
            with self.subTest(field=field), patch.dict(cancelled, {field:bad}):
                self.flush()
                self.reject()
