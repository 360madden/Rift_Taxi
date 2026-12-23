"""Offline Instant Adventure decisions using synthetic same-frame observations.

Run python -B -m unittest discover -s tests -p test_adventure_combat.py.
Only the fixture changes health, selection and group credit. No game, input,
route files, or real-time delays are used.
"""
from copy import deepcopy
import unittest

from rift_taxi.adventure_combat import Combat
from rift_taxi.adventure_objectives import resolve
from rift_taxi.adventure_search import select


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.combat = Combat()
        self.rules = {("q", "hunt"): ("wolf",), ("q", "next"): ()}
        self.task = dict(id="hunt", name="Wolves", done=0, total=2, complete=False,
                         markers=[dict(id="den", xyz=[0, 0, 0], zoneId="west")])
        self.quest = dict(id="q", name="Trial", domain="instant", complete=False,
                          failed=False, objectives=[self.task])
        self.frame = dict(time=0, xyz=[0, 0, 0], alive=True, zoneId="west",
                          instance=False, combat=False, quest=self.quest)
        self.wolf = dict(id="w", species="wolf", name="Wolf", zoneId="west",
                         xyz=[0, 4, 0], health=2, alive=True, hostile=True,
                         visible=True, attackable=True)
        self.rows = [self.wolf]

    def tick(self, selected=None, **feedback):
        """Advance the fixture by one second and run the two upstream decisions."""
        self.frame["time"] += 1
        goal = resolve(self.frame, self.rules)
        choice = select(goal, self.frame["xyz"], self.rows, zone_id="west",
                        locked=selected, reachable=lambda row: True)
        result = self.combat.step(self.frame, goal, choice, self.rows,
                                  selected=selected, **feedback)
        self.assertEqual(set(result), {"state", "action", "targetId", "reason"})
        self.assertTrue(result["reason"])
        return result

    def test_approach_release_wait_strike_and_confirm_group_credit(self):
        # Use elevation alone to cross the reach threshold. Movement is
        # permissible with a lock but a strike needs a separate release.
        self.wolf["xyz"][1] = 20
        self.assertEqual(self.tick()["action"], "select")
        self.assertEqual(self.tick("w")["action"], "move")
        self.wolf["xyz"][1] = 4
        self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.assertEqual(self.tick("w", ready=False)["action"], "wait")
        self.assertEqual(self.tick("w")["action"], "attack")
        self.assertEqual(self.wolf["health"], 2)
        self.frame["combat"] = True
        self.wolf["health"] = 1
        self.assertEqual(self.tick("w")["action"], "attack")
        self.wolf.update(alive=False, health=0)
        self.assertEqual(self.tick("w")["state"], "awaiting-progress")
        self.task["done"] += 1
        self.assertEqual(self.tick("w")["action"], "clear")
        self.assertEqual(self.tick()["action"], "wait")
        self.frame["combat"] = False
        self.assertEqual(self.tick()["action"], "move")

    def test_disappearance_and_a_different_wolf_do_not_confirm_a_kill(self):
        self.tick()
        self.tick("w")
        self.rows.clear()
        self.assertEqual(self.tick()["action"], "wait")
        self.rows.append(self.wolf | {"id": "another"})
        self.assertEqual(self.tick("another")["action"], "wait")
        self.assertEqual(self.task["done"], 0)

    def test_group_can_end_a_fight_before_the_target_dies(self):
        self.tick()
        self.tick("w")
        self.frame["combat"] = True
        self.task["done"] = 2
        self.quest["objectives"].append(self.task | {"id": "next", "done": 0})
        self.assertEqual(self.tick("w")["action"], "clear")
        self.assertEqual(self.tick()["action"], "wait")
        self.frame["combat"] = False
        self.assertEqual(self.tick()["action"], "move")

    def test_selection_is_bounded_and_bound_to_the_objective(self):
        # A preexisting external lock cannot skip the request. Wrong
        # readbacks never confirm it, even with a nearby healthy wolf.
        self.assertEqual(self.tick("w")["action"], "select")
        self.assertEqual([self.tick("wrong")["action"] for _ in range(4)],
                         ["select", "select", "wait", "wait"])
        self.assertEqual(self.tick("w")["reason"], "selection-limit")
        self.task["done"] += 1
        self.assertEqual(self.tick("w")["action"], "clear")
        self.assertEqual(self.tick("w")["action"], "select")

    def test_untrusted_feedback_and_reused_time_never_authorize_a_strike(self):
        self.tick()
        self.assertEqual(self.tick("w", ready=1)["action"], "wait")
        self.assertEqual(self.tick("w", released=1)["action"], "release")
        self.assertEqual(self.tick("w")["action"], "attack")
        for t in (4, 1, 4, 10, float("nan")):
            with self.subTest(time=t):
                self.frame["time"] = t - 1
                self.assertNotEqual(self.tick("w")["action"], "attack")
        self.frame["time"] = 10
        self.assertEqual(self.tick("w")["action"], "select")

    def test_duplicate_identity_breaks_confirmation_even_after_a_strike(self):
        self.tick()
        self.tick("w")
        self.rows.append(self.wolf | {"alive": False})
        self.assertEqual(self.tick("w")["action"], "wait")
        self.rows.pop()
        self.assertEqual(self.tick("w")["action"], "select")

    def test_terminal_or_unrelated_combat_never_starts_a_fight(self):
        self.frame["combat"] = True
        self.assertEqual(self.tick()["action"], "wait")
        self.assertEqual(self.tick(released=False)["action"], "release")
        self.frame["combat"] = False
        self.assertEqual(self.tick()["action"], "select")
        self.quest["failed"] = True
        self.assertEqual(self.tick("w")["action"], "clear")
        self.assertEqual(self.tick()["state"], "failed")

    def test_prior_choice_cannot_override_new_target_evidence(self):
        goal = resolve(self.frame, self.rules)
        choice = select(goal, self.frame["xyz"], self.rows, zone_id="west",
                        locked="w", reachable=lambda row: True)
        for change in (dict(xyz=[0, 4.01, 0]), dict(xyz=[1, 0, 0]), dict(health=0),
                       dict(alive=False), dict(visible=False), dict(attackable=False),
                       dict(hostile=False), dict(species="bear"), dict(zoneId="east")):
            with self.subTest(change=change):
                self.combat = Combat()
                self.tick()
                rows = [self.wolf | change]
                result = self.combat.step(self.frame | {"time": self.frame["time"] + 1},
                                          goal, choice, rows, selected="w")
                self.assertNotIn(result["action"], ("move", "attack", "select"))

    def test_prior_objective_cannot_override_completion_or_loss_of_context(self):
        goal = resolve(self.frame, self.rules)
        choice = select(goal, self.frame["xyz"], self.rows, zone_id="west",
                        locked="w", reachable=lambda row: True)
        for change in (dict(alive=False), dict(instance=True), dict(zoneId="east"),
                       dict(quest=None), dict(quest=self.quest | {"failed": True}),
                       dict(quest=self.quest | {"complete": True}),
                       dict(quest=self.quest | {"objectives": [self.task | {"done": 2}]})):
            with self.subTest(change=change):
                self.combat = Combat()
                self.tick()
                frame = self.frame | change | {"time": self.frame["time"] + 1}
                before = deepcopy((frame, goal, choice, self.rows))
                result = self.combat.step(frame, goal, choice, self.rows, selected="w")
                self.assertNotIn(result["action"], ("select", "attack", "move"))
                self.assertEqual((frame, goal, choice, self.rows), before)
