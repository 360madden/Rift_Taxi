"""Natural forward travel and cancellation against independent 10 Hz motion."""
import math
import unittest
from dataclasses import asdict

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import search
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import horizontal
from rift_taxi.release_supervisor import ReleaseState


class Road(Plant):
    """The driver sees only rendered positions, never yaw, terrain or velocity."""

    def __init__(self, length=72., heading=0., speed=6.4, rate=3.14, period=.1):
        super().__init__()
        self.driver.guard.deadline = 90.
        self.x = self.z = self.lift = 0.
        self.heading, self.speed, self.rate, self.period = heading, speed, rate, period
        self.goal = (length, 8., 0.)
        self.ground = lambda x, z: 8.
        self.interval = int(self.t/period)
        self.edges, self.rows = [], []
        self.heartbeat = 0
        self.overlap = 0.
        self.changes = {}
        self.frozen = False
        self.publish()

    def publish(self):
        xyz = self.x, self.ground(self.x, self.z)+self.lift, self.z
        self.frame = sample(search(kind=Kind.TRAVEL, controls=4, done=0, total=1, reach=0,
                                   destination=self.goal, position=tuple(round(x*64)/64 for x in xyz)),
                            self.interval, **self.changes)

    def log(self, event, **fields):
        assert not self.held, "controller file access under input"
        self.rows.append(dict(event=event, at=self.t, **fields))

    def renew(self):
        if self.ledger:
            self.heartbeat += 1
        return super().renew()

    def send(self, key, down):
        assert key != "MOUSE_LEFT"
        self.edges.append((key, down, self.t))
        return super().send(key, down)

    def elapse(self, seconds):
        change = self.rate*seconds*(int("D" in self.held)-int("A" in self.held))
        if "W" in self.held:
            self.x += self.speed*seconds*math.cos(self.heading+change/2)
            self.z += self.speed*seconds*math.sin(self.heading+change/2)
            self.overlap += seconds*bool(change)
        self.heading += change
        super().elapse(seconds)
        step = int(self.t/self.period)
        if not self.frozen and self.interval != step:
            self.interval = step
            self.publish()

    def distance(self):
        return horizontal((self.x, 0., self.z), self.goal)

    def drive(self, limit=40):
        while self.t < limit:
            self.driver.tick()
            if not self.driver.pilot.nav.settling and self.distance() <= 1.85:
                return
            self.elapse(.023)
        raise AssertionError(("unreached", self.distance(), self.edges[-4:]))

    def forward(self):
        return [at for key, down, at in self.edges if key == "W" and down]


class Ledger:
    """Use the real child state machine with a simulated clock and no device."""
    dry_run = False
    alive = True

    def __init__(self, p):
        self.p = p
        self.rows = [dict(event="ready", pid=42, dryRun=False, monotonicSeconds=p.t)]
        self.state = ReleaseState(ttl_s=.7, clock=lambda: p.t, release=lambda k: False)

    def command(self, name, key=None):
        status = self.state.command(name, key)
        self.rows.append(dict(event="command", action=name, key=key,
                              monotonicSeconds=self.p.t, status=status))
        return status

    def reserve(self, key):
        self.p.reserve(key)
        return self.command("reserve", key)

    def clear(self, key):
        self.p.clear(key)
        return self.command("clear", key)

    def renew(self):
        return self.command("renew")

    def finish(self):
        status = self.command("stop")
        self.rows.append(dict(event="stop", monotonicSeconds=self.p.t, **status))
        self.p.log("stop", status=status, released=True)
        self.p.assert_released()
        pilot = self.p.driver.pilot
        obs = self.p.driver.observations
        return dict(admitted=True, foreground=True, released=True, completed=True, lateQuestEvent=False,
                    actions=self.p.driver.actions, invalid=self.p.driver.invalid, casts=pilot.casts,
                    selections=pilot.selections, interactions=pilot.interactions, placements=pilot.placements,
                    heals=pilot.heals, observations=obs.summary(completed=True),
                    combatAtCompletion=obs.combat_at_completion)


def recorded_road(*, advance_during_reserve=False):
    p = Road(length=36, heading=.51)
    p.driver.worker = worker = Ledger(p)
    if advance_during_reserve:
        # Publish a new, still eligible position during exactly the first
        # nested ACK. The W lease remains good. The old turn may not fire.
        original = worker.reserve

        def delayed(key):
            status = original(key)
            if key != "W":
                worker.reserve = original
                p.elapse(.101)
            return status

        worker.reserve = delayed
    proof = dict(observed=p.t, scope=asdict(p.driver.guard.scope), frame=asdict(p.frame),
                 desktop=dict(pid=42, foreground=True))
    p.log("start", scope=proof["scope"], deadline=p.driver.guard.deadline)
    p.drive()
    try:
        p.tick(quest=0, objective=0, source=Source.NONE, kind=Kind.IDLE, target=0, destination=None,
               completed=222, finished=1, done=None, total=None, action=0, hits=0, named_hits=0)
    except Stop as stop:
        assert stop.completed
    else:
        raise AssertionError("missing stop")
    return proof, worker.finish(), p.rows, worker.rows


