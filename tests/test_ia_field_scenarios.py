"""Offline field verdicts require evidence tied to the actual IA stages.

These tests use fabricated receipts only. Real paired checks run separately
against installed Python and Lua. Never accept group-only credit as a
completed solo drill, or a request to click as evidence of damage.
"""
from dataclasses import replace
import unittest

from scripts.ia_field.book import Book
from scripts.ia_field.scenarios import CAMP, DOUSE, HUNT, PROFILES, Case, matrix, participated, passed


def receipt():
    return dict(modelCompleted=True, matchingModelEvent=True, released=True, gameInputSent=False,
                contacts={}, rejectedEffects=0, modelJournalHits=4, heals=2, casts=4, missed=0,
                selections=3, placements=2, interactions=1, observedSteps=5,
                observations=dict(firstDone=0, firstTotal=2, distinctObjectiveTargets=2,
                                  objectiveHits=4, playerHits=4, killStepsWithHits=2))


class ScenarioTests(unittest.TestCase):
    def test_facing_challenge_can_recover_only_from_the_injected_failure(self):
        from scripts.ia_field.scenarios import facing_passed

        recovered = dict(receipt(), casts=6, rejectedEffects=2, missed=2, requireFacing=True,
                         directionRejections=2, participated=True, plans=1, mapped=True)
        self.assertTrue(facing_passed(recovered))
        # Paired stationary readings must eliminate directional misses.
        self.assertFalse(facing_passed(dict(recovered, stationaryFacing=True)))
        self.assertFalse(passed(Case(CAMP, PROFILES[2]), recovered))
        for key, value in (("directionRejections", 1), ("missed", 3), ("contacts", {"tree": 2}),
                           ("participated", False), ("released", False), ("gameInputSent", True),
                           ("mapped", False), ("requireFacing", False)):
            self.assertFalse(facing_passed(dict(recovered, **{key: value})), key)

    def test_recovered_completion_is_not_a_clean_pass(self):
        case = Case(CAMP, PROFILES[2])
        interrupted = dict(receipt(), contacts={"cart": 28}, casts=6, rejectedEffects=2, missed=2)
        self.assertTrue(participated(case, interrupted))
        self.assertFalse(passed(case, interrupted))
        for k, v in (("released", False), ("observedSteps", 4), ("matchingModelEvent", False),
                     ("modelJournalHits", 2), ("casts", 3), ("gameInputSent", True)):
            self.assertFalse(participated(case, dict(interrupted, **{k: v})))

    def test_dousing_requires_ten_distinct_confirmed_interactions(self):
        case = Case(DOUSE, PROFILES[0])
        result = dict(receipt(), observedSteps=10, casts=0, heals=0, selections=10,
                      placements=0, interactions=10, distinctInteractions=10, modelJournalHits=0,
                      observations=dict(firstDone=0, firstTotal=10, lastDone=10,
                                        distinctObjectiveTargets=0, playerHits=0, objectiveHits=0))
        self.assertTrue(passed(case, result))
        for k, v in (("observedSteps", 9), ("distinctInteractions", 9), ("interactions", 11),
                     ("modelJournalHits", 1), ("placements", 1), ("casts", 1)):
            self.assertFalse(participated(case, dict(result, **{k: v})))
        self.assertFalse(passed(case, dict(result, matchingModelEvent=False)))
        # Reach for this objective is always three units. No duplicate
        # runs just to change an unused weapon's maximum range.
        self.assertEqual(len(list(matrix(DOUSE))), 48)

    def test_group_event_unsupported_hit_or_failed_release_is_not_a_pass(self):
        case = Case(CAMP, PROFILES[0])
        original = receipt()
        self.assertTrue(passed(case, original))
        for key, value in (("modelJournalHits", 0), ("matchingModelEvent", False), ("released", False),
                           ("placements", 3), ("heals", 0), ("contacts", {"tree": 1}),
                           ("gameInputSent", True), ("rejectedEffects", 1), ("observedSteps", 3)):
            self.assertFalse(passed(case, dict(original, **{key: value})), key)
        for key, value in (("distinctObjectiveTargets", 1), ("playerHits", None),
                           ("firstDone", 1), ("objectiveHits", 0)):
            broken = dict(original["observations"], **{key: value})
            self.assertFalse(passed(case, dict(original, observations=broken)), key)
        self.assertFalse(passed(replace(case, course=HUNT), original))
        self.assertFalse(passed(replace(case, control="withhold"), original))

    def test_matrix_is_deterministic_and_covers_each_independent_variable(self):
        cases = list(matrix(CAMP))
        self.assertEqual(len(cases), 144)
        self.assertEqual(cases, list(matrix(CAMP)))
        self.assertEqual(len({(c.speed, c.rate, c.heading, c.profile.reach) for c in cases}), 144)
        self.assertEqual({c.profile.reach for c in cases}, {4, 12, 30})
        self.assertEqual(len({c.heading for c in cases}), 12)
        self.assertEqual({c.rate > 0 for c in cases}, {False, True})
        self.assertEqual({c.speed for c in cases}, {5.8, 7.3})
        book = Book("mage", "mana", "mock", {})
        self.assertEqual(sum(c.profile.spell is None for c in matrix(CAMP, book)), 48)
        self.assertEqual(list(matrix(DOUSE)), list(matrix(DOUSE, book)))
