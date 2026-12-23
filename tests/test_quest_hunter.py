"""Exercise regular quests with synthetic observations on a flat local survey.

Run python -B -m unittest discover -s tests -p test_quest_hunter.py.
Only the fixture supplies quest progress and selection. No clock, game,
installed assets, or actual input are involved.
"""
import unittest

from rift_taxi.adventure_combat import Combat
from rift_taxi.adventure_objectives import resolve
from rift_taxi.adventure_practice import _frame
from rift_taxi.adventure_pursuit import Hunter
from rift_taxi.pursuit_path import Ground
from rift_taxi.route_surface import RouteSurface


def task(key, x, done=0, total=1):
    # Deliberately keep "complete" false to exercise count-based advancement.
    return dict(id=key, name="Defeat wolves", done=done, total=total, complete=False,
                markers=[dict(id=key, zoneId="west", xyz=[x, 900, 30])])


class QuestHunterTests(unittest.TestCase):
    def setUp(self):
        tile = dict(xMin=0, zMin=0, rows=33, cols=33, step=2, heights=[900.] * 33**2)
        self.ground = Ground(RouteSurface(dict(alternatingTriangles=True, terrain=[tile])))
        self.rules = {("valley", "pack"): ("wolf", "hound"), ("valley", "alpha"): ("alpha",),
                      ("valley", "return"): ()}
        self.pack = task("pack", 34, done=1, total=2)
        self.quest = dict(id="valley", name="Valley", domain="regular", complete=False,
                          failed=False, objectives=[self.pack, task("alpha", 37), task("return", 44)])
        self.frame = dict(time=0, xyz=[30, 900, 30], zoneId="west", alive=True,
                          instance=False, combat=False, quest=self.quest)
        self.hound = dict(id="dog", name="Wolf", species="hound", xyz=[33, 900, 30],
                          zoneId="west", alive=True, visible=True, hostile=True, attackable=True, health=1)
        self.alpha = dict(self.hound, id="boss", species="alpha", xyz=[32, 900, 30])
        self.rows = [self.alpha, self.hound]
        self.hunter = Hunter(self.ground, rules=self.rules, domain="regular")

    def tick(self, time, selected=None, released=True):
        return self.hunter.step(dict(self.frame, time=time), self.rows, hunting=True,
                                selected=selected, released=released, ready=True)

    def test_credit_advances_from_partial_count_to_next_kill_then_travel(self):
        first = self.tick(0)
        self.assertEqual((first["action"], first["targetId"], first["objective"]["done"]),
                         ("select", "dog", 1))
        self.assertEqual(self.tick(1, "dog")["action"], "attack")
        # Another eligible mob cannot stand in for a missing credit update.
        self.rows = [self.alpha, dict(self.hound, id="another")]
        self.assertEqual(self.tick(2)["state"], "awaiting-progress")
        self.assertEqual(self.pack["done"], 1)
        self.pack["done"] = 2
        next_task = self.tick(3)
        self.assertEqual((next_task["objective"]["objectiveId"], next_task["targetId"]),
                         ("alpha", "boss"))
        self.assertEqual(self.tick(4, "boss")["action"], "attack")
        self.quest["objectives"][1]["complete"] = True
        self.assertEqual(self.tick(5, "boss")["action"], "clear")
        self.assertEqual(self.tick(6)["state"], "travel")
        self.quest["objectives"][2]["done"] = 1
        self.assertEqual(self.tick(7)["state"], "hold")
        self.quest["complete"] = True
        self.assertEqual(self.tick(8)["state"], "complete")

    def test_credited_task_is_skipped_and_moving_lock_released_on_update(self):
        self.pack["done"] = 2
        self.alpha["xyz"] = [40, 900, 30]
        self.assertEqual(self.tick(0)["targetId"], "boss")
        self.assertTrue(self.tick(1, "boss")["move"])
        # The target remains alive and visible when the quest advances.
        self.quest["objectives"][1]["done"] = 1
        self.assertEqual(self.tick(2, "boss", released=False)["action"], "release")
        self.assertEqual(self.tick(3, "boss")["action"], "clear")
        self.assertEqual(self.tick(4)["state"], "travel")

    def test_switch_during_chase_releases_and_clears_even_for_the_same_species_and_token(self):
        # Both journals accept this exact hound. A changed quest ID still
        # requires a fresh selection, including after switching back.
        self.hound["xyz"] = [42,900,30]
        self.rules["ridge","pack"] = ("wolf","hound")
        self.assertEqual(self.tick(0)["action"], "select")
        self.assertTrue(self.tick(1, "dog")["move"])
        self.quest["id"] = "ridge"
        self.assertEqual(self.tick(2, "dog", released=False)["action"], "release")
        self.assertEqual(self.tick(3, "dog")["action"], "clear")
        self.assertEqual(self.tick(4)["action"], "select")
        self.quest["id"] = "valley"
        self.pack["done"] = 2
        self.assertEqual(self.tick(5, "dog")["action"], "clear")
        self.assertEqual(self.tick(6)["targetId"], "boss")

    def test_rule_loss_and_stale_time_revoke_pending_selection(self):
        self.assertEqual(self.tick(0)["action"], "select")
        self.assertEqual(self.tick(0, "dog")["reason"], "stale-frame")
        self.assertEqual(self.tick(1, "dog")["action"], "select")
        del self.rules["valley", "pack"]
        lost = self.tick(2, "dog")
        self.assertEqual((lost["action"], lost["objective"]["reason"]), ("clear", "missing-rule"))
        self.rules["valley", "pack"] = ("wolf", "wolf")
        self.assertEqual(self.tick(3)["reason"], "invalid-rule")

    def test_lookalikes_and_ineligible_locks_cannot_be_struck(self):
        decoy = dict(self.hound, id="copy", species="sheep", xyz=[31, 900, 30])
        self.rows.extend([decoy, dict(decoy, id="friend", species="wolf", hostile=False),
                          dict(decoy, id="far", species="hound", zoneId="east")])
        self.assertEqual(self.tick(0, "copy")["targetId"], "dog")
        self.assertEqual(self.tick(1, "friend")["action"], "select")
        self.hound["attackable"] = False
        self.assertEqual(self.tick(2, "dog")["action"], "clear")

    def test_domain_is_explicit_at_resolution_and_combat_even_for_identical_ids(self):
        other = dict(self.frame, quest=dict(self.quest, domain="instant"))
        self.assertEqual(resolve(self.frame, self.rules)["state"], "hold")
        self.assertEqual(resolve(other, self.rules, domain="regular")["state"], "hold")
        unknown = dict(self.frame, quest=dict(self.quest, domain="other"))
        self.assertEqual(resolve(unknown, self.rules, domain="other")["state"], "hold")
        instant = resolve(other, self.rules)
        regular = self.tick(0)
        choice = regular["choice"]
        for combat, frame, goal in (
            (Combat(), self.frame, regular["objective"]),
            (Combat(domain="regular"), self.frame, instant),
            (Combat(), other, regular["objective"]),
        ):
            self.assertEqual(combat.step(frame, goal, choice, self.rows)["action"], "wait")
        self.quest["domain"] = "instant"
        self.assertEqual(self.tick(1, "dog")["action"], "clear")
        self.assertEqual(self.tick(2)["state"], "hold")

    def test_regular_run_never_inherits_the_instant_practice_rules(self):
        frame = _frame("west", [self.frame["xyz"]], 0, 0, [0, 0, 0], [0, 0, 0], False)
        frame["quest"]["domain"] = "regular"
        result = Hunter(self.ground, domain="regular").step(
            frame, self.rows, hunting=True, selected=None, released=True, ready=True)
        self.assertEqual(result["reason"], "missing-rule")

    def test_same_ids_do_not_carry_preference_or_completion_between_feeds(self):
        # The Instant Adventure prefers the pack. Re-evaluate distance on
        # the regular quest, even though the IDs and rules are identical.
        other = dict(self.frame, quest=dict(self.quest, domain="instant"))
        previous = resolve(other, self.rules)
        self.quest["objectives"][1] = task("alpha", 32)
        current = resolve(self.frame, self.rules, current=previous, domain="regular")
        self.assertEqual(current["objectiveId"], "alpha")
        other["quest"]["complete"] = True
        completed = resolve(other, self.rules)
        combat = Combat(domain="regular")
        self.assertEqual(combat.step(self.frame, completed, {}, [])["state"], "hold")
