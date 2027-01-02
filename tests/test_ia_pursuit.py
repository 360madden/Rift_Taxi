"""Offline steering checks for a selected hunt target beyond cover.

A synthetic running turn meets a sloped face. The client publishes only
rounded positions. No input, player data, terrain file or game is used.
"""
from dataclasses import replace
import math
import unittest

from test_ia_guard import sample
from test_ia_policy import search
from test_ia_ridge import settle
from rift_taxi.ia.gustriders import Gustriders
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.navigation import Move, Navigator


def pursuit(rate=3., side=1, *, change=None):
    """Measure an actual signed response, wait out the course and start W.

    The unit stops patrolling before the bend. W stays held while the
    turn settles. The actor's free course would be +/- .75 radians.
    The next two samples project that motion onto a +/- 1.5 radian edge.
    """
    nav = Navigator()
    first = (1.25*math.cos(.2*rate), 8., -1.25*math.sin(.2*rate))
    frame = search(position=(-first[0]-1.25, 8., -first[2]), destination=(25., 8., side*68.),
                   kind=Kind.KILL, source=Source.OBJECTIVE, target=51,
                   target_health=100, reach=35, controls=5, done=2, total=6)
    nav.observe(frame, 0.)
    first = (-1.25, 8., 0.)
    frame = settle(nav, frame, Move("W", .2, "probe"), first, .2)
    frame = settle(nav, frame, Move("D", .2, "turn"), first, .6)
    frame = settle(nav, frame, Move("W", .2, "probe"), (0., 8., 0.), 1.)
    step = nav.approach(frame, 5., stop_at=29.75)
    run = nav.begin_run(frame, step, 5.)
    assert run and step.key == "W"

    def tick(i, x, z, turning=False, *, skipped=0, **fields):
        pos = (round(64*x)/64, 8., side*round(64*z)/64)
        update = sample(frame, i, position=pos, **fields)
        if skipped:
            update = replace(update, sequence=(update.sequence+skipped) % 65536)
        return run.advance(update, 5.+.1*i, turning=turning)

    turn = tick(1, .625, 0.)
    assert turn.key == ("D" if rate*side > 0 else "A") and turn.seconds == .25
    tick(2, 1.24, .09, True, **(change or {}))
    tick(3, 1.81, .36, True)
    run.turned(turn, 5.35, .25)
    tick(4, 2.08, .72)
    return nav, run, step, tick


class PursuitTests(unittest.TestCase):
    def test_two_projected_steps_after_running_turn_stop_before_turning_back_into_cover(self):
        for sign in (3., -3.):
            for side in (1, -1):
                with self.subTest(sign=sign, side=side):
                    nav, run, step, tick = pursuit(sign, side)
                    self.assertIsNone(tick(5, 2.11, 1.18))
                    self.assertGreater(run.until, 5.5)
                    self.assertEqual(nav.recoveries, 0)
                    self.assertIsNone(tick(6, 2.14, 1.64))
                    self.assertLessEqual(run.until, 5.6)
                    self.assertEqual(nav.recoveries, 1)
                    end = run.last
                    nav.sent(run.start, step, 5.61, .61)
                    self.assertFalse(nav.observe(end, 5.70))
                    self.assertIsNone(nav.approach(end, 5.71, stop_at=29.75))
                    self.assertTrue(nav.observe(end, 5.81))
                    correction = nav.approach(end, 5.82, stop_at=29.75)
                    self.assertEqual(correction.key, "D" if sign*side > 0 else "A")
                    self.assertLessEqual(correction.seconds, .39)

    def test_unit_or_task_change_during_turn_or_settling_cancels_the_flank(self):
        for change in (dict(target=52), dict(target_health=99), dict(done=3),
                       dict(target=0, target_health=0, source=Source.MARKER),
                       dict(destination=(25., 8., 68.125)), dict(reach=34)):
            with self.subTest(change=change):
                nav, run, _, tick = pursuit(change=change)
                tick(5, 2.11, 1.18)
                tick(6, 2.14, 1.64)
                self.assertEqual(nav.recoveries, 0)
                nav, run, step, tick = pursuit()
                tick(5, 2.11, 1.18)
                tick(6, 2.14, 1.64)
                nav.sent(run.start, step, 5.61, .61)
                nav.observe(replace(run.last, **change), 5.70)
                self.assertTrue(nav.observe(run.last, 5.81))
                self.assertEqual(nav.approach(run.last, 5.82, stop_at=29.75).key, "W")

    def test_no_recovery_on_open_arc_single_deflection_or_exhausted_budget(self):
        for first, second in (((2.54, 1.15), (3., 1.58)), ((2.11, 1.18), (2.57, 1.61))):
            nav, run, _, tick = pursuit()
            tick(5, *first)
            tick(6, *second)
            self.assertEqual(nav.recoveries, 0)
        nav, run, _, tick = pursuit()
        nav.recoveries = 5
        tick(5, 2.11, 1.18)
        with self.assertRaisesRegex(Stop, "obstructed"):
            tick(6, 2.14, 1.64)
        self.assertEqual(nav.recoveries, 5)

    def test_missing_publication_between_projected_steps_breaks_the_pair(self):
        nav, run, _, tick = pursuit()
        tick(5, 2.11, 1.18)
        tick(6, 2.14, 1.64, skipped=1)
        self.assertEqual(nav.recoveries, 0)

    def test_no_path_unreachable_boss_and_missing_credit_are_not_completions(self):
        # Exercise the whole driver, including in-memory worker release.
        # The door stays shut, one enemy never takes damage, or the
        # server declines to send the final event at both full counts.
        class Sealed(Gustriders):
            edge = 99.

        class Shielded(Gustriders):
            def _visible(self, target):
                return self.kills != 6 and super()._visible(target)

        class NoCredit(Gustriders):
            def _click(self):
                super()._click()
                self.finish = math.inf

        for scene, kills, boss in ((Sealed, 2, False), (Shielded, 6, False), (NoCredit, 6, True)):
            for style in ("melee", "ranged"):
                with self.subTest(scene=scene.__name__, style=style):
                    game = scene(style)
                    report = game.run()
                    self.assertTrue(report["released"])
                    self.assertFalse(report["modelCompleted"])
                    self.assertEqual((game.kills, game.empowered), (kills, boss))
                    self.assertFalse(game.driver.observations.kill_stages())
                    self.assertLessEqual(report["seconds"], 360.1)
                    self.assertLessEqual(report["recoveries"], 5)
                    if scene is Sealed:
                        self.assertTrue(game.contact and not game.cleared)
                        self.assertEqual(report["objectiveHits"], 16)
                        self.assertEqual(report["recoveries"], 5)
