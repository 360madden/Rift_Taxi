"""Regression checks for offline IA steering on invented terrain.

Run python -B -m unittest discover -s tests -p test_ia_field_guidance.py.
The map is explicit, never discovered by an installed or physical driver.
The controller cannot inspect the simulation's absolute heading or its keys.
"""
from dataclasses import replace
import math
import unittest

from rift_taxi.ia.link import Frame, Kind, Source
from rift_taxi.ia.navigation import ApproachStop, Move, Navigator
from rift_taxi.ia.policy import Click, Pilot
from scripts.ia_field.geometry import Field
from scripts.ia_field.guidance import FieldGuide
from test_ia_field import floor, wall
from test_ia_field_pair import Travel
from test_ia_link import example


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.field = Field(floor(), wall(7., -4., 4.))
        self.frame = replace(Frame.decode(example()), position=(0., 8., 0.),
                             destination=(16., 8., 0.), flags=0, done=0, total=2)

    def test_no_blind_attack_but_no_invented_los_on_an_unmapped_trial(self):
        self.assertIsInstance(Pilot().choose(self.frame, 0.), Click)
        pilot = Pilot()
        pilot.nav = Navigator(guide=FieldGuide(self.field))
        self.assertIsInstance(pilot.choose(self.frame, 0.), Move)
        other = replace(self.frame, destination=(5., 8., 0.), target=8765)
        self.assertIsInstance(pilot.choose(other, .11), Click)
        # A heal must not be deferred in favor of an easier shot.
        from test_ia_policy import combat
        heal = combat(action=9, health=40, controls=13)
        self.assertEqual(pilot.choose(heal, .22).button, 9)

    def test_changed_goal_recomputes_and_mismatched_elevation_stops(self):
        guide = FieldGuide(self.field)
        turn, remaining = guide.steer(self.frame, self.frame.destination, 2.)
        self.assertGreater(abs(turn), .3)
        self.assertGreater(remaining, 14.)
        other = replace(self.frame, destination=(0., 8., -17.))
        turn, remaining = guide.steer(other, other.destination, 2.)
        self.assertAlmostEqual(turn, -math.pi/2)
        self.assertAlmostEqual(remaining, 15.)
        with self.assertRaises(ApproachStop):
            guide.steer(replace(other, position=(0., 20., 0.)), other.destination, 2.)

    def test_a_rounded_sight_line_cannot_graze_cover(self):
        # Actual coordinates just inside a solid edge can quantize to
        # the clear side. Only the planner gets the extra uncertainty.
        f = Field(floor(), wall(6., -1., -.003))
        self.assertIsNone(f.sight((0., 0.), (16., 0.)))
        self.assertEqual(f.sight((0., -.005), (16., -.005)), "wall")
        self.assertTrue(FieldGuide(f).covered(self.frame))

    def test_walk_around_wall_using_observations_not_supplied_yaw(self):
        for rate in (-2.4, math.pi):
            with self.subTest(rate=rate):
                plant = Travel(self.field, None, (0., 0.), heading=.18, rate=rate, seconds=18)
                plant.driver.pilot.nav = Navigator(guide=FieldGuide(self.field))
                result = plant.run()
                self.assertFalse(result["contacts"], result)
                self.assertTrue(result["released"])
                self.assertLess(math.dist((plant.x, plant.z), (16., 0.)), 2.)
                self.assertLessEqual(result["forwardPresses"], 4)
                self.assertGreater(result["runningTurns"], 0)
                self.assertFalse(result["modelCompleted"])

    def test_no_route_does_not_start_a_forward_probe(self):
        sealed = Field(floor(12), wall(7., -12., 12.))
        guide = FieldGuide(sealed)
        nav = Navigator(guide=guide)
        frame = replace(self.frame, kind=Kind.TRAVEL, source=Source.MARKER,
                        action=0, destination=(10., 8., 0.))
        nav.observe(frame, 0.)
        with self.assertRaisesRegex(ApproachStop, "corridor"):
            nav.approach(frame, 0., stop_at=1.8)

    def test_an_unknown_course_needs_terrain_room_in_all_directions(self):
        # A stationary clearance disk can rule out a nearby body but
        # cannot see the first steep slope behind the player.
        t = floor()
        for z in range(-32, 33, 2):
            t.heights[-4, z] = 12.
        guide = FieldGuide(Field(t, []))
        self.assertFalse(guide.room(self.frame, None, 6.4))
        self.assertFalse(guide.room(self.frame, math.pi, 6.4))
        self.assertTrue(guide.room(self.frame, 0., 6.4))

    def test_lost_room_during_a_running_turn_ends_forward_authority(self):
        # This injected guide starts clear and then reports a hazard.
        # A position during a held turn cannot calibrate yaw, but it
        # must still be able to stop the run before the next sample.
        class Narrowing:
            def covered(self, frame):
                return False

            def steer(self, frame, goal, stop_at):
                return .2, 15.

            def room(self, frame, course, speed):
                return frame.position[0] < 1.

        nav = Navigator(guide=Narrowing())
        frame = replace(self.frame, action=0, reach=4)
        nav.observe(frame, 0.)
        move = nav.approach(frame, 0., stop_at=3.4)
        run = nav.begin_run(frame, move, 0.)
        newer = replace(frame, position=(1., 8., 0.), clock=frame.clock+11)
        self.assertIsNone(run.advance(newer, .11, turning=True))
        self.assertLessEqual(run.until, .11)

    def test_reversal_in_tight_space_does_not_probe_into_the_wall(self):
        # Calibrate with real position feedback on a short first turn.
        # Now an about-face, close to a wall, needs a second in-place
        # correction before a forward probe can safely measure the result.
        nav = Navigator(guide=FieldGuide(Field(floor(), wall(1., -10., 10.))))
        f = replace(self.frame, position=(-1., 8., -1.), action=0)
        nav.observe(f, 0.)

        def settle(key, dt, t, pos):
            nonlocal f
            nav.sent(f, Move(key, dt, "test"), t, dt)
            f = replace(f, position=pos)
            self.assertFalse(nav.observe(f, t+.07))
            self.assertTrue(nav.observe(f, t+.18))

        settle("W", .17, .2, (-1., 8., 0.))
        settle("A", .25, .7, f.position)
        settle("W", .14, 1.1, (-.4, 8., .6))
        f = replace(f, destination=(-14., 8., -10.))
        first = nav.approach(f, 1.3, stop_at=2.)
        self.assertIn(first.key, ("A", "D"))
        settle(first.key, first.seconds, 1.65, f.position)
        next_move = nav.approach(f, 1.86, stop_at=2.)
        self.assertEqual(next_move.key, first.key)
        self.assertLessEqual(next_move.seconds, .28)
