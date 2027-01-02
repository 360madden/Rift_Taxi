"""Stationary heading checks for the optional local IA reader.

All sources here are process-free, synthetic memory and grid fixtures.
The tests must be runnable without a game, desktop, accounts or input.
"""
from dataclasses import asdict, replace
import math
import struct
import unittest

from test_native_candidate import MemoryFixture, WINTER
from test_ia_guard import sample
from test_ia_link import example
from rift_taxi.ia.facing import Facing
from rift_taxi.ia.link import Frame, Source, fingerprint
from rift_taxi.ia.navigation import ApproachStop, Move
from rift_taxi.ia.policy import Click, Pilot


def fixture():
    memory = MemoryFixture(WINTER, key=0xA712BA4DE093)
    memory.overwrite(memory.component+0x60, memory.matrix)
    frame = replace(Frame.decode(example(action=1)), actor=fingerprint("u%016X" % memory.key),
                    flags=0, position=(12.5, 3., -9.25), destination=(33., 3., -9.25))
    return memory, frame


class HeadingTests(unittest.TestCase):
    def test_first_short_chord_does_not_reverse_the_correction_at_a_corner(self):
        # With reversed controls, the first half-unit of velocity can
        # deviate by a few degrees before the second projection appears.
        from rift_taxi.ia.snow_furies import SnowFuries
        for side in (-1, 1):
            run = SnowFuries("ranged", side=side, rate=-math.pi, speed=5.8, facing=True).run()
            self.assertTrue(run["modelCompleted"] and run["released"], run["reason"])
            self.assertEqual(run["killStepsWithHits"], 8)

    def test_stationary_basis_converts_to_navigation_xz_and_replays(self):
        memory, frame = fixture()
        fix = Facing.read(memory, clock=lambda: 1.)
        self.assertAlmostEqual(fix.course(frame, WINTER, 1.), math.radians(120.), places=5)
        self.assertEqual(Facing(**asdict(fix)).course(frame, WINTER, 1.02), fix.course(frame, WINTER, 1.))
        for change in (dict(actor=9), dict(position=(13., 3., -9.25))):
            with self.assertRaises(ValueError):
                fix.course(replace(frame, **change), WINTER, 1.)
        for build, t in (("7"*64, 1.), (WINTER, .999), (WINTER, 1.12), (WINTER, float("nan"))):
            with self.assertRaises(ValueError):
                fix.course(frame, build, t)
        mirrored = struct.unpack("<9I", struct.pack("<9f", 1., 0., 0., 0., 1., 0., 0., 0., 1.))
        for bad in (dict(secondary=mirrored), dict(primary=(0,)*9),
                    dict(started=.91), dict(position=(0., float("nan"), 0.))):
            with self.assertRaises(ValueError):
                replace(fix, **bad).course(frame, WINTER, 1.)

    def test_face_before_cast_with_either_layout_and_no_forward_probe(self):
        # The first tap can have the wrong sign on reversed controls.
        # A measured angular change must correct that, with no W probe.
        for rate in (math.pi, -math.pi):
            p, f, t, yaw = Pilot(), fixture()[1], 0., math.pi
            for i in range(12):
                action = p.choose(f, t, heading=yaw)
                if isinstance(action, Click):
                    self.assertEqual(action.button, 1)
                    self.assertLess(abs(math.remainder(yaw, 2*math.pi)), .32)
                    break
                self.assertIsInstance(action, Move)
                self.assertIn(action.key, ("A", "D"))
                yaw += rate * action.seconds * (1 if action.key == "D" else -1)
                t += action.seconds
                p.sent(f, action, t, action.seconds)
                f = sample(f)
                self.assertIsNone(p.choose(f, t+.08, heading=yaw))
                f, t = sample(f), t+.19
            else:
                self.fail("no cast after measured turn")
            self.assertAlmostEqual(p.nav._rate, rate, places=4)
            self.assertEqual(p.nav.travelled, 0.)
            self.assertIsNone(p.nav._course)  # no false movement observation

    def test_observed_detour_must_get_a_step_before_turning_back_into_the_wall(self):
        # An early obstruction on the terrain field stopped the character.
        # The direct bearing to the selected NPC points into the same wall.
        for switch in (False, True):
            f = replace(fixture()[1], action=0, reach=5)
            p = Pilot()
            first = p.choose(f, 0., heading=0.)
            self.assertEqual(first.key, "W")
            p.sent(f, first, .38, .38)
            self.assertIsNone(p.choose(sample(f), .46, settle_only=True))
            self.assertIsNone(p.choose(sample(f, 2), .58, settle_only=True))
            turned = sample(f, 3)
            turn = p.choose(turned, .68, heading=0.)
            self.assertIn(turn.key, ("A", "D"))
            end = .68+turn.seconds
            angle = math.pi*turn.seconds*(1 if turn.key == "D" else -1)
            p.sent(turned, turn, end, turn.seconds)
            self.assertIsNone(p.choose(sample(turned), end+.08, heading=angle))
            next_frame = sample(turned, 2, target=f.target+int(switch))
            action = p.choose(next_frame, end+.2, heading=angle)
            if switch:
                self.assertIn(action.key, ("A", "D"))
            else:
                self.assertEqual(action.key, "W")
                self.assertLessEqual(action.seconds, .14)
                self.assertIsNone(p.nav.begin_run(next_frame, action, end+.2))

    def test_assists_and_interrupts_check_direction_without_authorizing_a_new_target(self):
        f = fixture()[1]
        for source in (Source.OBJECTIVE, Source.ATTACKER, Source.ASSIST):
            for action in (1, 6):
                enemy = replace(f, source=source, action=action, flags=1).validated()
                with self.subTest(source=source, action=action):
                    turn = Pilot().choose(enemy, 1., heading=math.pi)
                    self.assertIsInstance(turn, Move)
                    self.assertIn(turn.key, ("A", "D"))
                    self.assertEqual(Pilot().choose(enemy, 1., heading=0.).button, action)
                    self.assertIsNone(Pilot().choose(replace(enemy, action=0), 1., heading=math.pi))
        self.assertIsNone(Pilot().choose(replace(f, source=Source.ATTACKER), 1., heading=math.pi))

    def test_stationary_aim_can_turn_to_an_attacker_just_behind_us(self):
        # A simulated ambush at 1.38 units exhausted four attempts
        # because the old 1.5-unit cutoff ignored a fresh facing sample.
        f = fixture()[1]
        for button in (1, 6):
            enemy = replace(f, source=Source.ATTACKER, flags=129, action=button,
                            destination=(f.position[0]-1.375, *f.position[1:])).validated()
            turn = Pilot().choose(enemy, 1., heading=0.)
            self.assertIsInstance(turn, Move)
            self.assertIn(turn.key, ("A", "D"))
            self.assertLessEqual(turn.seconds, .28)
            self.assertEqual(Pilot().choose(enemy, 1., heading=math.pi).button, button)
            # No walking or blind turn for a nearly overlapping target.
            near = replace(enemy, destination=(f.position[0]-.25, *f.position[1:]))
            self.assertIsInstance(Pilot().choose(near, 1., heading=0.), Click)
            self.assertIsNone(Pilot().choose(replace(enemy, action=0), 1., heading=0.))

    def test_a_second_obstruction_changes_the_escape_point_without_resetting_its_limits(self):
        from rift_taxi.ia.steering import Contact

        # The second surface may be a corner rather than a long straight
        # wall. A new aim must stay on the chosen side, with no extra arc.
        for side in (-1., 1.):
            wall = Contact((0., 0., 0.), 0., 8., 9., stationary=True)
            wall.plan_turn((0., 0., -side), math.pi)
            start = wall.flank((0., 0., 0.), side*1.9, 0.)
            self.assertAlmostEqual(start[0], -3.2)
            self.assertGreater(side*start[2], 0.)
            wall.widen()
            self.assertLess(wall.point[0], start[0])
            self.assertGreater(side*wall.point[2], 0.)
            self.assertAlmostEqual(math.dist(wall.point, wall.origin), math.dist(start, wall.origin))
            self.assertEqual((wall.limit, wall.expires), (8., 9.))

    def test_consumed_diagonal_does_not_block_the_last_cover_correction(self):
        # After re-aiming without another W probe, the first flank can
        # still be stored even though less than one step remains on it.
        nav = Pilot().nav
        frame = replace(fixture()[1], position=(0., 3., 0.), destination=(34., 3., 0.))
        nav.observe(replace(frame, position=(-25., 3., 5.)), 0.)
        nav.facing = 0.
        nav.seek_opening(frame, frame, frame, 1., final=False)
        old = nav._contact
        self.assertIsNotNone(old)
        second = replace(frame, position=old.point)
        nav.travelled = math.dist(frame.position, second.position)
        nav.facing = math.atan2(-second.position[2], 34.-second.position[0])
        nav.seek_opening(frame, second, second, 4., final=True)
        self.assertIsNot(nav._contact, old)
        self.assertIsNotNone(nav._contact)
        self.assertEqual(nav._contact.probe_reserve, 0.)
        self.assertLessEqual(nav._contact.limit-nav.travelled, 8.)

    def test_unresponsive_controls_still_stop_and_cooldown_never_grants_a_turn(self):
        p, f, t = Pilot(), fixture()[1], 0.
        self.assertIsNone(p.choose(replace(f, action=0), t, heading=2.))
        for i in range(2):
            action = p.choose(f, t, heading=2.)
            self.assertIn(action.key, ("A", "D"))
            t += action.seconds
            p.sent(f, action, t, action.seconds)
            f = sample(f)
            self.assertIsNone(p.choose(f, t+.08, heading=2.))
            f, t = sample(f), t+.19
            if i:
                with self.assertRaisesRegex(ApproachStop, "two turns"):
                    p.choose(f, t, heading=2.)
            else:
                action = p.choose(f, t, heading=2.)
                self.assertIsInstance(action, Move)
                f, t = sample(f), t+.1
