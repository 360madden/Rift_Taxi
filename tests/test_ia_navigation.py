"""Closed-loop movement fixtures, no desktop and no RIFT game interactions.

The synthetic plant deliberately hides body angle and turn convention from
the navigator. Only quantized positions and actual input durations return.
"""
import math
import unittest
from dataclasses import replace

from test_ia_link import example
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, Source
from rift_taxi.ia.navigation import Navigator, horizontal


def scene(position, destination):
    return replace(Frame.decode(example()), position=position, destination=destination,
                   flags=0, action=0, source=Source.MARKER)


def drive(turn_speed, heading, speed, *, blocked=0, steps=120):
    """Simulate a flat surface, with the first few translations obstructed."""
    nav = Navigator()
    now = 1.
    pos, goal = (0., 0., 0.), (58., 0., -53.)
    transcript = []
    for _ in range(steps):
        frame = scene(pos, goal)
        nav.observe(frame, now)
        if horizontal(pos, goal) < 5:
            break
        move = nav.approach(frame, now, stop_at=4)
        if not move:
            now += .12
            continue
        transcript.append(move.key)
        assert .03 <= move.seconds <= .40
        length = move.seconds + .008
        now += length
        nav.sent(frame, move, now, length)
        if move.key == "W":
            if blocked:
                blocked -= 1
            else:
                pos = tuple(round(64*v)/64 for v in (pos[0]+math.cos(heading)*speed*length,
                                                      0, pos[2]+math.sin(heading)*speed*length))
        else:
            heading += length*turn_speed*(1 if move.key == "D" else -1)
        now += .25
    return horizontal(pos, goal), transcript, nav


class CourseTests(unittest.TestCase):
    def test_reaches_marker_with_unknown_start_and_reversed_turns(self):
        for rate in (3.14, -2.3, 4.4):
            for heading in (0, -3.1, math.pi/2, 2.41):
                for speed in (5.1, 7.6):
                    with self.subTest(rate=rate, heading=heading, speed=speed):
                        remaining, transcript, nav = drive(rate, heading, speed)
                        self.assertLess(remaining, 5)
                        self.assertIn("W", transcript)
                        self.assertLess(nav.travelled, 105)

    def test_blockage_recovery_is_finite(self):
        distance, transcript, nav = drive(3.14, 0, 6, blocked=1)
        self.assertLess(distance, 5)
        self.assertGreaterEqual(nav.recoveries, 1)
        self.assertIn(transcript[1], ("A", "D"))
        with self.assertRaisesRegex(Stop, "obstructed"):
            drive(3.14, 0, 6, blocked=100)

    def test_stops_on_strafing_or_unsafe_grade(self):
        nav = Navigator()
        frame = scene((0., 0., 0.), (-40., 0., 0.))
        step = nav.approach(frame, 1., stop_at=5)
        nav.sent(frame, step, 1.2, .2)
        self.assertFalse(nav.observe(frame, 1.24))
        frame = replace(frame, position=(1., 0., 0.))
        self.assertFalse(nav.observe(frame, 1.37))
        self.assertTrue(nav.observe(frame, 1.48))
        turn = nav.approach(frame, 1.5, stop_at=5)
        self.assertIn(turn.key, ("A", "D"))
        nav.sent(frame, turn, 1.8, .3)
        with self.assertRaisesRegex(Stop, "turn"):
            nav.observe(replace(frame, position=(1., 0., 1.5)), 2.1)

        nav = Navigator()
        nav.sent(frame, step, 1.2, .2)
        with self.assertRaisesRegex(Stop, "grade"):
            nav.observe(replace(frame, position=(2., -2., 0.)), 1.5)

    def test_no_motion_for_missing_destination_or_unsafe_vertical(self):
        nav = Navigator()
        frame = scene((5., 3., 2.), None)
        self.assertIsNone(nav.approach(frame, 1., stop_at=4))
        near = replace(frame, destination=(5., 3., 4.))
        self.assertIsNone(nav.approach(near, 2., stop_at=4))
        cliff = replace(frame, source=Source.NEARBY, destination=(25., -25., 6.))
        self.assertIsNone(nav.approach(cliff, 3., stop_at=4))

    def test_point_marker_outside_the_trial_area_never_starts_a_partial_trip(self):
        nav = Navigator()
        start = scene((0., 8., 0.), (157., 48., 0.))
        self.assertTrue(nav.observe(start, 1.))
        self.assertIsNone(nav.approach(start, 1., stop_at=2))
        # Even a player already partway up a hill is still subject to
        # the original trial limits, independent of the local gradient.
        moved = replace(start, position=(18., 30., 0.))
        self.assertTrue(nav.observe(moved, 2.))
        self.assertIsNone(nav.approach(moved, 2., stop_at=2))
        lateral = replace(moved, destination=(220., 30., 0.))
        self.assertIsNone(nav.approach(lateral, 2., stop_at=2))
        reachable = replace(moved, destination=(100., 29., 0.))
        self.assertEqual(nav.approach(reachable, 2., stop_at=2).key, "W")

    def test_wait_for_settled_translation_before_allowing_a_second_step(self):
        # Relative coordinates from a downhill run. A released W still
        # yielded three new X/Z samples, the last after the old 140 ms wait.
        nav = Navigator()
        start = scene((0., 0., 0.), (0., 0., 40.))
        step = nav.approach(start, 1., stop_at=12)
        nav.sent(start, step, 1.127, .127)
        for dt, pos in ((.10, (.04, -.42, 1.15)), (.19, (.09, -.95, 1.92))):
            changed = replace(start, position=pos)
            self.assertFalse(nav.observe(changed, 1.127+dt))
            self.assertIsNone(nav.approach(changed, 1.127+dt, stop_at=12))
        self.assertTrue(nav.observe(changed, 1.437))
        self.assertAlmostEqual(nav.travelled, math.hypot(.09, 1.92))

    def test_slope_slows_next_step_but_continuous_drift_and_falls_stop(self):
        nav = Navigator()
        start = scene((0., 0., 0.), (30., 0., 0.))
        nav.sent(start, nav.approach(start, 1., stop_at=2), 1.14, .14)
        slope = replace(start, position=(.9, .6, 0.))
        nav.observe(slope, 1.25)
        self.assertTrue(nav.observe(slope, 1.35))
        step = nav.approach(slope, 1.36, stop_at=2)
        self.assertLessEqual(step.seconds, .14)
        nav.sent(slope, step, 1.5, .14)
        with self.assertRaisesRegex(Stop, "settle"):
            for i in range(1, 9):
                nav.observe(replace(slope, position=(.9+i*.16, .6, 0.)), 1.5+i*.1)

    def test_excessive_speed_still_stops_before_any_further_input(self):
        nav = Navigator()
        start = scene((0., 0., 0.), (40., 0., 0.))
        nav.sent(start, nav.approach(start, 1., stop_at=2), 1.14, .14)
        with self.assertRaisesRegex(Stop, "speed"):
            nav.observe(replace(start, position=(3., 0., 0.)), 1.36)
