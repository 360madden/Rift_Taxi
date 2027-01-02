"""Offline policy boundaries for IA fetch, delivery, loot and targeted grants.

Synthetic frames vary one observation at a time. The installed-wheel Lua
encounters separately verify who is responsible for producing those facts.
No game input, file access or network is needed for these checks.
"""
from dataclasses import replace
import unittest

from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import InvalidFrame, Kind, Source
from rift_taxi.ia.navigation import Move
from rift_taxi.ia.policy import Click, Pilot, can_continue, permits
from test_ia_policy import combat


def interaction(kind, **fields):
    """Return a selected unit at two units in 3D, eligible for this action."""
    row = combat(kind=kind, position=(1., 7., 1.), destination=(3., 7., 1.),
                 flags=0, reach=3, controls=129, source=Source.INTERACTION,
                 action=10 if kind == Kind.USE else 8,
                 target_health=0 if kind in (Kind.LOOT, Kind.PROP) else 100)
    return replace(row, **fields)


class TaskTests(unittest.TestCase):
    def test_named_subject_and_range_required_across_the_entire_approach(self):
        # A button that exists elsewhere on the HUD is not evidence for
        # activating this unit. A named exact target is required, even for loot.
        for kind in (Kind.COLLECT, Kind.LOOT, Kind.DELIVER, Kind.OPERATE, Kind.USE, Kind.PROP):
            with self.subTest(kind=kind):
                ready = interaction(kind).validated()
                pilot = Pilot()
                approach = replace(ready, destination=(21., 7., 1.), action=0).validated()
                move = pilot.choose(approach, 1.)
                self.assertIsInstance(move, Move)
                self.assertTrue(permits(approach, move))
                self.assertFalse(can_continue(approach, move, ready))
                self.assertFalse(can_continue(approach, move, replace(approach, target=911)))
                choose = Pilot()
                click = choose.choose(ready, 2.)
                self.assertEqual(click.button, ready.action)
                self.assertTrue(permits(ready, click))
                for change in (dict(flags=1), dict(flags=2), dict(flags=128),
                               dict(controls=1), dict(reach=4), dict(target=0),
                               dict(source=Source.MARKER), dict(destination=(3., 12., 1.)),
                               dict(target_health=100-ready.target_health)):
                    changed = replace(ready, **change)
                    self.assertFalse(permits(changed, click), change)
                    with self.assertRaises(InvalidFrame, msg=str(change)):
                        changed.validated()
                choose.sent(ready, click, 2.1, .05)
                # A delayed counter and someone else's progress both leave
                # the previous interaction ineligible for a second click.
                self.assertIsNone(choose.choose(ready, 4.))
                self.assertIsNone(choose.choose(replace(ready, done=2), 5.))
                self.assertEqual(choose.placements, 0)
                self.assertEqual(choose.interactions, 1)

    def test_only_the_authorized_operation_on_the_right_kind_of_target(self):
        for kind in (Kind.COLLECT, Kind.LOOT, Kind.DELIVER, Kind.OPERATE, Kind.USE, Kind.PROP):
            ready = interaction(kind)
            for button in (1, 7, 8, 10):
                if button == ready.action:
                    continue
                wrong = replace(ready, action=button)
                self.assertFalse(permits(wrong, Click(button, "wrong action")))
                with self.assertRaises(InvalidFrame):
                    wrong.validated()
        # Pre-existing general rescues and targeted grants require a living unit.
        with self.assertRaises(InvalidFrame):
            replace(interaction(Kind.LOOT), kind=Kind.INTERACT).validated()

    def test_wait_for_missing_information_then_explain_the_exact_blocker(self):
        for kind, message in ((Kind.UNVERIFIED_BAG, "quest bag"),
                              (Kind.NEED_TOOL, "quest ability"), (Kind.NEED_ITEMS, "required items"),
                              (Kind.NEED_LOOT, "loot rights")):
            pilot = Pilot()
            row = interaction(kind, source=Source.MARKER, action=0, controls=1).validated()
            self.assertIsNone(pilot.choose(row, 1.))
            self.assertIsNone(pilot.choose(row, 4.))
            with self.assertRaisesRegex(Stop, message):
                pilot.choose(row, 32.)
            with self.assertRaises(InvalidFrame):
                replace(row, action=8, source=Source.INTERACTION).validated()
            # An asynchronous inventory update can resolve the wait before the deadline.
            pilot = Pilot()
            self.assertIsNone(pilot.choose(row, 1.))
            self.assertEqual(pilot.choose(interaction(Kind.DELIVER), 4.).button, 8)
