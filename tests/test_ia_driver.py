"""Deterministic input ordering and loss tests for the real adventure driver.

The plant has independent actor, screen, clock, cursor and lease state.
Neither a game, native sender nor keyboard is ever opened by these tests.
"""
import math
import unittest
from dataclasses import replace

from test_ia_guard import sample
from test_ia_policy import combat, search
from rift_taxi.ia.driver import Driver
from rift_taxi.ia.guard import Guard, Scope, Stop
from rift_taxi.ia.link import InvalidFrame, Kind, Source
from rift_taxi.ia.screen import Layout


class FreshStartTests(unittest.TestCase):
    def test_credit_or_replacement_during_hover_stops_before_first_down(self):
        # The live client may change after admission, while the cursor is
        # waiting for RIFT to report the actual button's hover event.
        for change in (dict(done=1), dict(total=7), dict(done=None), dict(objective=17)):
            with self.subTest(change=change):
                plant = Plant()
                plant.frame = replace(plant.frame, done=0, flags=0)
                plant.driver.guard = Guard(Scope.from_frame(plant.frame), plant.frame,
                                           start=1., seconds=20, fresh=plant.frame)
                plant.hover()
                with self.assertRaisesRegex(Stop, "zero"):
                    plant.tick(hover=2, **change)
                self.assertFalse(plant.held or plant.ledger or plant.driver.actions)


class Plant:
    """Implements the fake Windows controls, screen and independent release ledger."""
    layout = Layout(0, 20, 1900, 1080)
    alive, dry_run = True, False
    changing = paused = cancelled = refused = fail_up = False

    def __init__(self):
        self.t = 1.
        self.frame = combat(hover=0)
        self.point = (500, 520)
        self.events, self.ledger, self.held = [], set(), set()
        self.hook = lambda: None
        self.deadline_s = .70
        self.driver = Driver(Guard(Scope.from_frame(self.frame), "Demo@World", start=1., seconds=20),
                             self, self, self, self.log, clock=lambda: self.t, sleep=self.elapse)

    def log(self, event, **fields):
        pass

    def reserve(self, key):
        self.events.append(("reserve", key))
        self.ledger.add(key)
        if self.changing:
            self.frame = sample(self.frame, target=777)
        return {"possibleHeld": list(self.ledger), "stopped": False,
                "deadlineMonotonicSeconds": self.t + self.deadline_s}

    def clear(self, key):
        self.events.append(("clear", key))
        self.ledger.remove(key)
        return self._status()

    def renew(self):
        return self._status()

    def _status(self):
        return {"possibleHeld": sorted(self.ledger), "stopped": False,
                "deadlineMonotonicSeconds": self.t+self.deadline_s if self.ledger else None}

    def elapse(self, seconds):
        self.t += seconds
        self.hook()

    def read(self):
        if self.paused:
            raise InvalidFrame("covered")
        return self.frame

    def cursor(self):
        return self.point

    def position(self, x, y):
        self.point = x, y
        self.events.append(("point", self.point))
        return True

    def verify(self, control=0):
        if self.refused:
            raise Stop("foreground")

    def pressed(self):
        return self.held.copy()

    def stopping(self):
        return self.cancelled

    def send(self, key, down):
        assert key in self.ledger
        if down:
            self.held.add(key)
        elif not self.fail_up:
            self.held.remove(key)
        self.events.append(("down" if down else "up", key))
        return down or not self.fail_up

    def tick(self, **fields):
        self.t += .105
        self.frame = sample(self.frame, **fields)
        self.driver.tick()

    def hover(self):
        self.driver.tick()
        self.tick()
        assert self.point == self.layout.control(2)

    def assert_released(self):
        """Verify balanced inputs even when a turn is nested under W."""
        assert not self.held and not self.ledger
        stack = []
        for event, key in self.events:
            if event == "down":
                assert not stack or stack == ["W"] and key in ("A", "D")
                stack.append(key)
            elif event == "up":
                assert stack and stack.pop() == key
        assert not stack


