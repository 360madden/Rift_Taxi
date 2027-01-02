"""Safety and attribution checks on synthetic UI clocks, with no input or OS calls."""
import unittest
from dataclasses import replace

from test_ia_link import example
from rift_taxi.ia.guard import Guard, Scope, Stop
from rift_taxi.ia.link import Frame, Kind, fingerprint


def sample(first, tick=1, **fields):
    return replace(first, sequence=(first.sequence+tick) % 65536,
                   clock=(first.clock+tick*10) % 2**24, **fields)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.first = Frame.decode(example())
        self.scope = Scope.from_frame(self.first)

    def new(self):
        return Guard(self.scope, "Demo@World", start=10, seconds=45)

    def test_sibling_progress_blocks_the_opening_but_not_the_second_stage(self):
        opening = replace(self.first, done=0)
        for clear in (False, None, 1):
            for before in (True, False):
                with self.subTest(clear=clear, before=before):
                    changed = replace(opening, other_objectives_clear=clear)
                    guard = Guard(self.scope, opening, start=10, seconds=45,
                                  fresh=changed if before else opening)
                    with self.assertRaises(Stop):
                        guard.accept(opening if before else changed, 10)
        guard = Guard(self.scope, opening, start=10, seconds=45, fresh=opening)
        guard.accept(opening, 10)
        guard.input_started()
        self.assertTrue(guard.accept(sample(opening, objective=99, total=2,
                                            other_objectives_clear=False), 10.1))

    def test_expected_player_and_one_active_ia(self):
        for identity in ("", "Demo", "Other@World", "Demo@World ", "@", "Demo@@World"):
            with self.assertRaises(ValueError):
                Guard(self.scope, identity, start=10, seconds=1)
        for seconds in (float("inf"), float("nan"), 0, -1, True, 601):
            with self.assertRaises(ValueError):
                Guard(self.scope, "Demo@World", start=10, seconds=seconds)
        idle = replace(self.first, quest=0, objective=0, kind=Kind.IDLE)
        with self.assertRaises(ValueError):
            Guard(Scope.from_frame(idle), "Demo@World", start=10, seconds=45)

    def test_changes_and_stops_are_latched(self):
        for fields in (dict(character=fingerprint("Other@World")), dict(actor=1),
                       dict(zone=101), dict(epoch=2), dict(quest=444), dict(quest=0),
                       dict(health=0), dict(flags=4), dict(flags=8), dict(flags=16),
                       dict(flags=32), dict(flags=64), dict(position=(50., -9., 4.))):
            guard = self.new()
            self.assertFalse(guard.accept(self.first, 10))
            with self.assertRaises(Stop, msg=str(fields)):
                guard.accept(sample(self.first, **fields), 10.1)
            with self.assertRaises(Stop):
                guard.accept(sample(self.first, 2), 10.2)

    def test_motion_requires_actual_steps_and_never_licenses_a_jump_or_takeover(self):
        guard = self.new()
        x, y, z = self.first.position
        guard.accept(self.first, 10.)
        step = sample(self.first, position=(x+.7, y, z))
        self.assertTrue(guard.accept(step, 10.1, step_in_progress=True))
        self.assertTrue(guard.accept(sample(step), 10.2))
        with self.assertRaisesRegex(Stop, "uncommanded movement") as result:
            guard.accept(sample(step, 2, position=(x+1.25, y, z),
                                completed=222, finished=1), 10.3)
        self.assertFalse(result.exception.completed)
        with self.assertRaisesRegex(Stop, "uncommanded movement"):
            guard.accept(sample(step, 3), 10.4, step_in_progress=True)
        guard = self.new()
        guard.accept(self.first, 10.)
        with self.assertRaisesRegex(Stop, "unexpected displacement"):
            guard.accept(sample(self.first, position=(x, y, z+12)), 10.1, step_in_progress=True)

    def test_zero_player_health_precedes_credit_and_never_rearms(self):
        # A group completion can appear on the very frame the player dies.
        # A following healthy sample must not revive that input lease.
        for flags, message in ((0, "Player health is zero"), (129, "Player health is zero"),
                               (64, "health unavailable")):
            guard = self.new()
            guard.accept(self.first, 10)
            with self.assertRaisesRegex(Stop, message) as stopped:
                guard.accept(sample(self.first, health=0, flags=flags, finished=1,
                                    completed=self.first.quest, quest=0), 10.1)
            self.assertFalse(stopped.exception.completed)
            self.assertEqual(guard.last, self.first)
            with self.assertRaises(Stop) as later:
                guard.accept(sample(self.first, 2), 10.2)
            self.assertIs(later.exception, stopped.exception)

    def test_only_valid_player_zero_is_recovery_evidence(self):
        # A lootable corpse and a missing maximum both encode a zero byte.
        # Neither justifies a player resurrection message.
        from rift_taxi.ia.commands import _blocked_reason
        from rift_taxi.ia.study import _reason
        body = replace(self.first, health=0, flags=0)
        self.assertIn("Graveyard", _blocked_reason(body))
        self.assertEqual(_reason(_blocked_reason(body)), "player_down")
        self.assertIsNone(_blocked_reason(replace(body, health=1, target_health=0)))
        self.assertEqual(_blocked_reason(replace(body, flags=64)), "Player health unavailable")
        self.assertNotEqual(_reason("cannot confirm zero at landing"), "player_down")
        guard = self.new()
        guard.accept(self.first, 10)
        with self.assertRaisesRegex(Stop, "player, zone or link changed"):
            guard.accept(sample(body, actor=1), 10.1)

    def test_new_event_settles_only_the_bound_quest(self):
        for completed in (0, 222, 444):
            guard = self.new()
            guard.accept(self.first, 10)
            # RIFT can have the next adventure already selected in this tick.
            with self.assertRaises(Stop) as result:
                guard.accept(sample(self.first, completed=completed, quest=123, finished=1), 10.1)
            self.assertEqual(result.exception.completed, completed == 222)
        # Even a matching historical tag or a full counter is insufficient.
        guard = self.new()
        full = replace(self.first, completed=222, done=6)
        guard.accept(full, 10)
        self.assertTrue(guard.accept(sample(full), 10.1))
        with self.assertRaises(Stop) as result:
            guard.accept(sample(full, 2, quest=0), 10.2)
        self.assertFalse(result.exception.completed)

    def test_duplicate_wrapping_and_delayed_frames(self):
        first = replace(self.first, sequence=65535, clock=2**24-7)
        guard = self.new()
        self.assertFalse(guard.accept(first, 10.01))
        self.assertFalse(guard.accept(first, 10.07))
        self.assertTrue(guard.accept(sample(first), 10.11))
        self.assertFalse(guard.accept(sample(first), 10.15))
        for stale, at in ((first, 10.41), (sample(first), 10.44),
                          (sample(first, -1), 10.11), (replace(first, health=34), 10.15),
                          (replace(first, sequence=0), 10.12), (first, 9.9),
                          (first, float("nan")), (sample(first, 100), 10.2)):
            guard = self.new()
            guard.accept(first, 10)
            with self.assertRaises(Stop):
                guard.accept(stale, at)

    def test_unusable_tick_cancels_hover_and_validity_until_reconfirmed(self):
        guard = self.new()
        guard.accept(self.first, 10)
        self.assertTrue(guard.accept(sample(self.first), 10.1))
        guard.gap(10.14)
        self.assertFalse(guard.accept(sample(self.first, 2), 10.2))
        self.assertTrue(guard.accept(sample(self.first, 3), 10.3))
        guard.gap(10.35)
        with self.assertRaises(Stop):
            guard.gap(10.7)
        guard = self.new()
        with self.assertRaises(Stop):
            guard.check(55)
