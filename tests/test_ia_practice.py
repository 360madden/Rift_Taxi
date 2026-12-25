"""Prove the public practice command uses local IA decisions with no live inputs.

The scene is synthetic. These assertions deliberately distinguish damage,
selection and interaction from an event confirming the end of a quest.
"""
import json
from unittest import TestCase
from unittest.mock import patch

from test_console import invoke
from rift_taxi.ia import installation, launcher, trial
from rift_taxi.ia.policy import Pilot


class PracticeTests(TestCase):
    def setUp(self):
        # Even discovering the run directory would mix practice with a
        # real user's session. Fail if an offline command crosses that line.
        for module, name in ((installation, "run_directory"), (installation, "addon_directory"),
                             (launcher, "new_session"), (trial, "read_current"), (trial, "execute")):
            forbidden = patch.object(module, name, side_effect=AssertionError(name))
            forbidden.start()
            self.addCleanup(forbidden.stop)

    def rehearsal(self, *args, expected=0):
        code, out, err = invoke("ia", "practice", *args, "--json")
        self.assertEqual((code, err), (expected, ""), out)
        data = json.loads(out)
        self.assertEqual(data["schema"], "taxi.practice/1")
        self.assertEqual(data["classification"], "SYNTHETIC_MODEL_ONLY")
        self.assertFalse(data["gameInputSent"])
        return data

    def test_both_reaches_change_the_route_and_require_hits_recovery_and_rescue(self):
        distances = []
        for style in ("ranged", "melee"):
            data = self.rehearsal("--style", style)
            self.assertEqual(data, self.rehearsal("--style", style))
            self.assertTrue(data["modelCompleted"])
            self.assertEqual(data["style"], style)
            self.assertEqual(data["objectiveHits"], 4)
            self.assertEqual(data["selections"], 3)
            self.assertEqual(data["interactions"], 1)
            self.assertEqual(data["heals"], 1)
            self.assertGreaterEqual(data["casts"], data["objectiveHits"])
            self.assertGreaterEqual(data["recoveries"], 1)
            self.assertGreater(data["turns"], 0)
            self.assertGreater(data["travel"], 20)
            self.assertIn("completion event", data["reason"])
            distances.append(data["travel"])
        self.assertLess(distances[0], distances[1])

    def test_supplies_checks_inventory_kills_drops_and_two_destruction_methods(self):
        for style in ("melee", "ranged"):
            data = self.rehearsal("--scenario", "supplies", "--style", style)
            self.assertTrue(data["modelCompleted"], data["reason"])
            self.assertEqual((data["objectiveHits"], data["interactions"]), (8, 10))
            self.assertEqual(data["selections"], 12)
            events = [row["event"] for row in data["timeline"]]
            self.assertLess(events.index("Collected crate 2/2"), events.index("Delivered both crates"))
            self.assertLess(events.index("Looted pelt 2/2"), events.index("Delivered both pelts"))
            for event in ("Destroyed the den", "Disabled the beacon", "Repaired the console",
                          "Used the powder keg on the gate", "Defeated the commander"):
                self.assertIn(event, events)
        with patch.object(Pilot, "choose", return_value=None):
            held = self.rehearsal("--scenario", "supplies", expected=1)
            self.assertFalse(held["modelCompleted"] or held["selections"] or held["interactions"])

    def test_winterguard_rounds_a_wall_before_the_first_of_eight_personal_kills(self):
        # The name search initially fails. Only the simulated game knows
        # where cover ends. The recorded steps require direct hits and
        # separate counter changes before the completion event.
        for style in ("melee", "ranged"):
            with self.subTest(style=style):
                run = self.rehearsal("--scenario", "winterguard", "--style", style)
                self.assertTrue(run["modelCompleted"] and run["released"])
                self.assertGreater(run["selections"], 8)
                self.assertGreater(run["recoveries"], 0)
                self.assertLessEqual(run["recoveries"], 3)
                self.assertEqual((run["playerHits"], run["objectiveHits"]), (16, 16))
                self.assertEqual((run["firstDone"], run["killStepsWithHits"]), (0, 8))
                self.assertEqual(run["distinctObjectiveTargets"], 8)
                self.assertGreater(run["longestForward"], 3.)
                self.assertIn("completion event", run["reason"])

    def test_snow_furies_must_close_on_a_refusal_without_firing_through_cover(self):
        # The private client rejects the third enemy within the tooltip
        # distance. Only a fresh true ready state can expose a button.
        for style in ("melee", "ranged"):
            with self.subTest(style=style):
                hunt = self.rehearsal("--scenario", "snow-furies", "--style", style)
                self.assertTrue(hunt["modelCompleted"] and hunt["released"])
                self.assertFalse(hunt["gameInputSent"])
                self.assertEqual((hunt["firstDone"], hunt["lastDone"], hunt["lastTotal"]), (0, 8, 8))
                self.assertEqual((hunt["killStepsWithHits"], hunt["distinctObjectiveTargets"]), (8, 8))
                self.assertEqual(hunt["objectiveHits"], 80)
                self.assertLess(hunt["seconds"], 360.)
                if style == "ranged":
                    events = [item["event"] for item in hunt["timeline"]]
                    self.assertIn("Range refused inside learned reach", events)
                    self.assertIn("Shot blocked by cover", events)
                    self.assertGreater(hunt["casts"], hunt["objectiveHits"])

    def test_sight_rehearsal_uses_a_private_client_and_separate_decision_map(self):
        with patch("rift_taxi.ia.sight_map.load", side_effect=AssertionError("local files")):
            for style in ("ranged", "melee"):
                hunt = self.rehearsal("--scenario", "snow-furies", "--style", style,
                                      "--sight", "--facing")
                self.assertEqual(hunt["killStepsWithHits"], 8)
                self.assertEqual(hunt["objectiveHits"], 80)
                self.assertTrue(hunt["modelCompleted"] and hunt["released"])
                # The approach can find a firing position before a
                # blocked button appears. Require the delivered result.
                self.assertEqual(hunt["casts"], 80)
                events = {r["event"] for r in hunt["timeline"]}
                self.assertTrue({"Shot blocked by cover", "Shot rejected",
                                 "Sliding along the face"}.isdisjoint(events))
                self.assertGreater(hunt["sight"]["plans"], 0)
                self.assertGreater(hunt["sight"]["openings"], 0)
                self.assertEqual(hunt["sight"]["unknown"], 0)

    def test_gustrider_hunt_requires_both_objectives_and_excludes_the_wildcat(self):
        # Two separate counters share one quest. Clearing an attacker
        # in between must contribute neither a kill nor a named hit.
        for style in ("melee", "ranged"):
            with self.subTest(style=style):
                hunt = self.rehearsal("--scenario", "gustriders", "--style", style)
                self.assertTrue(hunt["modelCompleted"] and hunt["released"])
                self.assertEqual((hunt["firstDone"], hunt["firstTotal"]), (0, 6))
                self.assertEqual((hunt["lastDone"], hunt["lastTotal"]), (1, 1))
                self.assertEqual(hunt["killStageCounts"], [6, 1])
                self.assertEqual((hunt["playerHits"], hunt["objectiveHits"]), (68, 60))
                self.assertEqual(hunt["distinctObjectiveTargets"], 7)
                self.assertEqual(hunt["selections"], 7)
                self.assertGreaterEqual(hunt["recoveries"], 1)
                self.assertGreater(hunt["longestForward"], 3.)
                events = [row["event"] for row in hunt["timeline"]]
                self.assertLess(events.index("Cleared the wildcat, still 1/6"),
                                events.index("Defeated Gustrider 2/6"))
                self.assertLess(events.index("Reached cover"), events.index("Cleared cover"))
                self.assertLess(events.index("Defeated Gustrider 6/6"), events.index("Defeated Empowered Gustrider"))
                self.assertIn("completion event", hunt["reason"])

    def test_council_ambush_needs_local_turn_then_resumes_without_false_credit(self):
        for style in ("melee", "ranged"):
            data = self.rehearsal("--style", style, "--scenario", "council")
            self.assertTrue(data["modelCompleted"])
            self.assertEqual((data["playerHits"], data["objectiveHits"], data["selections"]), (6, 4, 2))
            events = [row["event"] for row in data["timeline"]]
            self.assertLess(events.index("Ambushed from behind"), events.index("Faced the attacker"))
            self.assertLess(events.index("Cleared the attacker, still 0/2"), events.index("Defeated leader 1/2"))
            self.assertEqual(events[-1], "Defeated leader 2/2")

        # The synthetic client must not unlock an ability on a timer.
        with patch("rift_taxi.ia.navigation.Navigator.face_attacker", return_value=None):
            stopped = self.rehearsal("--scenario", "council", expected=1)
        self.assertFalse(stopped["modelCompleted"])
        self.assertIn("under attack", stopped["reason"])
        self.assertEqual((stopped["playerHits"], stopped["objectiveHits"]), (0, 0))

    def test_drill_probe_and_defense_use_distinct_evidence(self):
        for style in ("ranged", "melee"):
            for name, counts in (("drill", (8, 8, 0, 0)), ("probe", (0, 11, 20, 20)),
                                 ("defense", (0, 0, 8, 0))):
                with self.subTest(style=style, scenario=name):
                    data = self.rehearsal("--style", style, "--scenario", name)
                    self.assertTrue(data["modelCompleted"], data["reason"])
                    self.assertIn("completion event", data["reason"])
                    self.assertEqual((data["placements"], data["interactions"],
                                      data["playerHits"], data["objectiveHits"]), counts)
                    events = [row["event"] for row in data["timeline"]]
                    self.assertEqual(data["itemsHeld"], {"drill": {"gem": 8}, "probe": {"bellygem": 10},
                                                        "defense": {}}[name])
                    if name == "drill":
                        for n in range(1, 9):
                            self.assertLess(events.index(f"Placed drill {n}/8"),
                                            events.index(f"Collected gem {n}/8"))
                    if name == "probe":
                        self.assertLess(events.index("Uprooted the first monarch"),
                                        events.index("Looted bellygem 1/10"))
                    if name == "defense":
                        self.assertIn("Defended wave 4/4", events)

    def test_movement_exercises_the_real_driver_and_lease_through_three_bends(self):
        for _ in range(2):
            result = self.rehearsal("--scenario", "movement")
            self.assertEqual(result["forwardPresses"], 1)
            self.assertGreaterEqual(result["runningTurns"], 3)
            self.assertGreaterEqual(result["forwardDuty"], .95)
            self.assertGreater(result["travel"], 60)
            self.assertTrue(result["released"] and result["modelCompleted"])
            self.assertGreater(result["renewals"], 15)
            self.assertLessEqual(result["finalGap"], 4.5)
        code, text, err = invoke("ia", "practice", "--scenario", "movement")
        self.assertEqual(code, 0, err)
        for phrase in ("Forward", "Running turns", "No game input"):
            self.assertIn(phrase, text)

    def test_all_objectives_without_credit_do_not_make_a_success(self):
        data = self.rehearsal("--scenario", "missing-credit", expected=1)
        self.assertEqual((data["objectiveHits"], data["interactions"]), (4, 1))
        self.assertFalse(data["modelCompleted"])
        self.assertIn("No quest credit", data["reason"])

    def test_decisions_must_come_from_the_same_pilot_as_the_game(self):
        # Withhold all pilot proposals. No part of the practice environment
        # may play for it or manufacture a hit/event on a time schedule.
        with patch.object(Pilot, "choose", return_value=None) as choose:
            data = self.rehearsal(expected=1)
            self.assertGreater(choose.call_count, 2)
            self.assertFalse(data["modelCompleted"])
            for key in ("travel", "objectiveHits", "casts", "interactions", "heals"):
                self.assertEqual(data[key], 0)

    def test_readable_output_works_at_small_widths_and_rejects_live_options(self):
        code, text, err = invoke("ia", "practice", width=48)
        self.assertEqual((code, err), (0, ""))
        self.assertLessEqual(max(map(len, text.splitlines())), 48)
        for label in ("RIFT TAXI", "Simulation", "No game input", "heal", "rescue", "hits"):
            self.assertIn(label, text)
        for args in (("--style", "unknown"), ("--character", "Ash@World"), ("--start",)):
            self.assertEqual(invoke("ia", "practice", *args)[0], 2)
