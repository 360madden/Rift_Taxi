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

    def tick(self, selected=None, *, override=None, **feedback):
        """Advance the fixture by one second and run the two upstream decisions."""
        self.frame["time"] += 1
        goal = resolve(self.frame, self.rules)
        choice = select(goal, self.frame["xyz"], self.rows, zone_id="west",
                        locked=selected, reachable=lambda row: True)
        if override:
            choice.update(override)
        result = self.combat.step(self.frame, goal, choice, self.rows,
                                  selected=selected, **feedback)
        self.assertEqual(set(result), {"state", "action", "targetId", "reason"})
        self.assertTrue(result["reason"])
        return result

    def start_chase(self):
        """Strike once and observe the same living wolf running out of reach."""
        self.combat = Combat(pursuit=True)
        self.assertEqual(self.tick()["action"], "select")
        self.assertEqual(self.tick("w")["action"], "attack")
        self.frame["combat"] = True
        self.wolf.update(health=1, xyz=[8, 0, 0])
        self.assertEqual(self.tick("w", ready=False)["action"], "move")

    def test_chase_tracks_the_lock_and_requires_a_stationary_strike(self):
        self.start_chase()
        # A closer wolf cannot take over the chase. Even a released flag
        # cannot authorize an attack in the frame the player moves into range.
        self.rows.append(self.wolf | dict(id="other", xyz=[1, 0, 0]))
        self.wolf["xyz"][0] = 10
        self.frame["xyz"][0] = 3
        moving = self.tick("w", released=False)
        self.assertEqual((moving["action"], moving["targetId"]), ("move", "w"))
        self.frame["xyz"][0] = 6
        self.assertEqual(self.tick("w")["reason"], "stop-before-strike")
        self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.assertEqual(self.tick("w", ready=False)["action"], "wait")
        self.assertEqual(self.tick("w")["action"], "attack")

    def test_blocked_swing_can_only_approach_the_current_target(self):
        # The caller certifies a detour around cover inside melee range.
        blocked = dict(state="approach", reason="blocked-swing")
        self.combat = Combat(pursuit=True)
        self.assertEqual(self.tick()["action"], "select")
        self.assertEqual(self.tick("w", override=blocked)["action"], "move")
        self.assertEqual(self.tick("w")["action"], "attack")
        self.frame["combat"] = True
        self.assertEqual(self.tick("w", override=blocked)["action"], "move")
        self.wolf["xyz"][1] = 3
        stale = blocked | dict(xyz=[0, 4, 0])
        self.assertEqual(self.tick("w", override=stale, released=False)["action"], "release")
        self.assertEqual(self.tick("w", override=dict(reason="blocked-swing"))["action"], "wait")

    def test_group_credit_while_moving_releases_then_clears_even_in_combat(self):
        self.start_chase()
        self.task["done"] = 2
        self.quest["objectives"].append(self.task | dict(id="next", done=0))
        for _ in range(2):
            self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.assertEqual(self.tick("w")["action"], "clear")
        self.assertEqual(self.tick()["action"], "wait")
        self.frame["combat"] = False
        self.assertEqual(self.tick()["state"], "travel")

    def test_chase_stops_on_loss_or_death_without_assuming_credit(self):
        self.start_chase()
        self.rows.clear()
        self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.rows.extend([self.wolf | dict(health=0, alive=False),
                          self.wolf | dict(id="other")])
        self.assertEqual(self.tick("other")["state"], "awaiting-progress")
        self.assertEqual(self.task["done"], 0)

    def test_progress_requires_reselection_even_when_the_wolf_remains_eligible(self):
        self.start_chase()
        self.task["done"] += 1
        self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.assertEqual(self.tick("w")["action"], "clear")
        self.frame["combat"] = False
        self.assertEqual(self.tick("w")["action"], "select")
        self.assertEqual(self.tick("w")["action"], "move")

    def test_stale_chase_needs_fresh_confirmation_before_resuming(self):
        self.start_chase()
        self.frame["time"] -= 1
        self.assertEqual(self.tick("w", released=False)["action"], "release")
        self.assertEqual(self.tick("w")["action"], "select")
        self.assertEqual(self.tick("w")["action"], "move")
        self.assertEqual(self.tick(None, released=False)["action"], "release")

    def test_trail_mode_still_stops_when_a_struck_wolf_leaves_melee(self):
        self.tick()
        self.assertEqual(self.tick("w")["action"], "attack")
        self.wolf["xyz"][1] += 1
        self.assertEqual(self.tick("w")["reason"], "target-out-of-reach")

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

    def test_confirmed_locks_do_not_exhaust_retries_after_brief_visibility_losses(self):
        # Repeatedly lose a moving target between clear observations.
        # Selection succeeds each time. The three-strike refusal for a
        # missing selection acknowledgement must remain a separate case.
        self.combat = Combat(pursuit=True)
        self.wolf["xyz"] = [12,0,0]
        for _ in range(5):
            self.assertEqual(self.tick()["action"], "select")
            self.assertEqual(self.tick("w")["action"], "move")
            self.wolf["visible"] = False
            self.assertEqual(self.tick("w",released=False)["action"], "release")
            self.assertEqual(self.tick("w")["action"], "clear")
            self.wolf["visible"] = True
        self.wolf["xyz"] = [2,0,0]
        self.assertEqual(self.tick()["action"], "select")
        self.assertEqual(self.tick("w")["action"], "attack")

    def test_confirmed_selection_during_visibility_loss_clears_without_spending_a_retry(self):
        # Losing the mob the instant the UI echoes the requested ID is
        # not a selection failure. This frame still cannot authorize a hit.
        self.combat = Combat(pursuit=True)
        for _ in range(4):
            self.assertEqual(self.tick()["action"], "select")
            self.wolf["visible"] = False
            self.assertEqual(self.tick("w")["action"], "clear")
            self.wolf["visible"] = True
        self.assertEqual(self.tick()["action"], "select")
        self.assertEqual(self.tick("w")["action"], "attack")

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
