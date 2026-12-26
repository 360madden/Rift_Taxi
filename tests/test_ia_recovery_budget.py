"""Offline tests for progress-bounded IA obstacle recovery.

Drive Pilot with synthetic, previously admitted observations. A change of
subject or counter may reflect group progress. The navigator may replenish
a short search only after a corresponding local attempt and a new stage.
Release, distance and input budgets are independent of this allowance.
"""
from dataclasses import replace
import unittest

from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.policy import Click, Pilot
from test_ia_policy import combat
from test_ia_tasks import interaction


class RecoveryBudgetTests(unittest.TestCase):
    def spent(self):
        pilot = Pilot()
        pilot.nav.recoveries = 5
        pilot.nav.travelled = 85.
        self.assertFalse(pilot.nav.can_recover)
        return pilot

    def test_confirmed_steps_give_the_next_search_room_without_resetting_totals(self):
        for old in (interaction(Kind.COLLECT), interaction(Kind.LOOT), interaction(Kind.USE),
                    combat(flags=0, action=2), combat(kind=Kind.TOOL, action=10, flags=0,
                        source=Source.MARKER, target=0, target_health=0, controls=17,
                        radius=1, destination=(18., -9., 3.))):
            with self.subTest(kind=old.kind):
                pilot = self.spent()
                pilot.sent(old, Click(old.action, "verified"), 1., .05)
                self.assertFalse(pilot.nav.can_recover)
                observed = replace(old, done=old.done+1, target=0, target_health=0,
                                   source=Source.NONE, destination=None, action=0,
                                   named_hits=old.named_hits+int(old.kind == Kind.KILL))
                pilot.choose(observed, 2.)
                self.assertTrue(pilot.nav.can_recover)
                self.assertEqual((pilot.nav.recoveries, pilot.nav.travelled), (5, 85.))
                pilot.nav.recoveries += 5
                pilot.choose(replace(observed, done=observed.done+1), 3.)
                self.assertFalse(pilot.nav.can_recover, "a spent attempt cannot renew twice")

    def test_unrelated_progress_late_updates_and_retargeting_do_not_buy_retries(self):
        old = interaction(Kind.OPERATE)
        for change, time in ((dict(target=411), 2.), (dict(done=2), 2.),
                             (dict(done=0, target=0), 2.), (dict(done=2, target=0), 25.),
                             (dict(objective=52, quest=71), 2.), (dict(done=2, actor=71), 2.)):
            with self.subTest(change=change):
                pilot = self.spent()
                pilot.sent(old, Click(8, "interact"), 1., .05)
                pilot.choose(replace(old, **change), time)
                self.assertFalse(pilot.nav.can_recover)
        # Neither props nor corpses have a positive health percentage.
        for kind in (Kind.LOOT, Kind.PROP):
            pilot = self.spent()
            item = interaction(kind)
            pilot.sent(item, Click(8, "attempt"), 1., .05)
            pilot.choose(replace(item, done=2), 2.)
            self.assertFalse(pilot.nav.can_recover, "the same zero-health unit is still selected")
        # A missed cast followed by someone else's kill is not a hit.
        for clicked in (False, True):
            pilot = self.spent()
            foe = combat(action=1, flags=0)
            if clicked:
                pilot.sent(foe, Click(1, "attack"), 1., .05)
            pilot.choose(replace(foe, done=2, target=0, source=Source.NONE, action=0), 2.)
            self.assertFalse(pilot.nav.can_recover)

    def test_new_stage_after_our_action_still_respects_overall_limit(self):
        pilot = self.spent()
        row = interaction(Kind.OPERATE)
        for i in range(3):
            pilot.sent(row, Click(8, "interact"), 2*i+1., .05)
            row = replace(row, objective=row.objective+1, target=row.target+1)
            pilot.choose(row, 2*i+2.)
            self.assertEqual(pilot.nav.can_recover, i<2)
            if i < 2:
                pilot.nav.recoveries += 5
        self.assertEqual(pilot.nav.recoveries, 15)
