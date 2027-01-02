"""Exercise the live range refusal through synthetic grid bytes and Pilot.

A zero action on the original grid is ambiguous. The new observation may
allow only a bounded approach, never a spell or a guessed click. No OS,
game or local receipt dependencies.
"""
from dataclasses import replace
import unittest

from test_ia_guard import sample
from test_ia_link import example
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, InvalidFrame, Kind, Source, checksum
from rift_taxi.ia.navigation import Move
from rift_taxi.ia.policy import Click, Pilot, can_continue, permits


def refused(dx=29., reach=35):
    """A full-health ranged opponent in the outer part of the envelope."""
    data = bytearray(example(action=192)[:-2])
    data[3], data[56], data[61] = 0, 100, reach
    for offset, val in zip((46, 49, 52), (17.5+dx, -9.25, 3)):
        data[offset:offset+3] = round(val*64).to_bytes(3, "big", signed=True)
    return Frame.decode(data+checksum(data))


class RefusalTests(unittest.TestCase):
    def test_explicit_refusal_is_never_a_button_or_an_arbitrary_range_override(self):
        f = refused()
        self.assertTrue(f.range_refused)
        self.assertFalse(f.action or f.outside_reach)
        self.assertFalse(any(permits(f, Click(i, "test")) for i in range(1, 11)))
        for params in (dict(kind=Kind.ESCORT), dict(source=Source.ASSIST), dict(source=Source.ATTACKER),
                       dict(target=0), dict(target_health=0), dict(controls=4), dict(health=54),
                       dict(action=1), dict(flags=1), dict(flags=128), dict(flags=2),
                       dict(range_edge=191), dict(done=f.total)):
            with self.subTest(params=params), self.assertRaises(InvalidFrame):
                replace(f, **params).validated()
        for dx, reach in [(0., 35), (18., 35), (35.02, 35), (5., 5), (9., 10)]:
            with self.subTest(dx=dx), self.assertRaises(InvalidFrame):
                refused(dx, reach)

    def test_confirmation_then_immediate_release_on_changed_readiness_or_recipient(self):
        p, f = Pilot(), refused()
        self.assertIsNone(p.choose(f, 0.))
        self.assertIsNone(p.choose(f, .02))  # unchanged publication
        g = sample(f)
        move = p.choose(g, .1)
        self.assertIsInstance(move, Move)
        self.assertEqual(move.key, "W")
        self.assertTrue(can_continue(g, move, sample(g, position=(17.8, -9.25, 3.))))
        for params in (dict(action=1, range_edge=0), dict(range_edge=0), dict(hits=23), dict(done=2),
                       dict(target_health=79), dict(target=445), dict(destination=(47., -9.25, 3.)),
                       dict(controls=7), dict(flags=128), dict(health=91)):
            with self.subTest(params=params):
                self.assertFalse(can_continue(g, move, sample(g, **params)))
        self.assertFalse(can_continue(replace(g, range_edge=0), move, sample(g)))

    def test_slow_patrol_can_close_in_one_hold_but_a_jump_stops_it(self):
        p, f = Pilot(), refused()
        self.assertIsNone(p.choose(f, 0., heading=0.))
        # Refusal is genuine even when the same NPC keeps walking.
        next_frame = sample(f, destination=(46.5, -9.25, 3.2))
        move = p.choose(next_frame, .1, heading=0.)
        self.assertIsInstance(move, Move)
        self.assertEqual(move.key, "W")
        run = p.nav.begin_run(next_frame, move, .1)
        self.assertIsNotNone(run)
        for i in range(1, 6):
            current = sample(next_frame, i, position=(17.5+.6*i, -9.25, 3.),
                             destination=(46.5, -9.25, 3.2+.2*i))
            self.assertTrue(can_continue(next_frame, move, current))
            t = .1*(i+1)
            run.advance(current, t, turning=False)
            self.assertGreater(run.until, t)
        jump = sample(current, destination=(46.5, -9.25, 5.))
        run.advance(jump, t+.1, turning=False)
        self.assertLessEqual(run.until, t+.1)
        lost = sample(current, destination=(46.5, -9.25, 8.))
        self.assertFalse(can_continue(next_frame, move, lost))

    def test_do_not_interpolate_across_missing_samples_or_an_ordinary_cooldown(self):
        f, p = refused(), Pilot()
        self.assertIsNone(p.choose(f, 0.))
        self.assertIsNone(p.choose(sample(f, 2), .2))
        self.assertIsNone(p.choose(sample(f, 3, range_edge=0), .3))
        self.assertIsNone(p.choose(sample(f, 4), .4))
        ready = sample(f, 5, range_edge=0, action=1)
        self.assertEqual(p.choose(ready, .5).button, 1)
        p = Pilot()
        for i in range(60):
            self.assertIsNone(p.choose(sample(f, i, range_edge=0), .1*i))

    def test_range_retries_do_not_reset_the_allowance_on_an_intervening_wait(self):
        p, f = Pilot(), refused()
        self.assertIsNone(p.choose(f, 0.))
        self.assertIsInstance(p.choose(sample(f), .1), Move)
        # Even a momentary loss of the signal cannot mint more distance.
        self.assertIsNone(p.choose(sample(f, 2, range_edge=0), .2))
        p.nav.travelled = 8.
        self.assertIsNone(p.choose(sample(f, 3), .3))
        with self.assertRaisesRegex(Stop, "range"):
            p.choose(sample(f, 4), .4)
        # True objective progress releases this local retry budget.
        self.assertIsNone(p.choose(sample(f, 5, done=2), .5))
        self.assertIsInstance(p.choose(sample(f, 6, done=2), .6), Move)
