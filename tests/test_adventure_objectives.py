"""Synthetic taxi.adventure/1 frames for the offline objective resolver.

Run python -B -m unittest discover -s tests -p test_adventure_objectives.py
from the Taxi root. No game session, clock or map files are involved.
"""

import unittest
from copy import deepcopy

from rift_taxi.adventure_objectives import resolve


RULES = {("trial", "a"): ("wolf", "alpha"), ("trial", "b"): ()}


def task(key="a", x=4, **updates):
    # Deliberately give both tasks the same misleading display text.
    marker = dict(id=key, zoneId="west", xyz=[x, None, 0])
    return dict(id=key, name="Attack bears", markers=[marker],
                done=0, total=2, complete=False) | updates


def frame(*tasks, **updates):
    quest = dict(id="trial", name="Trial", domain="instant",
                 complete=False, failed=False, objectives=list(tasks))
    return dict(time=0, alive=True, combat=False, instance=False, zoneId="west",
                xyz=[0, 18, 0], quest=quest) | updates


class ObjectiveTests(unittest.TestCase):
    def assert_inert(self, result, state="hold"):
        """No stale destination or species may outlive an active task."""
        self.assertEqual(result["state"], state)
        self.assertTrue(result["reason"])
        self.assertIsNone(result["marker"])
        self.assertIsNone(result["objectiveId"])
        self.assertEqual(result["species"], ())

    def test_group_progress_during_combat_advances_without_a_kill_signal(self):
        early = frame(task("b", 7), task())
        active = resolve(early, RULES)
        self.assertEqual(active["species"], ("wolf", "alpha"))
        self.assertEqual(active["state"], "hunt")

        # The group updates the count and the indicator moves. Keep the task
        # despite the closer alternative, but discard its old position.
        later = frame(task(x=12, done=1), task("b", 3), time=1, combat=True)
        before = deepcopy(later)
        active = resolve(later, RULES, previous=early, current=active)
        self.assertEqual((active["done"], active["total"]), (1, 2))
        self.assertEqual(active["marker"], [12, None, 0])
        active["marker"][0] = -1
        self.assertEqual(later, before)

        for finished in (task(done=2), task(done=3), task(complete=True)):
            changed = frame(finished, task("b", 9), time=2, combat=True)
            result = resolve(changed, RULES, previous=later, current=active)
            self.assertEqual((result["state"], result["objectiveId"]), ("travel", "b"))
            self.assertEqual(result["species"], ())
            self.assertEqual(result["marker"], [9, None, 0])

    def test_reused_ids_do_not_carry_species_across_quests(self):
        prior = frame(task())
        next_frame = frame(task(total=0), time=1, combat=True)
        next_frame["quest"]["id"] = "new"
        current = resolve(prior, RULES)
        self.assert_inert(resolve(next_frame, RULES, previous=prior, current=current))
        result = resolve(next_frame, {("new", "a"): ("bear",)}, previous=prior, current=current)
        self.assertEqual((result["questId"], result["species"]), ("new", ("bear",)))

    def test_wait_for_quest_status_after_last_objective(self):
        f = frame(task(done=2), combat=True)
        self.assert_inert(resolve(f, RULES))
        for state in ("complete", "failed"):
            self.assert_inert(resolve(f | {"quest": f["quest"] | {state: True}}, RULES), state)
        self.assert_inert(resolve(f | {"quest": None}, RULES))

    def test_require_explicit_rule_for_selected_objective(self):
        # Never fall back to a more distant known task or infer from text.
        f = frame(task(), task("b", 8))
        self.assert_inert(resolve(f, {("trial", "b"): ()}))
        for species in (None, "wolf", ["wolf"], ("",), (" wolf",), ("wolf", "wolf"), (1,)):
            with self.subTest(species=species):
                self.assert_inert(resolve(f, {("trial", "a"): species}))

    def test_same_zone_only_and_no_arbitrary_tie_break(self):
        f = frame(task(), task("b", -4))
        self.assert_inert(resolve(f, RULES))
        for zone in ("east", None):
            f["quest"]["objectives"][0]["markers"][0]["zoneId"] = zone
            self.assertEqual(resolve(f, RULES)["state"], "travel")
        self.assert_inert(resolve(frame(task(markers=[])), RULES))
        self.assert_inert(resolve(frame(task(), zoneId=None), RULES))

    def test_clock_context_breaks_and_confirmation(self):
        base = frame(task(), time=2)
        for extra in (dict(time=1), dict(time=2), dict(time=7.1), dict(alive=False),
                      dict(instance=True), dict(xyz=[25, 18, 0]), dict(xyz=[0, 43, 0])):
            with self.subTest(extra=extra):
                self.assert_inert(resolve(base | {"time": 3} | extra, RULES, previous=base))
        fresh = frame(task(), time=3)
        for extra in (dict(alive=False), dict(instance=True), dict(zoneId="east")):
            self.assert_inert(resolve(fresh, RULES, previous=base | extra))
        self.assertEqual(resolve(fresh | {"time": 7}, RULES, previous=base)["state"], "hunt")

    def test_bad_data_even_on_inactive_tasks_clears_intent(self):
        m = task()["markers"][0]
        q = frame(task())["quest"]
        for f in (frame(task(), action="attack"), frame(task(), combat=1),
                  frame(task(), time=float("nan")), frame(task(), xyz=[True, None, 1]),
                  frame(quest=q | {"domain": "zone"}), frame(quest=q | {"failed": True, "complete": True}),
                  frame(task(), task()), frame(task(done=True)), frame(task(total=-1)),
                  frame(task(id="a\u200b")), frame(task(markers=[m, m])),
                  frame(task(), task("b", complete=True, markers=[m | {"xyz": [5, None, 0]}])),
                  frame(task(markers=[m | {"xyz": [0, None, float("inf")]}]))):
            with self.subTest(f=f):
                self.assert_inert(resolve(f, RULES))