class StationaryTurnTests(unittest.TestCase):
    """Feed only simulated self poses to the real clock, lease and status path."""

    def turn(self):
        from rift_taxi.ia.motion_lab import MotionLab

        class TurningPlant(Plant):
            heading = .39

            @property
            def time(self):
                return self.t

            def pose(self):
                self.reads.append(self.time)
                return MotionLab.simulated_facing(self, self.frame.position)

        p = TurningPlant()
        p.reads, p.notes = [], []
        p.driver.log = lambda event, **fields: p.notes.append((event, fields))
        p.driver.facing = p.pose
        p.driver.tick()
        p.tick()
        p.assert_released()
        self.assertEqual([("down", "D")], [e for e in p.events if e[0] == "down"])
        p.heading += math.radians(33.34)
        return p

    def test_turn_uses_a_fresh_basis_only_after_two_settled_publications(self):
        # A real first publication followed a turn release log by 40 ms.
        # At that point the two bases can still disagree. Neither reading
        # them nor recycling the old yaw can establish a safe new bearing.
        p = self.turn()
        released = p.t
        p.t += .0401
        p.frame = sample(p.frame)
        p.driver.tick()
        p.driver.tick()  # the same publication cannot settle a turn
        self.assertEqual(len(p.reads), 1)
        self.assertIsNone(p.driver.pilot.nav.facing)
        self.assertTrue(p.driver.pilot.nav.settling)
        self.assertEqual(p.notes[-1][0], "turnSettle")
        self.assertEqual(p.driver.actions, 1)
        p.tick()
        self.assertEqual(len(p.reads), 2)
        self.assertEqual(p.reads[-1], p.t)
        self.assertFalse(p.driver.pilot.nav.settling)
        self.assertAlmostEqual(p.driver.pilot.nav._rate,
                               math.radians(33.34)/(released-p.reads[0]), places=5)
        self.assertEqual(p.driver.pilot.nav.travelled, 0.)
        self.assertEqual(p.point, p.layout.control(2))
        p.assert_released()

    def test_inconsistent_settled_basis_and_strafe_still_stop(self):
        p = self.turn()
        p.tick()
        p.driver.facing = lambda: replace(p.pose(), secondary=(0,)*9)
        with self.assertRaisesRegex(ValueError, "inconsistent stationary facing"):
            p.tick()
        p.assert_released()
        self.assertEqual(p.driver.actions, 1)
        self.assertEqual(p.notes[-1][0], "facingRejected")
        self.assertEqual(p.notes[-1][1]["sequence"], p.frame.sequence)
        self.assertEqual(p.notes[-1][1]["sample"]["secondary"], (0,)*9)
        p = self.turn()
        x, y, z = p.frame.position
        with self.assertRaisesRegex(Stop, "strafe"):
            p.tick(position=(x+.5, y, z))
        self.assertEqual(len(p.reads), 1)
        p.assert_released()

    def test_jitter_cannot_extend_settlement_or_trigger_a_pose_read(self):
        p = self.turn()
        x, y, z = p.frame.position
        with self.assertRaisesRegex(Stop, "did not settle"):
            for i in range(6):
                p.tick(position=(x+.125*(i % 2), y, z))
        self.assertEqual(len(p.reads), 1)
        self.assertEqual(p.driver.actions, 1)
        p.assert_released()


