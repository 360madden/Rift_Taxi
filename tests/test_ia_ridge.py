"""Local terrain feedback. No desktop, client or saved character data."""
from dataclasses import replace
import math
import unittest

from test_ia_policy import search
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move, Navigator, horizontal
from rift_taxi.ia.policy import Pilot, permits


def field(**fields):
    return replace(search(position=(0., 10., 0.), destination=(114., 33.9375, 0.),
                          controls=5, radius=120, done=0, total=5, hits=0, named_hits=0), **fields)


def settle(nav, frame, step, end, now):
    nav.sent(frame, step, now, step.seconds)
    after = replace(frame, position=end)
    assert not nav.observe(after, now+.09)
    assert nav.observe(after, now+.20)
    return after


def incline(nav, **fields):
    # Two uphill movements translated to the origin, keeping 1/64 precision.
    f = field(**fields)
    nav.observe(f, 1.)
    f = settle(nav, f, Move("W", .38, "close distance"), (1.9375, 11.265625, 1.171875), 1.4)
    f = settle(nav, f, Move("W", .14, "close distance"), (2.671875, 11.796875, 1.609375), 1.8)
    return f


class RidgeTests(unittest.TestCase):
    def test_two_settled_rises_turn_before_the_slide(self):
        nav = Navigator()
        f = incline(nav, destination=(96., 33., 58.))
        step = nav.approach(f, 2.1, stop_at=8, search_area=True)
        self.assertIn(step.key, ("A", "D"))
        self.assertEqual(nav.recoveries, 1)
        self.assertTrue(permits(f, step))
        self.assertEqual(nav.approach(f, 2.2, stop_at=8, search_area=True), step)
        self.assertEqual(nav.recoveries, 1)

    def test_no_contour_for_points_units_small_or_ambiguous_areas(self):
        for fields in (dict(radius=0), dict(radius=255), dict(radius=12), dict(controls=0),
                       dict(kind=Kind.ESCORT), dict(kind=Kind.TRAVEL), dict(kind=Kind.INTERACT),
                       dict(source=Source.NEARBY), dict(flags=128), dict(flags=1)):
            nav = Navigator()
            incline(nav, **fields)
            self.assertEqual(nav.recoveries, 0, fields)

    def test_new_objective_or_live_npc_cancels_the_offset(self):
        for fields in (dict(objective=93), dict(source=Source.NEARBY), dict(radius=125),
                       dict(destination=(97., 31., 59.)), dict(controls=0), dict(flags=128)):
            nav = Navigator()
            f = incline(nav, destination=(96., 33., 58.))
            self.assertEqual(nav.recoveries, 1)
            changed = replace(f, **fields)
            nav.observe(changed, 2.12)
            step = nav.approach(changed, 2.14, stop_at=8, search_area=True)
            self.assertEqual(step.key, "W", fields)
            nav.observe(f, 2.17)
            self.assertEqual(nav.approach(f, 2.17, stop_at=8, search_area=True).key, "W")

    def test_never_turn_during_slide_or_continue_on_a_drop(self):
        for fall in (False, True):
            nav = Navigator()
            f = incline(nav, destination=(96., 33., 58.))
            step = nav.approach(f, 2.1, stop_at=8, search_area=True)
            f = settle(nav, f, step, f.position, 2.4)
            probe = nav.approach(f, 2.61, stop_at=8, search_area=True)
            self.assertEqual(probe.key, "W")
            self.assertLessEqual(probe.seconds, .14)
            nav.sent(f, probe, 2.75, probe.seconds)
            with self.assertRaisesRegex(Stop, "grade" if fall else "settle"):
                for i in range(1, 9):
                    x, y, z = f.position
                    moving = replace(f, position=(x+i*.11, y-(1.2 if fall else .03*i), z))
                    self.assertFalse(nav.observe(moving, 2.75+i*.1))
                    self.assertIsNone(nav.approach(moving, 2.75+i*.1, stop_at=8, search_area=True))

    def test_lateral_clearance_rejoins_the_goal_without_a_hidden_heading(self):
        for rate in (3.14, -2.3, 4.1):
            for speed in (5.8, 6.4, 7.3):
                for initial in (0., -1.8, 2.25):
                    with self.subTest(rate=rate, speed=speed, heading=initial):
                        self.drive(rate, speed, initial)

    def test_minor_course_correction_or_shorter_second_rise(self):
        # A small heading adjustment is not a break in the climb. A
        # shorter second step can also straddle the top of the same ramp.
        for args in ((3.068254, 6.670802, 2.471940), (-2.242787, 6.913300, -2.182315)):
            with self.subTest(motion=args):
                self.drive(*args)

    def drive(self, rate, speed, heading):
        pilot = Pilot()
        f = field(destination=(60., 18., 0.))
        now = 1.
        maximum = 0.
        for _ in range(430):
            step = pilot.choose(f, now)
            if not step and not pilot.nav.settling:
                break
            if step:
                self.assertIsInstance(step, Move)
                self.assertTrue(permits(f, step))
                seconds = step.seconds + .006
                now += seconds
                pilot.sent(f, step, now, seconds)
                if step.key == "W":
                    x, _, z = f.position
                    x += math.cos(heading)*speed*seconds
                    z += math.sin(heading)*speed*seconds
                    # A ramp steepens into a narrow rock face. Outside
                    # its flanks there is a gentle route back to the goal.
                    ramp = max(0., min(x-10., 26.-x, 5., (13.-abs(z))*.5))
                    self.assertFalse(17.6 <= x < 22. and abs(z)<5., (x, z))
                    y = 10.+.13*x+.5*ramp
                    maximum = max(maximum, abs(z))
                    f = replace(f, position=tuple(round(value*64)/64 for value in (x, y, z)))
                else:
                    heading += seconds*rate*(1 if step.key=="D" else -1)
            now += .1
        self.assertGreater(maximum, 5.)
        self.assertLessEqual(horizontal(f.position, f.destination), 8.)
        self.assertLessEqual(pilot.nav.travelled, 96.)
        self.assertIn(pilot.nav.recoveries, (1, 2))
