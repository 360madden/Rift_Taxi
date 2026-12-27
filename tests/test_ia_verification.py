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

    def interaction(self, total):
        """Arrange one verified release and a counter change before completion."""
        from rift_taxi.ability_facing import IA_FACING_BUILD
        from rift_taxi.ia.discovery import Stage
        from rift_taxi.ia.link import fingerprint
        self.stage = Stage("z0000000100000002", "q0000000300000004", 3, "Use devices #/#", total)
        self.frames.clear()
        del self.events[1:]
        del self.ledger[1:]
        self.frame = combat(flags=0, kind=Kind.PROP, source=Source.INTERACTION, controls=129,
                            zone=fingerprint(self.stage.zone), quest=fingerprint(self.stage.quest),
                            objective=fingerprint("3/"+self.stage.label),
                            destination=(18., -9., 3.), reach=3, target_health=0, action=8, hover=8,
                            done=0, total=total, hits=0, named_hits=0, other_objectives_clear=True)
        self.scope = self.events[0]["scope"] = asdict(Scope.from_frame(self.frame))
        self.save(self.root/"admission.json", dict(scope=self.scope, observed=9.,
                  desktop=dict(pid=91238, foreground=True, executable_sha256=IA_FACING_BUILD),
                  frame=asdict(self.frame)))
        self.tick()
        self.tick()
        seq = self.frame.sequence
        reason = "interact with verified target"
        self.events.append(dict(event="proposal", at=10.11, sequence=seq, action=dict(button=8, reason=reason)))
        self.command("reserve", "MOUSE_LEFT", 10.112, ["MOUSE_LEFT"])
        self.command("clear", "MOUSE_LEFT", 10.163, [])
        self.events.append(dict(event="released", at=10.165, key="MOUSE_LEFT",
                                button=8, duration=.045, sequence=seq, reason=reason))
        self.tick(done=1, source=Source.MARKER, target=0, action=0, hover=0, kind=Kind.OPERATE)
        self.tick(quest=0, objective=0, kind=Kind.IDLE, source=Source.NONE, controls=0,
                  destination=None, done=None, total=None, finished=1, completed=self.scope["quest"])
        self.command("stop", None, self.at+.01, [], stopped=True)
        status = self.ledger[-1]["status"]
        self.ledger.append(dict(event="stop", monotonicSeconds=self.at+.02, **status))
        self.events.append(dict(event="stop", at=self.at+.03, status=status, released=True))
        self.result.update(actions=1, casts=0, interactions=1, observations=dict(samples=3, firstDone=0,
                           firstTotal=total, lastDone=1, lastTotal=total, playerHits=0, objectiveHits=0,
                           distinctObjectiveTargets=0))
        self.flush()

    def test_only_a_complete_independent_replay_can_supply_historical_interactions(self):
        from rift_taxi.ia.audit import verified_uses
        self.assertEqual(verified_uses(self.root), ())  # kills
        self.interaction(1)
        use, = verified_uses(self.root)
        self.assertEqual(use.destination, (18., -9., 3.))
        self.assertTrue(use.interaction_ready)
        self.assertEqual(use.done, 0)
        from rift_taxi.ia.catalog import Catalog
        with Catalog(self.root.parent/"sample.sqlite") as db:
            area = (18., -9., 3., 40)
            with self.assertRaises(ValueError):
                db.verified(self.stage, area, self.root, "1182")
            self.assertEqual(db.verified(self.stage, area, self.root, "1185"), 1)
            hint, = db.rank(self.stage, use.position, build="1185", area=area)
            self.assertEqual(hint.note.point, use.destination)
            self.assertEqual(hint.note.origin.confidence, "step-correlated")
            self.assertEqual(db.counts()["interaction"], 1)
        self.ledger[2]["action"] = "reserve"
        self.flush()
        with self.assertRaises(ValueError):
            verified_uses(self.root)

    def test_single_use_reports_only_the_counter_step_it_preceded(self):
        """A real release plus the group event cannot account for a skipped use."""
        from rift_taxi.ia.audit import verified_uses
        self.interaction(2)
        self.assertEqual(verified_uses(self.root), ())
        code, out, err = self.check("--json")
        self.assertEqual(code, 0, (out, err))
        reviewed = json.loads(out)["verification"]
        self.assertEqual(reviewed["interactionStepsMatched"], 1)
        self.assertFalse(reviewed["allInteractionStepsMatched"])
        self.assertIsNone(reviewed["allKillStepsMatched"])
        self.assertIn("1/2", self.check()[1])

    def test_file_free_replay_of_legacy_runs_cannot_skip_teleport_evidence(self):
        from rift_taxi.ia.audit import _replay
        proof = json.loads((self.root/"admission.json").read_text())
        events = json.loads(json.dumps(self.events))

        def play():
            return _replay(proof, self.result, iter(events), iter(self.ledger))

        self.assertTrue(play()["allKillStepsMatched"])
        proof["teleport"] = True
        with self.assertRaisesRegex(ValueError, "teleport"):
            play()

    def test_teleport_requires_a_separate_lease_stable_arrival_and_one_clock(self):
        home = json.loads((self.root/"admission.json").read_text())
        field = home["frame"].copy()
        home["observed"] = 7.
        home["scope"]["zone"] = home["frame"]["zone"] = 503
        x, y, z = field["position"]
        home["frame"]["position"] = [x+50, y, z]
        self.save(self.root/"departure.json", home)
        self.reject()
        travel = self.root/"travel"
        travel.mkdir()
        meta = dict(started=8., deadline=70., attempted=True, clicked=True, clickedAt=8.3,
                    released=True, arrived=True, arrivedAt=8.95, distance=50., origin=home["frame"],
                    prior=dict(field, sequence=field["sequence"]-1, clock=field["clock"]-10))
        self.save(travel/"result.json", meta)
        self.reject()
        # Copy a mouse reservation and shutdown into an earlier worker.
        rows = [dict(row, monotonicSeconds=at) for row, at in
                zip(self.ledger[:3]+self.ledger[-2:], [8.1, 8.2, 8.26, 8.33, 8.34])]
        rows[1]["status"] = dict(rows[1]["status"], deadlineMonotonicSeconds=8.9)
        log = travel/"release.jsonl"
        log.write_text("".join(json.dumps(row)+"\n" for row in rows))
        code, out, err = self.check("--json")
        self.assertEqual(code, 0, (out, err))
        self.assertEqual(json.loads(out)["verification"]["teleportSeconds"], 1.)
        # New transfers record a landing even when shared progress
        # prevents admission. Appending a successful field trial to
        # such a transfer must never produce a verified fresh clear.
        meta["landing"] = field
        self.save(travel/"result.json", meta)
        self.assertEqual(self.check("--json")[0], 0)
        for change in (dict(deadline=69.), dict(clickedAt=8.19), dict(arrivedAt=8.27),
                       dict(lostZero=dict(field, done=1)), dict(landing=dict(field, done=1)),
                       dict(landing=dict(field, zone=503)),
                       dict(released=False), dict(prior=field), dict(prior=dict(meta["prior"], actor=9)),
                       dict(prior=dict(meta["prior"], other_objectives_clear=False))):
            self.save(travel/"result.json", dict(meta, **change))
            self.reject()
        self.save(travel/"result.json", meta)
        rows[1]["key"] = "W"
        log.write_text("".join(json.dumps(row)+"\n" for row in rows))
        self.reject()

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
        for changes in (dict(done=1), dict(kind=Kind.DEFEND), dict(objective=651),
                        dict(other_objectives_clear=False), dict(other_objectives_clear=None)):
            with self.subTest(change=changes), patch.dict(proof["frame"], changes):
                self.save(admission, proof)
                code, out, err = invoke(*args, "--json")
                self.assertEqual(code, 1, (out, err))
                self.assertIs(json.loads(out)["verification"]["allKillStepsMatched"], False)
        self.save(admission, proof)
        with patch.dict(self.frames[1], other_objectives_clear=False):
            self.flush()
            code, out, err = invoke(*args, "--json")
            self.assertEqual(code, 1, (out, err))
            self.assertIs(json.loads(out)["verification"]["allKillStepsMatched"], False)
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

    def test_reject_changed_missing_or_unknown_combat_timing(self):
        from rift_taxi.ia.policy import COMBAT_TIMING
        for revision in (None, False, 0, 1., True, COMBAT_TIMING+1, "1"):
            with self.subTest(revision=revision), patch.dict(self.events[0], combatTiming=revision):
                self.flush()
                self.reject()
        with patch.dict(self.result, combatTiming=COMBAT_TIMING):
            self.flush()
            self.reject()
            with patch.dict(self.events[0], combatTiming=True):
                self.flush()
                self.reject()

    def test_replay_first_tick_can_already_be_a_new_publication(self):
        # The first tick advances beyond startup. Only the next tick can
        # lead to the recorded cursor move. Neither clock can be stale.
        frame = json.loads((self.root/"admission.json").read_bytes())["frame"]
        baseline = dict(frame=frame, observed=9.95)
        self.events[0]["startup"] = baseline
        self.flush()
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        with patch.dict(baseline, observed=9.6):
            self.flush()
            self.reject()
        # Substituting a repeated first frame would put the point event
        # one sample too early. Reject it even with facing disabled.
        with patch.dict(baseline, frame=self.frames[0]):
            self.flush()
            self.reject()

    def test_replay_still_needs_two_advances_after_the_last_worker_sample(self):
        from rift_taxi.ia.snow_furies import SnowFuries
        # Reproduce the final launch check and a first driver tick re-reading
        # that same publication. Neither it nor the next tick samples facing.
        game = SnowFuries("ranged", facing=True)
        baseline = dict(frame=asdict(game.frame), observed=game.time)
        game.driver.guard.accept(game.frame, game.time)
        game.driver.guard.gap(game.time)
        self.record_hunt(game)
        self.assertEqual([e["event"] for e in self.events[:5]],
                         ["start", "frame", "frame", "frame", "facing"])
        self.events[0]["startup"] = baseline
        self.flush()
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        self.assertTrue(json.loads(out)["verification"]["allKillStepsMatched"])

        for data, change in ((baseline, dict(observed=.5)),
                             (baseline["frame"], dict(actor=123)),
                             (baseline["frame"], dict(sequence=77))):
            with self.subTest(change=change), patch.dict(data, change):
                self.flush()
                self.reject()
        # The startup repeat is special. Repeated logged updates later
        # in the trial or dropping a required facing sample still fail.
        self.events.insert(3, self.events[2])
        self.flush()
        self.reject()
        self.events.pop(3)
        self.events.pop(4)
        self.flush()
        self.reject()

    def test_replay_stationary_facing_and_reject_substitutions(self):
        from rift_taxi.ia.snow_furies import SnowFuries
        for rate in (-3., 3.):
            game = SnowFuries("ranged", rate=rate, facing=True)
            self.record_hunt(game)
            code, out, err = self.check("--verify-hunt", "--json")
            self.assertEqual(code, 0, (out, err))
            rows = [r for r in self.events if r["event"] == "facing"]
            self.assertGreater(len(rows), 10)
            self.assertLess(len(rows), len([r for r in self.events if r["event"] == "frame"]))
            for field, value in (("actor", 999), ("started", 0.), ("primary", [0]*9)):
                with self.subTest(field=field), patch.dict(rows[-1]["sample"], {field:value}):
                    self.flush()
                    self.reject()

    def test_turn_settlement_replays_only_with_matching_idle_frames_and_release(self):
        # A wait has no action authority. Moving it to a normal decision
        # or inventing a new turn clock must not pass strict hunt replay.
        from rift_taxi.ia.snow_furies import SnowFuries
        self.record_hunt(SnowFuries("ranged", facing=True))
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        waits = [row for row in self.events if row["event"] == "turnSettle"]
        self.assertTrue(waits)
        first = next(row for row in self.events if row["event"] == "facing")
        turn = next(row for row in self.events if row["event"] == "released"
                    and row["key"] in ("A", "D"))
        self.assertIn("turn", turn)
        # The logger can finish just before the next publication. Its
        # timestamp is not the start of the physical settlement interval.
        following = self.events[self.events.index(turn)+1]
        self.assertEqual(following["event"], "frame")
        with patch.dict(turn, at=following["at"]-.001):
            self.flush()
            self.assertEqual(self.check("--verify-hunt", "--json")[0], 0)
        for row, change in ((first, dict(event="turnSettle")),
                            (waits[0], dict(sequence=0)),
                            (turn["turn"], dict(up=turn["at"]+.1)),
                            (turn["turn"], dict(down=0.))):
            with self.subTest(change=change), patch.dict(row, change):
                self.flush()
                self.reject()
        turn.pop("turn")
        self.flush()
        self.reject()

    def test_replay_previous_turn_protocol_still_requires_its_early_readings(self):
        from rift_taxi.ia.navigation import Navigator
        from rift_taxi.ia.snow_furies import SnowFuries
        # Construct the previous receipt format without exposing a
        # runtime option that disables the guard in the current driver.
        with patch.object(Navigator, "wait_for_turn", return_value=False):
            self.record_hunt(SnowFuries("ranged", facing=True))
        self.events[0]["combatTiming"] = self.result["combatTiming"] = 2
        for row in self.events:
            row.pop("turn", None)
        self.flush()
        code, out, err = self.check("--verify-hunt", "--json")
        self.assertEqual(code, 0, (out, err))
        idx = next(i for i, r in enumerate(self.events) if r.get("key") in ("A", "D")
                   and r["event"] == "released")
        sample = next(r for r in self.events[idx+1:] if r["event"] == "facing")
        sample["event"] = "turnSettle"
        self.flush()
        self.reject()

    def test_sight_replay_requires_same_layer_and_exact_decisions(self):
        from rift_taxi.ia import sight_map
        from rift_taxi.ia.snow_furies import SnowFuries
        game = SnowFuries("ranged", facing=True, sight=True)
        with patch.object(sight_map, "load", return_value=game.driver.pilot.sight.scene):
            self.record_hunt(game)
            code, out, err = self.check("--verify-hunt", "--json")
            self.assertEqual(code, 0, (out, err))
            self.assertGreater(json.loads(out)["verification"]["sight"]["openings"], 0)
            with patch.dict(self.events[0], {"sight": "0"*64}):
                self.flush()
                self.reject()
            with patch.dict(self.result["sight"], {"plans": 0}):
                self.flush()
                self.reject()
            with patch.dict(self.result["sight"], {"unknown": False}):
                self.flush()
                self.reject()
        from test_ia_sight import flat
        self.flush()
        with patch.object(sight_map, "load", return_value=flat()):
            self.reject()

    def test_review_can_contradict_observed_hits_but_never_edit_the_original(self):
        from rift_taxi.ia.sight import View
        from unittest.mock import Mock
        scene = Mock()
        scene.predict.return_value = View("blocked", "building", 4.)
        # Stopped attempts should remain reviewable without turning an
        # estimate into proof of completion or changing the final result.
        self.result["completed"] = False
        self.flush()
        original = (self.trial/"result.json").read_bytes()
        args = ("ia", "last", "--folder", str(self.root), "--sight", "--json")
        with patch("rift_taxi.ia.sight_map.load", return_value=scene):
            code, out, err = invoke(*args)
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertNotIn("verification", data)
            self.assertEqual(data["sight"]["attacks"], 2)
            self.assertEqual(data["sight"]["blocked"], 2)
            self.assertEqual(data["sight"]["blockedWithCounterRise"], 2)
            self.assertNotIn("actor", out)
            self.assertNotIn("position", out)
            self.assertEqual((self.trial/"result.json").read_bytes(), original)
            attack = next(row for row in self.events if row["event"] == "released")
            attack["sequence"] += 1
            self.flush()
            self.assertEqual(invoke(*args)[0], 2)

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
        desktop = dict(pid=42, foreground=True)
        if driver.facing or pilot.sight:
            from rift_taxi.ability_facing import IA_FACING_BUILD
            desktop["executable_sha256"] = IA_FACING_BUILD
        self.save(self.root/"admission.json", dict(scope=scope, observed=0.,
                  desktop=desktop, frame=asdict(game.frame)))
        from rift_taxi.ia.policy import COMBAT_TIMING
        log("start", scope=scope, deadline=driver.guard.deadline, facing=bool(driver.facing),
            combatTiming=COMBAT_TIMING)
        if pilot.sight:
            from rift_taxi.ia import sight_map
            self.events[-1]["sight"] = sight_map.PIN
        with self.assertRaises(Stop) as stopped:
            while game.time <= driver.guard.deadline:
                driver.tick()
                game.advance(.023)
        self.assertTrue(stopped.exception.completed)
        status = game.lease.command("stop")
        ledger.append(dict(event="stop", monotonicSeconds=game.time, **status))
        log("stop", status=status, released=True)
        self.result = dict(admitted=True, foreground=True, completed=True, lateQuestEvent=False,
                           combatTiming=COMBAT_TIMING,
                           released=True, actions=driver.actions, invalid=driver.invalid,
                           selections=pilot.selections, casts=pilot.casts, missed=pilot.missed,
                           heals=pilot.heals, placements=pilot.placements, interactions=pilot.interactions,
                           recoveries=pilot.nav.recoveries, observedTravel=round(pilot.nav.travelled, 3),
                           observations=driver.observations.summary(completed=True))
        if pilot.sight:
            self.result["sight"] = pilot.sight.summary()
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
