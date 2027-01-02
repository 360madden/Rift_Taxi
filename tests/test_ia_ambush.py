"""Offline regression for a hostile ambush during a continuous IA approach.

A small synthetic field runs the real Driver against a private heading and
a simulated ability bar. A separate policy fixture checks the prerequisites
for turning without a ready spell. No game input or recorded player data.
"""
import math
import unittest
from dataclasses import replace

from test_ia_driver import Plant
from test_ia_guard import sample
from test_ia_policy import combat, search
from test_ia_stride import Road
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move
from rift_taxi.ia.policy import Click, Pilot, can_continue, permits


class Ambush(Road):
    """Only the fake game can unlock an attack, report damage and clear combat."""

    def __init__(self, sign=1, *, responsive=True, loss=True):
        self.ambushed = self.shot = self.cleared = None
        self.responsive, self.loss = responsive, loss
        self.enemy = None
        super().__init__(length=100., heading=1.1, rate=sign*math.pi)

    def publish(self):
        super().publish()
        f = replace(self.frame, kind=Kind.KILL, controls=5, reach=35, health=100,
                    done=1, total=2, hits=0, named_hits=0)
        self.frame = f
        if self.ambushed is None:
            if self.x < 28.:
                return
            self.ambushed = self.t
            # A short run from the side, then a stationary caster.
            self.bearing = self.heading+math.radians(115)
            self.origin = self.x, self.z
        if self.shot and self.t-self.shot >= .23:
            self.cleared = self.cleared or self.t
            self.frame = replace(f, hits=1, health=98)
            return
        dt = self.t-self.ambushed
        gap = 4.2-min(1.2, max(0., dt-.55)*5.)
        x = self.origin[0]+math.cos(self.bearing)*gap
        z = self.origin[1]+math.sin(self.bearing)*gap
        self.enemy = (round(x*64)/64, 8., round(z*64)/64)
        angle = math.atan2(z-self.z, x-self.x)-self.heading
        ready = self.responsive and math.cos(angle) > .62 and not self.shot
        hp = 100 if not self.loss or dt < .32 else 98-2*int(dt/2.)
        self.frame = replace(f, source=Source.ATTACKER, flags=129, health=hp,
                             target=19, target_health=100, destination=self.enemy,
                             action=1 if ready else 0, hover=int(self.point == self.layout.control(1)))

    def send(self, key, down):
        if key != "MOUSE_LEFT":
            if key == "W" and down:
                assert self.frame.source == Source.MARKER and not self.frame.combat
            return super().send(key, down)
        assert self.frame.action == self.frame.hover == 1 and self.frame.target == 19
        if not down:
            self.shot = self.t
        return Plant.send(self, key, down)

    def simulate(self, limit=5.):
        while self.t < 20 and (self.ambushed is None or self.t-self.ambushed < limit):
            self.driver.tick()
            if self.cleared and len(self.forward()) > 1:
                break
            self.elapse(.023)
        self.assert_released()
        assert self.ambushed is not None


