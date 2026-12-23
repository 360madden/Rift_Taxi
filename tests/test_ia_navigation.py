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
