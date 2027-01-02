"""Exercise real offline corridor feedback with invented, temporary route files.

Run python -B -m unittest discover -s tests -p test_plan_rehearsal.py.
No client, map assets, input backend or combat commands are involved.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi import plan_rehearsal as model
from rift_taxi.contracts import TraceError
from rift_taxi.route_plan import save_plan


class PlanRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "bends.json"
        self.plan = dict(schema="taxi.route-plan/1", name="Bends", zone="Synthetic",
                         mapId="test", mapSha256=None, axisOrder=["x", "y", "z"], upAxis="y",
                         intent="travel_and_defend", requiresFreshQualification=True,
                         executionEligible=False, points=[
            dict(name="Start", kind="guide", xyz=[0, 10, 0], action="travel", radius=None),
            dict(name="Pass", kind="guide", xyz=[0, 10, 2], action="travel", radius=None),
            dict(name="Rest", kind="hard_stop", xyz=[0, 10, 5], action="travel", radius=None),
            dict(name="Fight", kind="hard_stop", xyz=[5, 10, 5], action="fight", radius=8),
            dict(name="Finish", kind="destination", xyz=[5, 10, 10], action="travel", radius=None),
        ])
        save_plan(self.path, self.plan)

    def terrain_run(self, **options):
        """A flat synthetic field, with a real feedback loop and no keys."""
        return model.rehearse_plan(self.path, surface_profile=lambda guides: guides,
                                   height_at=lambda x,z: 10., validate_sweep=lambda a,b: True,
                                   **options)

    def test_continuous_damage_requires_measured_rises_then_full_recovery(self):
        result = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=5,
                                  prolonged=True, damage_per_second=7)
        self.assertEqual(result["status"], "arrived")
        self.assertGreater(result["holds"][0]["seconds"], 12)
        self.assertEqual(result["minimumHealth"], 60)
        self.assertEqual(len(result["simulatedActions"]), 10)
        self.assertEqual([d["charge"] for d in result["defenses"]], [1, 2])
        rows = {s["time"]: s for s in result["samples"]}
        for d in result["defenses"]:
            request = rows[d["time"]]
            self.assertTrue(request["released"])
            self.assertFalse(request["ability"])
            self.assertEqual(request["defense"], "requested")
            self.assertAlmostEqual(d["confirmedAt"] - d["time"], .25)
            self.assertEqual(rows[d["confirmedAt"]]["health"], 95)
        self.assertTrue(all(s["health"] == 100 for s in rows.values() if s["movement"]))

    def test_failed_or_overwhelmed_recovery_ends_the_journey(self):
        for rate, response, reason in ((6, False, "recovery-unconfirmed"),
                                       (40, True, "recovery-cooldown"),
                                       (80, True, "danger-health")):
            with self.subTest(rate=rate):
                result = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=5,
                                          prolonged=True, damage_per_second=rate, heal_response=response)
                self.assertEqual((result["status"], result["reason"]), ("stopped", reason))
                self.assertTrue(result["releasedAtEnd"])
                if not response:
                    self.assertNotIn("confirmedAt", result["defenses"][0])
                    self.assertLess(result["minimumHealth"], result["defenses"][0]["health"])

    def test_ambush_mid_bypass_resumes_the_same_path_before_planned_fight(self):
        for point in self.plan["points"][2:]:
            point["xyz"][2] += 35
        save_plan(self.path, self.plan, overwrite=True)
        result = self.terrain_run(
            scenario="recovered", blockers=[(0, 6+i, .60) for i in range(18)],
            hostiles=4, attack_at=(2.5,), wave_at=(3., 4.5, 6.5, 8.5),
            waves_per_fight=5, prolonged=True, damage_per_second=7)
        self.assertEqual(result["status"], "arrived")
        self.assertEqual(result["settledStops"], [2, 3, 4])
        bypass, = result["rejoins"]
        first, planned = result["holds"]
        self.assertTrue(bypass["reroute"])
        self.assertGreater(bypass["advanceXZ"], 18)
        self.assertLess(bypass["time"], first["start"])
        self.assertLess(first["end"], bypass["settledAt"])
        self.assertLess(bypass["settledAt"], planned["start"])
        self.assertLessEqual(bypass["missXZ"], .30)
        self.assertEqual([d["charge"] for d in result["defenses"]], [1, 2, 1, 2])
        for row in result["samples"]:
            x, _, z = row["xyz"]
            if 6 <= z <= 23:
                self.assertGreater(abs(x), .60)

    def test_missed_heal_or_cooldown_can_be_survived_by_finishing_under_protection(self):
        for rate, heal, reason in ((7, False, "recovery-unconfirmed"), (20, True, "recovery-cooldown")):
            with self.subTest(rate=rate):
                report = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=3,
                                          damage_per_second=rate, heal_response=heal, emergency=True)
                self.assertEqual(report["status"], "arrived")
                request, = report["emergencies"]
                self.assertEqual(request["reason"], reason)
                rows = [s for s in report["samples"] if s["time"] >= request["time"]]
                self.assertTrue(rows[0]["emergency"] and rows[0]["released"])
                self.assertFalse(rows[0]["ability"])
                self.assertTrue(all(s["health"] == request["health"] for s in rows if s["combat"]))
                self.assertTrue(all(s["health"] == 100 for s in rows if s["movement"]))
                last = report["simulatedActions"][-1]
                self.assertEqual(last["remaining"], 0)
                self.assertLess(request["time"], last["time"])
                self.assertLess(last["time"], request["deadline"])

    def test_backup_defense_cannot_hide_continued_damage_or_extend_itself(self):
        for waves, response, reason in ((3, False, "emergency-health-loss"), (5, True, "emergency-expired")):
            with self.subTest(waves=waves):
                report = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=waves,
                                          damage_per_second=7, heal_response=False, emergency=True,
                                          prolonged=True, emergency_response=response)
                self.assertEqual((report["status"], report["reason"]), ("stopped", reason))
                request, = report["emergencies"]
                self.assertLessEqual(report["samples"][-1]["time"], request["deadline"])
                self.assertTrue(report["releasedAtEnd"])

    def test_both_charges_spent_then_rest_after_confirmed_elimination(self):
        report = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=5,
                                  damage_per_second=12, prolonged=True, emergency=True)
        self.assertEqual(report["status"], "arrived")
        self.assertEqual([d["charge"] for d in report["defenses"]], [1, 2])
        self.assertEqual(report["emergencies"][0]["reason"], "recovery-depleted")
        rest = [s for s in report["samples"] if s.get("restOnly")]
        self.assertGreater(rest[0]["time"], report["simulatedActions"][-1]["time"])
        self.assertFalse(any(s["movement"] or s["ability"] or s["combat"] for s in rest))
        self.assertEqual(rest[-1]["health"], 100)
        self.assertTrue(any(e["reason"] == "rest-only" for e in report["events"]))

    def test_shield_loss_keeps_damage_and_cooldowns_until_confirmed_clear(self):
        for waves, shield, reason, hp in ((3, False, "emergency-health-loss", 42),
                                         (4, True, "emergency-expired", 46)):
            with self.subTest(reason=reason):
                report = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=waves,
                                          damage_per_second=7, prolonged=True, emergency=True,
                                          heal_response=False, emergency_response=shield, last_stand=True)
                self.assertEqual(report["status"], "arrived")
                attempt, = report["lastStands"]
                self.assertEqual((attempt["reason"], attempt["remaining"]), (reason, 2))
                self.assertLess(attempt["clearedAt"], attempt["deadline"])
                self.assertGreater(attempt["reserve"], 25)
                self.assertEqual(attempt["healthAtClear"], hp)
                self.assertLess(hp, attempt["health"])
                self.assertGreaterEqual(hp, attempt["reserve"])
                strikes = report["simulatedActions"]
                self.assertEqual(len(strikes), 2*waves)
                self.assertTrue(all(b["time"]-a["time"] >= .99999 for a,b in zip(strikes,strikes[1:])))
                self.assertEqual(strikes[-1]["remaining"], 0)
                self.assertGreater(strikes[-1]["time"], attempt["time"])
                for row in report["samples"]:
                    if row["movement"]:
                        self.assertEqual(row["health"], 100)
                    if row.get("lastStand"):
                        self.assertTrue(row["released"])
                        self.assertNotIn("emergency", row)

    def test_no_last_stand_for_heavy_damage_or_large_remaining_group(self):
        for rate, waves, reason in ((9, 3, "last-stand-health"), (7, 5, "last-stand-no-progress")):
            result = self.terrain_run(scenario="recovered", hostiles=4, waves_per_fight=waves,
                                      damage_per_second=rate, prolonged=True, emergency=True,
                                      heal_response=False, emergency_response=False, last_stand=True)
            self.assertEqual((result["status"], result["reason"]), ("stopped", reason))
            self.assertFalse(result["lastStands"])
            self.assertTrue(result["releasedAtEnd"])

    def test_sharp_unblocked_bend_reaches_apex_before_turning_back(self):
        start, corner, end = self.plan["points"][0], self.plan["points"][1], self.plan["points"][-1]
        corner["xyz"] = [0, 10, 10]
        for angle in (-160, -135, 110, 135, 160):
            with self.subTest(angle=angle):
                a = math.radians(angle)
                end["xyz"] = [10*math.sin(a), 10, 10+10*math.cos(a)]
                save_plan(self.path, dict(self.plan, points=[start,corner,end]), overwrite=True)
                report = self.terrain_run()
                self.assertEqual(report["status"], "arrived")
                self.assertEqual(report["settledStops"], [2])
                self.assertTrue(any(s["state"] == "aligning" and math.dist(s["xyz"], corner["xyz"]) <= .05
                                    for s in report["samples"]))

    def reinforced(self, expired=False, **overrides):
        settings = dict(scenario="recovered", hostiles=4, waves_per_fight=4 if expired else 3,
                        damage_per_second=7, prolonged=expired, heal_response=False,
                        emergency=True, emergency_response=expired, last_stand=True,
                        reinforce=True, late_hostiles=2)
        return self.terrain_run(**(settings | overrides))

    def test_late_pair_shares_original_deadline_and_strike_cooldown(self):
        for expired, hp, budget in ((False, 35, 29), (True, 39, 33)):
            with self.subTest(expired=expired):
                report = self.reinforced(expired)
                self.assertEqual(report["status"], "arrived")
                stand, = report["lastStands"]
                group, = report["reinforcements"]
                self.assertAlmostEqual(group["time"]-stand["time"], .4)
                self.assertEqual((group["count"], group["remaining"], group["reserve"]), (2, 4, budget))
                self.assertEqual(group["deadline"], stand["deadline"])
                self.assertLess(stand["clearedAt"], group["deadline"])
                self.assertEqual(stand["healthAtClear"], hp)
                self.assertEqual(len(report["emergencies"]), 1)
                self.assertEqual(report["waves"][-1]["count"], 2)
                self.assertEqual(report["waves"][-1]["encounter"], group["encounter"])
                strikes = report["simulatedActions"]
                self.assertEqual([a["remaining"] for a in strikes[-2:]], [2, 0])
                self.assertEqual(strikes[-1]["encounter"], group["encounter"])
                self.assertGreater(strikes[-2]["time"], group["time"])
                self.assertTrue(all(b["time"]-a["time"] >= .99999 for a,b in zip(strikes,strikes[1:])))
                self.assertTrue(all(s["health"] == 100 for s in report["samples"] if s["movement"]))

    def test_late_group_cannot_overdraw_health_time_or_roster(self):
        for options, reason in ((dict(late_delay=.25), "last-stand-health"),
                                (dict(late_hostiles=3), "last-stand-no-progress"),
                                (dict(reinforce=False), "last-stand-reinforced")):
            with self.subTest(options=options):
                report = self.reinforced(**options)
                self.assertEqual((report["status"], report["reason"]), ("stopped", reason))
                self.assertFalse(report["reinforcements"])
                self.assertTrue(report["releasedAtEnd"])
                self.assertNotIn("clearedAt", report["lastStands"][0])
                self.assertEqual(report["samples"][-1]["time"], report["waves"][-1]["time"])

    def test_group_arriving_during_rest_is_not_silently_skipped(self):
        report = self.reinforced(late_delay=2.)
        self.assertEqual(report["reason"], "last-stand-reengaged")
        stand, = report["lastStands"]
        self.assertLess(stand["clearedAt"], report["waves"][-1]["time"])
        self.assertAlmostEqual(report["waves"][-1]["time"]-stand["time"], 2.)
        self.assertTrue(report["releasedAtEnd"])
        self.assertFalse(report["reinforcements"])

    def test_four_late_groups_preserve_each_fresh_roster_and_deadline(self):
        for counts in ((1, 2, 1, 2), (2, 1, 2, 1), (1, 1, 1, 1), (2, 2, 2, 2)):
            with self.subTest(counts=counts):
                report = self.reinforced(hostiles=2, waves_per_fight=7, damage_per_second=5,
                                         prolonged=True, repeated=True, late_hostiles=0,
                                         late_counts=counts, late_delays=(.25, 1.25, 2.25, 3.25))
                self.assertEqual(report["status"], "arrived")
                stand, = report["lastStands"]
                groups = report["reinforcements"]
                self.assertEqual([g["count"] for g in groups], list(counts))
                self.assertEqual([g["ordinal"] for g in groups], [1, 2, 3, 4])
                self.assertEqual([g["deadline"] for g in groups], [stand["deadline"]]*4)
                self.assertEqual([g["reserve"] for g in groups], [41, 36, 31, 26])
                self.assertFalse(report["pendingLateArrivals"])
                self.assertEqual(report["minimumHealth"], 33)
                for wave, cast, group in zip(report["waves"][-4:], report["simulatedActions"][-4:], groups):
                    self.assertEqual(wave["encounter"], group["encounter"])
                    self.assertEqual(cast["encounter"], group["encounter"])
                    self.assertEqual(len(cast["targets"]), wave["count"])
                    self.assertLess(group["time"], cast["time"])
                    self.assertLess(cast["time"], stand["clearedAt"])
                self.assertTrue(all(s["health"] == 100 for s in report["samples"] if s["movement"]))

    def test_repeated_groups_do_not_override_health_or_progress(self):
        # The regular 7 HP/s missed-shield case cannot fund two more
        # strikes safely. Changing the schedule must never award extra HP.
        report = self.reinforced(repeated=True, late_delays=(.4, 1.4, 2.4))
        self.assertEqual(report["reason"], "last-stand-health")
        self.assertEqual(len(report["reinforcements"]), 1)
        self.assertEqual(len(report["pendingLateArrivals"]), 1)
        self.assertTrue(report["releasedAtEnd"])
        self.assertNotIn("clearedAt", report["lastStands"][0])

    def test_invalid_repeated_schedules(self):
        for change in (dict(repeated=1), dict(repeated=True,reinforce=False),
                       dict(late_dps=True), dict(late_dps=1.0), dict(late_dps=-1),
                       dict(late_dps=101), dict(late_hostiles=0, late_dps=1),
                       dict(late_delays=(.4,.4)),dict(late_delays=(1,.9)),
                       dict(late_delays=(.051,)),dict(late_delays=(5.55,)),
                       dict(late_delays=(.25,),late_delay=.25), dict(late_delays=[1,2,3,4,5,5.5]),
                       dict(late_counts=(1,2)), dict(late_counts=(1,2),late_hostiles=0,repeated=True),
                       dict(late_counts=(True,),late_hostiles=0,repeated=True)):
            with self.subTest(change=change), self.assertRaises(TraceError):
                self.reinforced(**change)

    def test_damage_depends_on_surviving_late_attackers_at_each_pulse(self):
        settings = dict(waves_per_fight=4, damage_per_second=5, prolonged=True,
                        repeated=True, late_delays=(.4, 1.4))
        for attackers in (3, 4):
            report = self.reinforced(hostiles=attackers, late_dps=1, **settings)
            self.assertEqual((report["status"], report["minimumHealth"]), ("arrived", 36))
            pulses = [(s["activeLate"], s["lateDamage"]) for s in report["samples"] if "lateDamage" in s]
            self.assertEqual(pulses, [(2, 1), (2, 1)])
            self.assertEqual(report["extraDamage"], 2)
            self.assertEqual([g["reserve"] for g in report["reinforcements"]], [33, 27])
            before = self.reinforced(hostiles=attackers, **settings)
            self.assertEqual(before["minimumHealth"]-report["minimumHealth"], 2)
            self.assertEqual([a["time"] for a in before["simulatedActions"]],
                             [a["time"] for a in report["simulatedActions"]])
            high = self.reinforced(hostiles=attackers, late_dps=2, **settings)
            self.assertEqual(high["reason"], "last-stand-damage-rate")
            self.assertEqual(high["extraDamage"], 2)
            self.assertTrue(high["releasedAtEnd"])
            self.assertFalse(high["resumes"])

    def test_half_points_carry_across_additions_and_strikes(self):
        report = self.reinforced(waves_per_fight=4, damage_per_second=5, prolonged=True,
                                 repeated=True, late_delays=(.4, 1.4), late_hostiles=0,
                                 late_counts=(1, 1), late_dps=1)
        self.assertEqual(report["status"], "arrived")
        self.assertEqual([(s["activeLate"], s["lateDamage"]) for s in report["samples"] if "lateDamage" in s],
                         [(1, 1), (1, 0), (2, 1), (1, 1), (1, 0)])
        self.assertEqual(report["extraDamage"], 3)

    def test_reserve_at_refusal_is_separate_from_the_last_accepted_pair(self):
        # Accepted groups alone overstate the remaining margin when a
        # fourth pair would force the projected reserve below the floor.
        settings = dict(hostiles=2, waves_per_fight=7, damage_per_second=5, prolonged=True,
                        repeated=True, late_delays=(.25, 1.25, 2.25, 3.25))
        self.assertIsNone(self.reinforced(**settings)["reserveRefusal"])
        report = self.reinforced(late_dps=1, **settings)
        self.assertEqual(report["reason"], "last-stand-health")
        self.assertEqual(report["reinforcements"][-1]["reserve"], 29)
        self.assertEqual(report["reserveRefusal"], dict(time=report["elapsedSeconds"],
                         current=35, maximum=100, loss=4, pulses=3, reserve=23, minimum=26))
        self.assertEqual(report["reserveRefusal"]["time"],report["waves"][-1]["time"])
        self.assertFalse(report["samples"][-1]["ability"] or report["samples"][-1]["movement"])

    def test_cli_repeats_late_offsets_and_sizes(self):
        args = [str(self.path), "--scenario", "recovered", "--hostiles", "2", "--waves-per-fight", "7",
                "--damage-per-second", "5", "--prolonged", "--emergency", "--no-heal-response",
                "--no-emergency-response", "--last-stand", "--reinforce", "--repeated",
                "--late-delay", ".25", "--late-delay", "1.25", "--late-count", "1", "--late-count", "2",
                "--late-dps", "1"]
        with redirect_stdout(StringIO()) as stdout:
            self.assertEqual(model.main(args), 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["status"], "arrived")
        self.assertEqual([g["count"] for g in report["reinforcements"]], [1, 2])
        self.assertEqual(report["lateDamagePerSecond"], 1)
        self.assertEqual(report["extraDamage"], 2)
        self.assertFalse(report["lateTrialIncomplete"])

    def test_cli_distinguishes_arrival_from_exercising_the_late_schedule(self):
        args = [str(self.path), "--scenario", "recovered", "--hostiles", "2", "--prolonged",
                "--emergency", "--no-heal-response", "--no-emergency-response", "--last-stand",
                "--reinforce", "--repeated", "--late-hostiles", "2", "--late-delay", "5.5"]
        # A short fight never triggers the stand. With seven waves the
        # stand does happen, but the remaining walk ends before the pair.
        for waves in (1, 7):
            with self.subTest(waves=waves), redirect_stdout(StringIO()) as stdout:
                self.assertEqual(model.main(args + ["--waves-per-fight", str(waves),
                                                    "--damage-per-second", "5"]), 1)
                report = json.loads(stdout.getvalue())
                self.assertEqual(report["status"], "arrived")
                self.assertTrue(report["lateTrialIncomplete"])
                self.assertFalse(report["reinforcements"])
                self.assertEqual(len(report["pendingLateArrivals"]), int(waves==7))
                if waves==7:
                    self.assertGreater(report["pendingLateArrivals"][0], report["elapsedSeconds"])

    def test_separate_surprise_attack_does_not_prove_cover_during_shield_loss(self):
        report = self.reinforced(hostiles=2, waves_per_fight=7, damage_per_second=5,
                                 prolonged=True, repeated=True, late_delays=(4.,))
        self.assertEqual(report["status"], "arrived")
        self.assertFalse(report["pendingLateArrivals"] or report["reinforcements"])
        self.assertGreater(report["waves"][-1]["time"], report["holds"][0]["end"])
        self.assertTrue(report["lateTrialIncomplete"])
        self.assertEqual(report["simulatedActions"][-1]["encounter"], report["waves"][-1]["encounter"])

    def test_long_barriers_are_bounded_and_final_disk_is_checked(self):
        disks = [(500,500,.3)]*511+[(0,0,.6)]
        self.assertEqual(self.terrain_run(blockers=disks)["status"], "blocked")
        with self.assertRaisesRegex(TraceError, "at most 512"):
            self.terrain_run(blockers=disks+[(500,500,.3)])

    def test_late_group_options_are_bounded(self):
        for options in (dict(late_hostiles=True), dict(late_hostiles=1), dict(late_hostiles=7),
                        dict(late_delay=.11), dict(late_delay=0), dict(late_delay=3),
                        dict(last_stand=False), dict(reinforce=1)):
            with self.subTest(options=options), self.assertRaises(TraceError):
                self.reinforced(**options)

    def test_invalid_backup_settings(self):
        for options in (dict(last_stand=True), dict(last_stand=1),
                        dict(emergency=True), dict(emergency_response=False),
                        dict(emergency=1, damage_per_second=7), dict(emergency_response=0)):
            with self.assertRaises(TraceError):
                self.terrain_run(scenario="recovered", hostiles=4, **options)

    def test_reject_invalid_attrition(self):
        for options in (dict(hostiles=1, damage_per_second=7), dict(heal_response=1),
                        *(dict(hostiles=4, damage_per_second=r) for r in (-1, 101, True, 1.5))):
            with self.assertRaises(TraceError):
                self.terrain_run(scenario="recovered", **options)

    def test_group_survivors_require_separate_confirmed_actions(self):
        for count in range(2,7):
            with self.subTest(count=count):
                result = self.terrain_run(scenario="recovered", hostiles=count)
                self.assertEqual(result["status"], "arrived")
                actions = result["simulatedActions"]
                self.assertEqual([a["attackers"] for a in actions], list(range(count,0,-2)))
                self.assertEqual(actions[-1]["remaining"], 0)
                self.assertEqual(len({key for a in actions for key in a["targets"]}), count)
                for a,b in zip(actions,actions[1:]):
                    self.assertGreaterEqual(b["time"]-a["time"], .999999)
                self.assertTrue(all(not s["movement"] for s in result["samples"]
                                    if s["combat"] or s["health"] < 100))
                self.assertFalse(result["gameInputSent"])

    def test_unconfirmed_group_cannot_consume_more_actions(self):
        result = self.terrain_run(scenario="persistent", hostiles=6)
        self.assertEqual(result["reason"], "recovery-timeout")
        self.assertEqual(len(result["simulatedActions"]), 1)
        self.assertEqual(result["simulatedActions"][0]["remaining"], 6)
        self.assertTrue(result["releasedAtEnd"])

    def test_rejoin_at_required_fight_does_not_duplicate_or_skip_the_stop(self):
        clean = self.terrain_run(scenario="recovered", hostiles=4)
        when = clean["simulatedActions"][0]["time"]+.25
        report = self.terrain_run(scenario="recovered", hostiles=4, displacements=[(when,0,2)])
        self.assertEqual(report["status"], "arrived", report["reason"])
        self.assertEqual(report["settledStops"], [2,3,4])
        self.assertEqual(len(report["simulatedActions"]), 2)
        self.assertEqual(len(report["rejoins"]), 1)
        self.assertEqual(report["rejoins"][0]["pointIndex"], 3)
        self.assertEqual(report["rejoins"][0]["xyz"], report["displacements"][0]["xyz"])
        self.assertLessEqual(report["rejoins"][0]["missXZ"], .05)

    def test_two_knocks_at_one_stop_keep_original_anchor_and_one_encounter(self):
        clean = self.terrain_run(scenario="recovered", hostiles=6)
        when = clean["simulatedActions"][0]["time"]
        result = self.terrain_run(scenario="recovered", hostiles=6,
                                  displacements=[(when+.2,0,1),(when+1.2,0,1)])
        self.assertEqual(result["status"], "arrived", result["reason"])
        self.assertEqual(len(result["simulatedActions"]), 3)
        self.assertEqual(len(result["rejoins"]), 1)
        self.assertEqual(result["rejoins"][0]["anchor"], result["displacements"][0]["fromXYZ"])
        self.assertLessEqual(result["rejoins"][0]["missXZ"], .05)

    def test_second_fight_interrupts_return_without_advancing_target(self):
        result = self.terrain_run(scenario="recovered", hostiles=4, attack_at=[.35,4.8],
                                  displacements=[(.6,2,0)])
        self.assertEqual(result["status"], "arrived", result["reason"])
        self.assertEqual(len(result["rejoins"]), 1)
        self.assertEqual(result["resumes"], 3)
        self.assertGreater(result["rejoins"][0]["settledAt"], 4.8+3.)
        self.assertEqual(result["settledStops"], [2,3,4])

    def test_displaced_ambush_returns_to_original_span_before_fight(self):
        result = self.terrain_run(scenario="recovered", hostiles=4, attack_at=[.35],
                                  displacements=[(.6,2,0)])
        self.assertEqual(result["status"], "arrived", result["reason"])
        self.assertEqual(result["settledStops"], [2,3,4])
        self.assertEqual(result["resumes"], 2)
        self.assertEqual(len(result["rejoins"]), 1)
        self.assertEqual(result["rejoins"][0]["pointIndex"], 2)
        self.assertEqual(result["rejoins"][0]["anchor"], result["displacements"][0]["fromXYZ"])
        self.assertEqual(len(result["simulatedActions"]), 4)

    def test_unmapped_or_noncombat_knocks_and_invalid_groups_are_refused(self):
        with self.assertRaises(TraceError):
            model.rehearse_plan(self.path, displacements=[(.5,2,0)])
        with self.assertRaises(TraceError):
            self.terrain_run(displacements=[(.5,2,0)])
        for bad in (True,0,7,2.5):
            with self.assertRaises(TraceError):
                self.terrain_run(hostiles=bad)

    def test_three_overlapping_groups_share_cooldown_and_detour_after_quiet(self):
        result = self.terrain_run(scenario="recovered", hostiles=4, attack_at=(.35,),
                                  wave_at=(.75,1.1), displacements=[(.6,2,0)],
                                  blockers=[(1,2.1,.35)])
        self.assertEqual(result["status"], "arrived", result["reason"])
        self.assertEqual(len(result["waves"]),4)  # Includes the later planned fight.
        hits = result["simulatedActions"]
        self.assertEqual(len(hits),8)
        self.assertEqual(len({t for h in hits for t in h["targets"]}),16)
        self.assertEqual(hits[1]["attackers"],10)
        self.assertEqual(hits[5]["remaining"],0)
        for a,b in zip(hits,hits[1:]):
            self.assertGreaterEqual(b["time"]-a["time"],.999999)
        detour, = result["rejoins"]
        self.assertTrue(detour["detour"])
        self.assertGreater(len(detour["guides"]),2)
        self.assertLessEqual(detour["missXZ"],.05)
        self.assertGreaterEqual(detour["time"],hits[5]["time"]+3.19)
        self.assertEqual(result["settledStops"],[2,3,4])
        self.assertEqual(result["resumes"],2)

    def test_sealed_return_still_defends_supported_landing_until_quiet(self):
        wall = [(1,2.1+offset,.4) for offset in (-1.5,-1.,-.5,0.,.5,1.,1.5)]
        result = self.terrain_run(scenario="recovered",hostiles=4,attack_at=(.35,),
                                  wave_at=(.75,1.1),displacements=[(.6,2,0)],blockers=wall)
        self.assertEqual(result["status"],"blocked")
        self.assertIn("mapped obstacle",result["reason"])
        self.assertEqual(len(result["simulatedActions"]),6)
        self.assertEqual(result["simulatedActions"][-1]["remaining"],0)
        self.assertEqual(result["resumes"],0)
        self.assertFalse(result["rejoins"])
        self.assertFalse(any(s["movement"] for s in result["samples"] if s["time"] >= .35))
        # If the actor itself is inside the obstacle, the position is unsafe.
        blocked = self.terrain_run(scenario="recovered",hostiles=4,attack_at=(.35,),
                                   displacements=[(.6,2,0)],blockers=[(2,2.1,.4)])
        self.assertEqual(blocked["status"],"blocked")
        self.assertEqual(blocked["elapsedSeconds"],.6)

    def test_never_extend_deadline_for_fresh_groups(self):
        result = self.terrain_run(scenario="recovered", hostiles=6, attack_at=(.35,),
                                  wave_at=(.5,1.,1.5,2.))
        self.assertEqual(result["reason"],"recovery-timeout")
        self.assertEqual(result["elapsedSeconds"],12.35)
        self.assertTrue(result["releasedAtEnd"])
        self.assertEqual(result["resumes"],0)

    def test_explicit_arrival_during_healing_restarts_quiet(self):
        result = self.terrain_run(scenario="recovered", hostiles=2, attack_at=(.35,),
                                  wave_at=(2.,399.))
        self.assertEqual(result["unusedWaves"],[399.])
        self.assertEqual(result["status"],"arrived")
        self.assertEqual(len(result["simulatedActions"]),3)
        self.assertFalse(any(s["movement"] for s in result["samples"] if .35 <= s["time"] < 5.2))

    def test_invalid_groups_and_barriers_fail_closed(self):
        for opts in (dict(hostiles=1,wave_at=[1]),dict(hostiles=4,wave_at=[2,1]),
                     dict(hostiles=2,waves_per_fight=4),dict(blockers=[(0,0,-1)]),
                     dict(blockers=[(0,math.nan,1)])):
            with self.assertRaises(TraceError):
                self.terrain_run(**opts)
        check = model._blocked_sweep(lambda a,b: None, [(0,0,.01)])
        with self.assertRaisesRegex(TraceError,"mapped obstacle"):
            check((-.15,1,0),(.15,1,0))

    def test_confirmed_progress_extends_planned_fight_only_when_enabled(self):
        report = self.terrain_run(scenario="recovered",hostiles=4,prolonged=True,waves_per_fight=9)
        self.assertEqual(report["status"],"arrived",report["reason"])
        self.assertEqual(report["settledStops"],[2,3,4])
        self.assertEqual(len(report["simulatedActions"]),18)
        self.assertGreater(report["extensions"],0)
        hold, = report["holds"]
        self.assertAlmostEqual(hold["seconds"],20.2,delta=.1)
        self.assertTrue(all(not s["movement"] for s in report["samples"]
                            if hold["start"] <= s["time"] < hold["end"]))
        self.assertEqual(sum(e["state"]=="extended" for e in report["events"]),1)
        with self.assertRaises(TraceError):
            self.terrain_run(scenario="recovered",hostiles=4,waves_per_fight=9)
        for bad in (1,"yes",None):
            with self.assertRaises(TraceError):
                self.terrain_run(hostiles=4,prolonged=bad)

    def test_prolonged_unconfirmed_and_endless_encounters_still_time_out(self):
        for outcome,limit in (("persistent",12.),("recovered",30.)):
            report = self.terrain_run(scenario=outcome,hostiles=6,attack_at=[.35],
                                      wave_at=range(1,20),prolonged=True)
            self.assertEqual(report["reason"],"recovery-timeout")
            self.assertEqual(report["holds"][0]["seconds"],limit)
            self.assertEqual(report["resumes"],0)
            self.assertTrue(report["releasedAtEnd"])
            self.assertFalse(report["gameInputSent"])

    def test_forward_rejoin_requires_walked_path_and_preserves_next_stop(self):
        # A long straight approach, with a transverse strip between the
        # displaced actor and the original anchor. Earlier legs stay intact.
        self.plan["points"][2]["xyz"] = [0,10,18]
        self.plan["points"][3]["xyz"] = [5,10,18]
        self.plan["points"][4]["xyz"] = [5,10,23]
        save_plan(self.path,self.plan,overwrite=True)
        wall = [(.35,3+i*.48,.27) for i in range(-3,4)]
        opts = dict(scenario="recovered",hostiles=4,attack_at=[.5],prolonged=True,
                    wave_at=[1,2,3,4,5],displacements=[(.75,2,0)],blockers=wall)
        report = self.terrain_run(**opts)
        self.assertEqual(report["status"],"arrived",report["reason"])
        self.assertEqual(report["settledStops"],[2,3,4])
        leg, = report["rejoins"]
        self.assertGreater(leg["advanceXZ"],0)
        self.assertAlmostEqual(leg["anchor"][2],3+leg["advanceXZ"])
        self.assertLessEqual(leg["missXZ"],.05)
        self.assertGreater(leg["settledAt"],leg["time"])
        self.assertGreater(leg["time"],12.5)
        for a,b in zip(report["samples"],report["samples"][1:]):
            if b.get("displaced"):
                continue
            self.assertAlmostEqual(math.dist(a["xyz"][::2],b["xyz"][::2]),6*a["forwardSeconds"])
        sealed = self.terrain_run(**opts,bridge_bounds=(((-1,3),(2,12)),))
        self.assertEqual(sealed["status"],"blocked")
        self.assertFalse(sealed["rejoins"])

    def test_default_pauses_at_the_fight_and_hashes_exact_bytes(self):
        # Whitespace must also change the pin used by an importing editor.
        raw = self.path.read_bytes() + b" \r\n"
        self.path.write_bytes(raw)
        report = model.rehearse_plan(self.path)
        self.assertEqual(report["planSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(report["status"], "paused")
        self.assertEqual(report["requiredStops"], [2, 3, 4])
        self.assertEqual(report["settledStops"], [2, 3])
        self.assertEqual(report["events"][-1]["state"], "paused")
        self.assertTrue(report["requiresFreshQualification"])
        for key in ("executionEligible", "worldCollisionVerified", "physicalQualification",
                    "combatOutcomeVerified", "gameInputSent"):
            self.assertIs(report[key], False)

    def test_byte_snapshot_is_independent_of_later_file_edits(self):
        raw = self.path.read_bytes()
        expected = model.rehearse_plan(self.path, scenario="recovered", half_width=.75)
        self.path.write_bytes(raw + b" ")
        self.assertEqual(model.rehearse_bytes(raw, scenario="recovered", half_width=.75), expected)
        self.assertNotEqual(model.rehearse_plan(self.path)["planSha256"], expected["planSha256"])
        for bad in (raw.decode(), b"{}", json.dumps(dict(self.plan, executionEligible=True)).encode()):
            with self.assertRaises(model.TraceError):
                model.rehearse_bytes(bad)

    def test_profile_and_actual_ground_drive_the_same_snapshot_and_file_rehearsal(self):
        start, end = self.plan["points"][0], self.plan["points"][-1]
        end["xyz"] = [0,10,12]
        save_plan(self.path, dict(self.plan, points=[start,end]), overwrite=True)
        def terrain(guides):
            return [guides[0], (0,12,6), guides[1]]

        def height(x,z):
            return 10 + min(z,12-z)/3 + .04*math.sin(z*math.pi/12)

        observed = []
        kwargs = dict(surface_profile=terrain, height_at=height,
                      validate_sweep=lambda a,b: observed.append((a,b)))
        result = model.rehearse_plan(self.path, **kwargs)
        self.assertEqual(result["status"], "arrived")
        pairs = [(tuple(a["xyz"]),tuple(b["xyz"])) for a,b in
                 zip(result["samples"],result["samples"][1:]) if "W" in a["movement"]]
        self.assertEqual(observed, pairs)
        self.assertAlmostEqual(max(b[1] for _,b in observed),12.04)
        self.assertEqual(model.rehearse_bytes(self.path.read_bytes(),**kwargs),result)
        self.assertFalse(result["worldCollisionVerified"])

    def test_ground_gap_blocks_before_the_bad_step_and_releases_held_keys(self):
        for bad in (None, False, math.nan, 10.11):
            with self.subTest(bad=bad):
                result = model.rehearse_plan(self.path,
                    height_at=lambda x,z: 10 if z < .8 else bad)
                self.assertEqual(result["status"], "blocked")
                self.assertTrue(result["releasedAtEnd"])
                self.assertEqual(result["movementEdges"],2)
                self.assertAlmostEqual(result["samples"][-1]["xyz"][2],.6)
                self.assertFalse(result["samples"][-1]["movement"])

    def test_recovery_preserves_pose_and_yaw_across_both_obligations(self):
        report = model.rehearse_plan(self.path, scenario="recovered")
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["settledStops"], [2, 3, 4])
        rows = report["samples"]
        self.assertEqual(report["elapsedSeconds"], rows[-1]["time"])
        settled = [r for r in rows if r["state"] == "settled"]
        self.assertEqual([r["pointIndex"] for r in settled], [2, 3, 4])
        self.assertTrue(all(r["released"] for r in settled))
        # The first 5-unit leg settles a fraction short of its nominal end.
        # Snapping to the authored coordinates would falsify the next start.
        self.assertNotEqual(settled[0]["xyz"], self.plan["points"][2]["xyz"])
        for a, b in zip(rows, rows[1:]):
            self.assertAlmostEqual(b["time"] - a["time"], .05)
            if a["pointIndex"] != b["pointIndex"] or a["state"] in ("holding", "settled"):
                self.assertEqual((a["xyz"], a["yaw"]), (b["xyz"], b["yaw"]))
        held = [r for r in rows if r["state"] == "holding"]
        self.assertGreaterEqual(held[-1]["time"] - held[0]["time"], 3.)
        self.assertLessEqual(math.dist(rows[-1]["xyz"], self.plan["points"][-1]["xyz"]), .30)

    def test_terminal_or_persistent_encounter_never_starts_the_next_span(self):
        for scenario, reason in (("persistent", "recovery-timeout"), ("death", "dead"),
                                 ("stop", "stop-requested"), ("stale", "stale-feed"),
                                 ("release-failed", "release-failed")):
            with self.subTest(scenario=scenario):
                report = model.rehearse_plan(self.path, scenario=scenario)
                self.assertEqual((report["status"], report["reason"]), ("stopped", reason))
                self.assertEqual(report["settledStops"], [2, 3])
                self.assertTrue(all(r["pointIndex"] <= 3 for r in report["samples"]))

    def test_fight_at_destination_is_not_silently_completed(self):
        self.plan["points"].pop()
        self.plan["points"][-1]["kind"] = "destination"
        save_plan(self.path, self.plan, overwrite=True)
        self.assertEqual(model.rehearse_plan(self.path)["status"], "paused")
        self.assertEqual(model.rehearse_plan(self.path, scenario="recovered")["status"], "arrived")

    def test_unknown_height_blocks_the_affected_span_without_inventing_y(self):
        for index, expected_stops in ((0, []), (1, []), (4, [2, 3])):
            with self.subTest(index=index):
                self.plan["points"][index]["xyz"][1] = None
                save_plan(self.path, self.plan, overwrite=True)
                report = model.rehearse_plan(self.path, scenario="recovered")
                self.assertEqual(report["missingHeightIndices"], [index])
                self.assertEqual((report["status"], report["reason"]), ("blocked", "unknown-height"))
                self.assertEqual(report["settledStops"], expected_stops)
                if index == 0:
                    self.assertEqual(report["samples"], [])
                    self.assertIsNone(report["events"][0]["xyz"][1])
                self.plan["points"][index]["xyz"][1] = 10

    def test_steep_span_and_budget_exhaustion_cannot_skip_a_stop(self):
        with patch.object(model, "MAX_SAMPLES", 5):
            report = model.rehearse_plan(self.path)
            self.assertEqual((report["status"], report["reason"]), ("blocked", "sample-budget"))
            self.assertEqual(len(report["samples"]), 5)
        self.plan["points"][1]["xyz"][1] = 99
        save_plan(self.path, self.plan, overwrite=True)
        report = model.rehearse_plan(self.path)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["settledStops"], [])

    def test_cli_writes_one_bounded_trace_and_refuses_to_overwrite(self):
        out = self.path.with_name("result.json")
        args = [str(self.path), "--scenario", "recovered", "--out", str(out)]
        with redirect_stdout(StringIO()) as stdout:
            self.assertEqual(model.main(args), 0)
        raw = out.read_bytes()
        self.assertLessEqual(len(raw), model.MAX_RESULT_BYTES)
        self.assertEqual(json.loads(raw), model.rehearse_plan(self.path, scenario="recovered"))
        self.assertNotIn("samples", json.loads(stdout.getvalue()))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            model.main(args)
        self.assertEqual(out.read_bytes(), raw)

    def test_ambush_uses_the_same_gate_as_scheduled_fight(self):
        result = model.rehearse_plan(self.path, scenario="recovered", attack_at=[.25])
        self.assertEqual(result["status"], "arrived")
        self.assertEqual(result["settledStops"], [2, 3, 4])
        self.assertEqual(result["resumes"], 2)
        self.assertTrue(result["releasedAtEnd"])
        self.assertGreater(result["movementEdges"], 0)
        self.assertEqual(result["unusedAttacks"], [])
        self.assertEqual([a["planned"] for a in result["simulatedActions"]], [False, True])
        for row in result["samples"]:
            if row["ability"]:
                self.assertTrue(row["released"] and row["combat"])
                self.assertEqual(row["ability"], "sweeping-strike")
            if row["combat"] or row["health"] < 100 or row["state"] == "holding":
                self.assertEqual(row["movement"], [])

    def test_unplanned_threats_cannot_clear_by_timer_or_advance_stops(self):
        for scenario in ("death", "stop", "release-failed", "persistent", "stale"):
            result = model.rehearse_plan(self.path, scenario=scenario, attack_at=[.25])
            self.assertTrue(result["releasedAtEnd"])
            self.assertEqual(result["status"], "stopped")
            self.assertEqual(result["settledStops"], [])
            self.assertEqual(result["resumes"], 0)
            self.assertLessEqual(len(result["simulatedActions"]), 1)
        save_plan(self.path, dict(self.plan, intent="travel"), overwrite=True)
        result = model.rehearse_plan(self.path, scenario="recovered", attack_at=[.25])
        self.assertEqual(result["reason"], "recovery-timeout")
        self.assertEqual(result["simulatedActions"], [])

    def test_unreached_or_invalid_ambush_time(self):
        result = model.rehearse_plan(self.path, scenario="recovered", attack_at=[200])
        self.assertEqual(result["unusedAttacks"], [200])
        for attacks in ([2, 1], [-1], [1, 1], [float("nan")]):
            with self.assertRaises(model.TraceError):
                model.rehearse_plan(self.path, attack_at=attacks)

    def test_followup_attack_cannot_delay_stop_or_enable_a_strike(self):
        for scenario in ("death", "stop", "release-failed", "stale"):
            result = model.rehearse_plan(self.path, scenario=scenario, attack_at=[.25, .26, .30])
            self.assertEqual(result["elapsedSeconds"], .30)
            self.assertEqual(result["status"], "stopped")
            self.assertEqual(result["simulatedActions"], [])
            self.assertTrue(result["releasedAtEnd"])
            if scenario == "release-failed":
                self.assertFalse(result["lastObservedRelease"])

    def test_final_fight_recovery_is_not_a_movement_resume(self):
        self.plan["points"].pop()
        self.plan["points"][-1]["kind"] = "destination"
        save_plan(self.path, self.plan, overwrite=True)
        result = model.rehearse_plan(self.path, scenario="recovered")
        self.assertEqual((result["recoveries"], result["resumes"]), (1, 0))

    def test_short_final_step_releases_before_next_frame(self):
        # A whole .05s movement would leave just .005 before the stop plane.
        # Verify the actual inert controller call, not only the reported XYZ.
        calls = []

        class RecordingGate(model.HeldInputController):
            def apply(self, requested_keys, pose):
                calls.append((self._clock(), tuple(requested_keys)))
                return super().apply(requested_keys, pose)

        start, end = self.plan["points"][0], self.plan["points"][-1]
        end["xyz"] = [0, 10, 3.305]
        save_plan(self.path, dict(self.plan, points=[start, end]), overwrite=True)
        with patch.object(model, "HeldInputController", RecordingGate):
            result = model.rehearse_plan(self.path)
        release = next(t for t, keys in calls if not keys)
        self.assertAlmostEqual(release, .5475)
        self.assertEqual(result["status"], "arrived")
        self.assertAlmostEqual(result["samples"][10]["forwardSeconds"], .0475)

    def test_new_attack_while_healing_requires_an_observed_clear(self):
        result = model.rehearse_plan(self.path, scenario="recovered", attack_at=[.25, .4, 1.3])
        self.assertEqual(result["status"], "arrived")
        strikes = [a for a in result["simulatedActions"] if not a["planned"]]
        self.assertEqual([a["time"] for a in strikes], [.30, 1.30])
        # Both threats share one uninterrupted movement hold.
        self.assertEqual(result["resumes"], 2)  # includes later planned stop
        self.assertFalse(any(r["movement"] for r in result["samples"] if .25 <= r["time"] < 4.5))