class AmbushTests(unittest.TestCase):
    def test_face_then_wait_for_a_real_slot_and_resume_the_same_goal(self):
        for sign in (1, -1):
            with self.subTest(sign=sign):
                field = Ambush(sign)
                field.simulate()
                self.assertIsNotNone(field.shot)
                self.assertLess(field.shot-field.ambushed, 3.)
                self.assertEqual(field.driver.pilot.casts, 1)
                self.assertIsNotNone(field.cleared)
                self.assertEqual(len(field.forward()), 2)
                # It can resume immediately on the first confirmed clear.
                self.assertGreaterEqual(field.forward()[-1], field.cleared)
                # The attacker and its damage do not cover a kill step.
                obs = field.driver.observations.summary()
                self.assertEqual((obs['playerHits'], obs['objectiveHits'], obs['killStepsWithHits']), (1, 0, 0))

    def test_never_invent_a_ready_ability_or_spin_indefinitely(self):
        for loss in (False, True):
            with self.subTest(loss=loss):
                field = Ambush(responsive=False, loss=loss)
                field.simulate()
                self.assertEqual(field.driver.pilot.casts, 0)
                self.assertEqual(len(field.forward()), 1)
                turns = [key for key, down, t in field.edges if t > field.ambushed and down]
                self.assertEqual(bool(turns), loss)
                self.assertLessEqual(len(turns), 3)
                self.assertTrue(all(key == 'D' for key in turns))

    def test_persistent_incoming_damage_and_no_response_stops_promptly(self):
        field = Ambush(responsive=False)
        with self.assertRaisesRegex(Stop, 'under attack'):
            field.simulate(14.)
        field.assert_released()
        self.assertLess(field.t-field.ambushed, 12.)
        self.assertEqual(field.driver.pilot.casts, 0)

    def test_turn_lease_cancels_on_target_drift_hit_or_newly_ready_button(self):
        frame = combat(position=(0., 8., 0.), destination=(-2., 8., -2.),
                       source=Source.ATTACKER, flags=129, action=0)
        turn = Move("D", .2, "face selected enemy")
        self.assertTrue(permits(frame, turn))
        self.assertFalse(permits(frame, Move("W", .12, "no walking to guess facing")))
        self.assertFalse(permits(frame, Move("A", .37, "too long")))
        self.assertTrue(can_continue(frame, turn, sample(frame)))
        for update in (dict(target=775), dict(target_health=84), dict(health=75), dict(hits=23),
                       dict(flags=1), dict(flags=131), dict(source=Source.OBJECTIVE),
                       dict(position=(.05, 8., 0.)), dict(destination=(-2., 8., -1.5)),
                       dict(action=2), dict(controls=4)):
            self.assertFalse(can_continue(frame, turn, sample(frame, **update)), update)
        self.assertFalse(permits(frame, Click(1, "no ready ability")))
        self.assertTrue(permits(sample(frame, action=1), Click(1, "now ready")))

    def test_stale_unmeasured_or_changed_approach_cannot_authorize_a_turn(self):
        # Use a fresh positive control in the same coordinates. Learn a
        # real +45 degree response to D from two forward displacements.
        for case in ("eligible", "unmeasured", "stale", "casting", "replaced", "cooldown",
                     "in front", "low", "assist", "not fighting", "distant", "unbound"):
            with self.subTest(case=case):
                p = Pilot()
                f = search(controls=5, position=(0., 8., 0.), health=100)
                p.nav.observe(f, 0.)
                for key, up, pos in (("W", .2, (1., 8., 0.)), ("D", .7, (1., 8., 0.)),
                                     ("W", 1.1, (1.6, 8., .6))):
                    if case == "unmeasured" and key == "D":
                        continue
                    duration = .25 if key == "D" else .14
                    p.sent(f, Move(key, duration, "calibration"), up, duration)
                    f = replace(f, position=pos)
                    p.nav.observe(f, up+.08)
                    self.assertTrue(p.nav.observe(f, up+.18))
                a = replace(f, source=Source.ATTACKER, flags=129, target=81,
                            target_health=100, destination=(-1., 8., .6))
                if case == "in front":
                    a = replace(a, destination=(3., 8., 2.))
                elif case == "distant":
                    a = replace(a, destination=(-15., 8., .6))
                elif case == "cooldown":
                    p.sent(replace(a, action=1), Click(1, "recent shot"), 1.35, .045)
                at = 6. if case == "stale" else 1.4
                self.assertIsNone(p.choose(a, at))
                for i in range(1, 7):
                    self.assertIsNone(p.choose(sample(a, i), at+i*.1))
                change = {"casting": dict(flags=131), "replaced": dict(target=82),
                          "assist": dict(source=Source.ASSIST), "not fighting": dict(flags=0),
                          "unbound": dict(controls=4)}.get(case, {})
                newer = sample(a, 7, health=54 if case == "low" else 98, **change)
                action = p.choose(newer, at+.7)
                if case == "eligible":
                    self.assertIsInstance(action, Move)
                    self.assertEqual(action.key, "D")
                else:
                    self.assertIsNone(action)