class DriverTests(unittest.TestCase):
    def test_uncommanded_movement_between_hover_and_down_cancels_the_cast(self):
        p = Plant()
        p.hover()
        x, y, z = p.frame.position
        with self.assertRaisesRegex(Stop, "uncommanded movement"):
            p.tick(hover=2, position=(x, y, z+.63))
        # It was safe to point. The action is never reserved or pressed.
        self.assertEqual([event for event, _ in p.events], ["point"])
        self.assertFalse(p.held or p.ledger or p.driver.actions)

    def test_a_reservation_alone_never_explains_translation(self):
        p = Plant()
        p.frame = search(controls=5)
        p.driver.tick()
        original = p.reserve

        def changed(key):
            ack = original(key)
            x, y, z = p.frame.position
            p.frame = sample(p.frame, position=(x+.6, y, z))
            return ack

        p.reserve = changed
        with self.assertRaisesRegex(Stop, "uncommanded movement"):
            p.tick()
        self.assertEqual(p.events, [("reserve", "W"), ("clear", "W")])
        self.assertFalse(p.ledger or p.held or p.driver.actions)

    def test_no_creeping_during_idle_frames_or_across_a_brief_capture_gap(self):
        p = Plant()
        p.frame = combat(action=0)
        p.driver.tick()
        x, y, z = p.frame.position
        p.tick(position=(x+.02, y, z))
        p.tick(position=(x+.18, y, z))
        p.paused = True
        p.tick()
        p.paused = False
        p.tick(position=(x+.36, y, z))
        with self.assertRaisesRegex(Stop, "uncommanded movement"):
            p.tick(position=(x+.54, y, z))
        self.assertFalse(p.events or p.ledger)

    def test_a_settled_walk_never_licenses_subsequent_motion_while_idle(self):
        p = Plant()
        p.frame = search(controls=5)
        x, y, z = p.frame.position
        p.driver.tick()
        p.tick()
        self.assertEqual(p.events, [(event, "W") for event in ("reserve","down","up","clear")])
        # Delayed positions immediately after release are expected. The
        # destination and combat state can change while we are waiting.
        p.tick(position=(x+.72, y, z), flags=2)
        p.tick(position=(x+1., y, z))
        p.tick()
        self.assertAlmostEqual(p.driver.pilot.nav.travelled, 1.)
        p.tick(position=(x+1.01, y, z))
        with self.assertRaisesRegex(Stop, "uncommanded movement"):
            p.tick(position=(x+1., y-.55, z), flags=0)
        self.assertEqual(p.driver.actions, 1)
        self.assertFalse(p.held or p.ledger)

    def test_disarmed_completion_observation_rejects_unrelated_or_stale_credit(self):
        for bad in ({}, {"actor": 333}, {"zone": 444}, {"completed": 999},
                    {"finished": 2}, {"flags": 32}, {"health": 0}, {"position": (0., 0., 0.)}):
            p = Plant()
            p.driver.tick()
            p.alive = False
            data = dict(quest=999, completed=222, finished=1)
            data.update(bad)
            p.elapse(.09)
            p.frame = sample(p.frame, **data)
            event = p.driver.observe_settlement()
            self.assertEqual(event is not None, not bad, bad)
            self.assertEqual(p.driver.actions, 0)
            self.assertEqual(p.driver.observations.summary()["samples"], 1)
            self.assertFalse(p.ledger or p.held or p.events)

    def test_settlement_never_waits_past_the_original_cutoff_or_after_takeover(self):
        for case in ("timeout", "deadline", "running", "pointer", "cancel", "key", "invalid", "focus"):
            p = Plant()
            p.driver.tick()
            p.alive = case == "running"
            if case == "deadline":
                p.driver.guard.deadline = 1.055
            if case == "pointer":
                p.point = (88, 92)
            p.cancelled = case == "cancel"
            p.paused = case == "invalid"
            p.refused = case == "focus"
            if case == "key":
                p.held.add("W")
            self.assertIsNone(p.driver.observe_settlement())
            cutoff = 1.35 if case == "timeout" else 1.055 if case == "deadline" else 1.
            self.assertAlmostEqual(p.t, cutoff, places=5, msg=case)
            self.assertFalse(p.events)

    def test_quest_counts_exclude_earlier_hits_and_the_following_quest(self):
        p = Plant()
        p.driver.tick()
        p.tick(hits=26, named_hits=20, done=2, target=555)
        p.tick(objective=0, done=None, total=None, action=0, target=0, source=0)
        with self.assertRaises(Stop) as stop:
            p.tick(quest=999, completed=222, finished=1, objective=777, hits=0, named_hits=0)
        self.assertTrue(stop.exception.completed)
        self.assertEqual(p.driver.observations.summary(), {
            "samples": 3, "playerHits": 4, "objectiveHits": 3,
            "firstDone": 1, "firstTotal": 6,
            "distinctObjectiveTargets": 2, "lastDone": 2, "lastTotal": 6,
            "killStepsWithHits": 0})

    def _finish_on_clear(self, *, elapsed=1, earlier_clear=False, hit=True, **changes):
        # A channel is still hitting the third target in the last quest
        # sample. The next update can be both the first clear and the event.
        p = Plant()
        p.frame = combat(hover=0, done=2, total=3, hits=0, named_hits=0)
        p.hover()
        p.tick(hover=2)
        self.assertEqual(p.driver.pilot.casts, 1)
        p.tick(action=0, flags=131, hits=int(hit), named_hits=int(hit), target_health=4)
        for n in range(1, elapsed):
            p.tick(**(dict(target=0, target_health=0, source=Source.MARKER) if earlier_clear else {}))
        terminal = dict(quest=0, objective=0, kind=Kind.IDLE, source=Source.NONE, flags=129,
                        target=0, target_health=0, hits=0, named_hits=0, done=None, total=None,
                        action=0, destination=None, completed=222, finished=1)
        terminal.update(changes)
        with self.assertRaises(Stop) as stop:
            p.tick(**terminal)
        self.assertFalse(p.ledger or p.held)
        self.assertEqual(p.driver.actions, 1)
        self.assertEqual(p.driver.observations.summary()["killStepsWithHits"], 0)
        return p.driver.observations.summary(completed=stop.exception.completed)

    def test_clear_on_bound_event_closes_one_hit_step_without_importing_reset_counters(self):
        evidence = self._finish_on_clear()
        self.assertEqual(evidence["killStepsWithHits"], 1)
        self.assertEqual((evidence["lastDone"], evidence["lastTotal"]), (2, 3))
        self.assertEqual((evidence["playerHits"], evidence["objectiveHits"]), (1, 1))
        self.assertEqual(evidence["samples"], 4)

    def test_completion_frame_cannot_supply_a_hit_or_borrow_the_next_quest(self):
        for case in (dict(completed=778), dict(actor=90), dict(finished=2), dict(health=0),
                     dict(flags=4), dict(hit=False, hits=30, named_hits=29),
                     dict(target=444, target_health=3), dict(target=888),
                     dict(quest=999, kind=Kind.KILL, objective=777, hits=5, named_hits=5)):
            with self.subTest(case=case):
                self.assertEqual(self._finish_on_clear(**case)["killStepsWithHits"], 0)

    def test_final_hit_freshness_includes_the_completion_tick(self):
        for early in (True, False):
            for ticks, expected in ((40, 1), (41, 0)):
                with self.subTest(earlier_clear=early, ticks=ticks):
                    result = self._finish_on_clear(elapsed=ticks, earlier_clear=early)
                    self.assertEqual(result["killStepsWithHits"], expected)

    def test_reset_saturation_or_inconsistent_deltas_leave_hits_unknown(self):
        for hits, named in ((20, 17), (65535, 30), (23, 20)):
            p = Plant()
            p.driver.tick()
            p.tick(hits=hits, named_hits=named)
            p.tick(hits=27, named_hits=21)
            counts = p.driver.observations.summary()
            self.assertIsNone(counts["playerHits"])
            self.assertIsNone(counts["objectiveHits"])

    def test_tool_must_reconfirm_the_same_site_and_progress_after_hover(self):
        p = Plant()
        p.frame = search(kind=Kind.TOOL, position=(0., 8., 0.), destination=(-2., 8., 0.),
                         action=10, radius=0, controls=21, hover=0, done=0, total=3)
        p.driver.tick()
        p.tick()
        p.tick(hover=10, destination=(2., 8., 0.))
        p.tick(hover=10, done=1)
        self.assertEqual(p.driver.actions, 0)
        p.tick(hover=10)
        self.assertEqual(p.driver.pilot.placements, 1)

    def test_first_positive_hover_after_deadline_does_not_allow_input(self):
        p = Plant()
        p.hover()
        for _ in range(9):
            p.tick()
        with self.assertRaisesRegex(Stop, "hover"):
            p.tick(hover=2)
        self.assertFalse(p.driver.actions or p.ledger)

    def test_redrawn_recovery_reenters_only_when_stop_is_visible(self):
        p = Plant()
        p.frame = combat(health=32, controls=13, hover=0, action=9)
        p.driver.tick()
        p.tick()
        for _ in range(4):
            p.tick()
        self.assertEqual(p.point, p.layout.control(5))
        p.tick(hover=5)
        self.assertEqual(p.point, p.layout.control(9))
        p.tick(hover=9)
        self.assertEqual(p.driver.pilot.heals, 1)
        self.assertFalse(p.held or p.ledger)

    def test_search_step_stops_on_a_different_marker_radius_or_subject(self):
        for changes in (dict(radius=120), dict(controls=5), dict(destination=(240., 12., 0.))):
            p = Plant()
            p.frame = search(kind=Kind.INTERACT, source=Source.MARKER, controls=133, reach=3,
                             position=(0., 20., 0.), destination=(245., 12., 0.), radius=200)
            p.driver.tick()

            def change():
                p.hook = lambda: None
                p.frame = sample(p.frame, **changes)

            p.hook = change
            p.tick()
            self.assertLess(p.t, 1.18, changes)
            self.assertEqual([e[0] for e in p.events], ["reserve", "down", "up", "clear"])
            self.assertFalse(p.held or p.ledger)

    def test_guide_loss_cancels_a_step_even_if_a_marker_is_visible(self):
        p = Plant()
        p.frame = search(kind=Kind.ESCORT, controls=37, source=Source.NEARBY)
        p.driver.tick()
        def lose_guide():
            if p.frame.following:
                p.frame = sample(p.frame, source=Source.MARKER, controls=5)
        p.hook = lose_guide
        p.tick()
        self.assertLess(p.t, 1.18)
        self.assertEqual([e[0] for e in p.events], ["reserve", "down", "up", "clear"])
        self.assertFalse(p.held or p.ledger)

    def test_redrawn_target_reenters_once_and_needs_new_hover(self):
        for resolves in (True, False):
            p = Plant()
            p.frame = search(hover=0)
            p.driver.tick()
            p.tick()
            for _ in range(4):
                p.tick()
            self.assertEqual(p.point, p.layout.control(5))
            p.tick(hover=5)
            self.assertEqual(p.point, p.layout.control(7))
            self.assertEqual([e[0] for e in p.events], ["point"]*3)
            if resolves:
                p.tick(hover=7)
                self.assertEqual(p.driver.pilot.selections, 1)
            else:
                with self.assertRaisesRegex(Stop, "hover"):
                    for _ in range(12):
                        p.tick()
                self.assertEqual(len(p.events), 3)

    def test_two_live_frames_and_exact_hover_before_click(self):
        p = Plant()
        p.hover()
        p.tick(hover=1)
        p.driver.tick()  # duplicate
        self.assertEqual([e[0] for e in p.events], ["point"])
        p.tick(hover=2)
        self.assertEqual([e[0] for e in p.events], ["point", "reserve", "down", "up", "clear"])
        self.assertFalse(p.held or p.ledger)
        self.assertEqual(p.driver.pilot.casts, 1)

    def test_changed_target_or_ability_must_reconfirm_after_hover(self):
        p = Plant()
        p.hover()
        p.tick(hover=2, target=777)
        p.tick(hover=2, action=1)
        self.assertFalse(any(e[0]=="down" for e in p.events))
        p.tick(hover=1)
        self.assertEqual(p.driver.pilot.casts, 1)

    def test_snapshot_changes_after_reserve_abort_before_down(self):
        p = Plant()
        p.hover()
        p.changing = True
        p.tick(hover=2)
        self.assertEqual([e[0] for e in p.events], ["point", "reserve", "clear"])
        self.assertFalse(p.held or p.ledger)
        self.assertEqual(p.driver.pilot.casts, 0)

    def test_owner_loss_during_reservation_cannot_be_skipped(self):
        p = Plant()
        p.hover()
        original = p.reserve
        def replace_owner(key):
            ack = original(key)
            p.frame = sample(p.frame, actor=999)
            return ack
        p.reserve = replace_owner
        with self.assertRaises(Stop):
            p.tick(hover=2)
        self.assertFalse(p.ledger or p.held)
        self.assertEqual(p.driver.actions, 0)

    def test_no_audit_io_while_holding_movement(self):
        p = Plant()
        p.frame = search(controls=5)
        p.driver.tick()
        p.driver.log = lambda event, **data: self.assertFalse(p.held)
        def update():
            if p.held and p.frame.done == 1:
                p.frame = sample(p.frame, done=2)
        p.hook = update
        p.tick()

    def test_short_lease_dry_worker_or_manual_activity_never_authorizes(self):
        for attr, value in (("deadline_s", .04), ("alive", False), ("cancelled", True),
                            ("held", {"A"}), ("dry_run", True), ("point", (20, 20))):
            p = Plant()
            p.hover()
            setattr(p, attr, value)
            with self.assertRaises(Stop, msg=attr):
                p.tick(hover=2)
            self.assertFalse(any(event[0] == "down" for event in p.events))

    def test_focus_cancel_and_identity_loss_mid_step_always_release(self):
        for event in ("foreground", "stop", "zone", "complete", "player_down"):
            p = Plant()
            p.frame = search(controls=5)
            p.driver.tick()
            def changed():
                if p.held:
                    if event == "foreground":
                        p.refused = True
                    elif event == "stop":
                        p.cancelled = True
                    elif event == "complete":
                        p.frame = sample(p.frame, quest=999, finished=1, completed=222)
                    elif event == "player_down":
                        # Last-tick shared credit cannot keep W held or count
                        # as our completion when the character has died.
                        p.frame = sample(p.frame, health=0, quest=999, finished=1, completed=222)
                    else:
                        p.frame = sample(p.frame, zone=888)
            p.hook = changed
            with self.assertRaises(Stop, msg=event) as stopped:
                p.tick()
            self.assertEqual(stopped.exception.completed, event == "complete")
            self.assertEqual(p.events, [(action, "W") for action in ("reserve", "down", "up", "clear")])
            self.assertFalse(p.ledger or p.held)

    def test_lost_grid_releases_and_cancels_hover_until_reconfirmed(self):
        p = Plant()
        p.frame = search(controls=5)
        p.driver.tick()
        p.hook = lambda: setattr(p, "paused", True)
        p.tick()
        self.assertFalse(p.ledger or p.held)
        self.assertLess(p.t, 1.22)
        p.paused = False
        p.tick()
        self.assertEqual(len(p.events), 4)

    def test_unconfirmed_release_retains_independent_lease(self):
        p = Plant()
        p.hover()
        p.fail_up = True
        with self.assertRaises(Stop):
            p.tick(hover=2)
        self.assertEqual(p.ledger, {"MOUSE_LEFT"})
        self.assertFalse(any(e[0]=="clear" for e in p.events))

    def test_hover_timeout_never_falls_through_to_a_world_click(self):
        p = Plant()
        p.hover()
        with self.assertRaisesRegex(Stop, "hover"):
            for _ in range(16):
                p.tick()
        self.assertEqual(len(p.events), 1)