class StrideTests(unittest.TestCase):
    def test_straight_run_uses_one_press_and_fresh_release_heartbeats(self):
        for speed, period in ((5.1, .1), (6.4, .11), (7.6, .1)):
            with self.subTest(speed=speed, period=period):
                p = Road(speed=speed, period=period)
                p.drive()
                self.assertEqual(len(p.forward()), 1)
                self.assertEqual(len(p.edges), 2)
                self.assertGreater(p.heartbeat, 15)
                self.assertGreater(p.distance(), .35)
                self.assertLess(p.x, p.goal[0])
                self.assertAlmostEqual(p.driver.pilot.nav.travelled, p.x, delta=.15)
                self.assertFalse(p.held or p.ledger)

    def test_corrections_turn_without_interrupting_forward_travel(self):
        for heading, rate in ((.5, 3.14), (-.57, 2.4), (.41, -2.5)):
            with self.subTest(heading=heading, rate=rate):
                p = Road(heading=heading, rate=rate)
                p.drive()
                self.assertGreater(p.overlap, .06)
                self.assertEqual(len(p.forward()), 1)
                self.assertLessEqual(len(p.edges), 12)
                self.assertLess(abs(p.heading), .25)
                self.assertFalse(p.held or p.ledger)

    def test_new_position_during_turn_ack_cancels_only_the_stale_turn(self):
        _, result, rows, ledger = recorded_road(advance_during_reserve=True)
        holds = [row["run"] for row in rows if "run" in row]
        self.assertEqual(len(holds), 1)
        turns = holds[0]["turns"]
        self.assertTrue(turns[0]["cancelled"])
        self.assertNotIn("down", turns[0])
        self.assertGreater(turns[1]["down"], holds[0]["down"]+.2)
        self.assertEqual(result["actions"], len(turns))
        self.assertEqual(sum(e.get("action") == "reserve" for e in ledger), len(turns)+1)

    def test_wide_bends_and_rolling_ground_keep_the_same_forward_press(self):
        for heading in (-1.7, 1.42, .95):
            with self.subTest(heading=heading):
                p = Road(heading=heading, length=46.)
                p.ground = lambda x, z: 8.+1.1*math.sin(x*.35)
                p.drive()
                self.assertEqual(len(p.forward()), 1)
                self.assertGreater(p.overlap, .15)
                self.assertLess(p.driver.pilot.nav.travelled, 53.)
                p.assert_released()

    def test_unknown_turn_sign_near_the_bend_limit_uses_a_smaller_probe(self):
        # The sign is learned from actual travel, never from the control
        # name. Do not spend a full initial turn near the reversal limit.
        for heading in (-1.7, 1.7):
            with self.subTest(heading=heading):
                p = Road(heading=heading, rate=-2.8)
                p.drive()
                self.assertEqual(len(p.forward()), 1)
                self.assertLess(p.edges[2][2]-p.edges[1][2], .08)
                self.assertLess(p.distance(), 1.85)
                p.assert_released()

    def test_actual_reversal_requires_a_stationary_reorientation(self):
        p = Road(heading=2.7)
        p.drive()
        self.assertEqual([k for k, _, _ in p.edges[:3]], ["W", "W", "A"])
        self.assertLessEqual(p.edges[1][2]-p.edges[0][2], .2)
        p.assert_released()

    def test_stop_during_forward_or_a_running_turn_releases_every_key(self):
        for mode in ("cancel", "focus", "fall", "zone", "stale", "worker", "pointer", "turn"):
            with self.subTest(mode=mode):
                p = Road(heading=.55 if mode == "turn" else 0.)
                when = []
                def interrupt():
                    if when or not p.held:
                        return
                    if (len(p.held) < 2 if mode == "turn" else p.t < 2.1):
                        return
                    when.append(p.t)
                    if mode == "focus":
                        p.refused = True
                    elif mode == "fall":
                        p.lift = -2.
                    elif mode == "zone":
                        p.changes["zone"] = 777
                    elif mode == "stale":
                        p.frozen = True
                    elif mode == "worker":
                        p.alive = False
                    elif mode == "pointer":
                        p.point = (33, 33)
                    else:
                        p.cancelled = True
                p.hook = interrupt
                with self.assertRaises(Stop):
                    p.drive()
                self.assertTrue(when)
                self.assertFalse(p.held or p.ledger)
                self.assertLess(p.edges[-1][2]-when[0], .36)
                self.assertEqual(len(p.forward()), 1)

    def test_no_renewal_on_a_frozen_frame_or_stationary_obstruction(self):
        p = Road(speed=0.)
        with self.assertRaisesRegex(Stop, "obstructed"):
            p.drive()
        self.assertEqual(p.heartbeat, 0)
        self.assertFalse(p.held or p.ledger)
        self.assertLessEqual(len(p.forward()), 3)

    def test_heartbeat_cannot_revive_lapsed_or_inconsistent_forward_authority(self):
        # Corrupt only the response to the first renewal. No test uses
        # the Windows sender. Even a fresh-looking deadline cannot
        # retroactively fill a gap in the previous interval.
        for fault in ("expired", "missing", "extra", "stopped", "late", "too-long", "failure"):
            with self.subTest(fault=fault):
                p = Road()
                original = p.renew

                def damaged():
                    if fault == "late":
                        p.t += .71
                    if fault == "failure":
                        raise OSError("disconnected worker")
                    ack = original()
                    if fault == "expired":
                        ack["deadlineMonotonicSeconds"] = p.t
                    if fault == "too-long":
                        ack["deadlineMonotonicSeconds"] = p.t+7.
                    if fault in ("missing", "extra"):
                        ack["possibleHeld"] = [] if fault == "missing" else ["A", "W"]
                    if fault == "stopped":
                        ack["stopped"] = True
                    return ack

                p.renew = damaged
                with self.assertRaises((Stop, OSError)) as error:
                    p.drive()
                self.assertRegex(str(error.exception), "lease|worker")
                self.assertEqual(len(p.edges), 2)
                p.assert_released()

    def test_running_turn_rechecks_fresh_scope_and_exact_lease_before_down(self):
        for fault in ("scope", "covered", "missing", "extra", "refused", "throw"):
            with self.subTest(fault=fault):
                p = Road(heading=.56)
                reserve, send = p.reserve, p.send

                def damage(key):
                    ack = reserve(key)
                    if key != "W":
                        if fault == "scope":
                            p.frame = sample(p.frame, actor=9923)
                        if fault == "covered":
                            p.paused = True
                        if fault in ("missing", "extra"):
                            ack["possibleHeld"] = [key] if fault == "missing" else ["A", "D", "W"]
                    return ack

                def uncertain(key, down):
                    # The edge may have reached the device before the error.
                    ok = send(key, down)
                    if key != "W" and down:
                        if fault == "throw":
                            raise OSError("uncertain turn")
                        if fault == "refused":
                            return False
                    return ok

                p.reserve, p.send = damage, uncertain
                with self.assertRaises((Stop, OSError)):
                    p.drive()
                self.assertEqual(len(p.edges), 4 if fault in ("refused", "throw") else 2)
                self.assertEqual(p.edges[-1][:2], ("W", False))
                p.assert_released()

    def test_uncertain_turn_up_keeps_emergency_lease_and_still_releases_forward(self):
        p = Road(heading=.52)
        send = p.send

        def refuse_turn_up(key, down):
            if not down and key != "W":
                return False
            return send(key, down)

        p.send = refuse_turn_up
        with self.assertRaises(Stop):
            p.drive()
        self.assertEqual(p.ledger, {"A"})
        self.assertEqual(p.held, {"A"})
        self.assertEqual(p.edges[-1][:2], ("W", False))
        self.assertNotIn(("clear", "A"), p.events)

    def test_no_turn_response_stops_after_two_calibration_attempts(self):
        p = Road(heading=.65, rate=0.)
        with self.assertRaisesRegex(Stop, "course feedback"):
            p.drive()
        self.assertLess(p.x, 10.)
        p.assert_released()

    def test_delayed_first_translation_keeps_one_hold_on_an_open_approach(self):
        class SlowStart(Road):
            def publish(self):
                # The next game update can precede the first translation.
                # The first *moving* update is then more than 200 ms out.
                super().publish()
                if "W" in self.held:
                    self.speed = 6.4

        for period in (.105, .115, .119):
            with self.subTest(period=period):
                p = SlowStart(speed=0., period=period)
                p.drive()
                self.assertEqual(len(p.forward()), 1)
                p.assert_released()

    def test_capture_straddling_steering_up_does_not_also_release_forward(self):
        class SlowCapture(Road):
            def read(self):
                if self.held.intersection(("A", "D")):
                    self.elapse(.028)
                return super().read()

        p = SlowCapture(heading=.51)
        p.drive()
        self.assertEqual(len(p.forward()), 1)
        p.assert_released()
