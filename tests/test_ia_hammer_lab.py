"""End-to-end practice includes real Guard/Pilot decisions and modeled server events."""
import json
from unittest import TestCase
from unittest.mock import patch

from test_console import invoke
from rift_taxi.ia import installation, launcher, trial
from rift_taxi.ia.hammerknell import CASES
from rift_taxi.ia.hammer_lab import Conditions, exercise, play_chain
from rift_taxi.ia.policy import Pilot


def case(name):
    return next(c for c in CASES if c.title == name)


class LabTests(TestCase):
    def setUp(self):
        for module, name in ((installation, "run_directory"), (installation, "addon_directory"),
                             (launcher, "new_session"), (trial, "read_current"), (trial, "execute")):
            trap = patch.object(module, name, side_effect=AssertionError(name))
            trap.start()
            self.addCleanup(trap.stop)

    def test_guarded_visit_box_keeps_barrels_separate_from_personal_supplies(self):
        box = case("You Don't Want to Know What's in the Box")
        counts = ((1, 1), (7, 15))
        # A group can have completed collection without us holding an item.
        missing = exercise(box, progress=counts)
        self.assertFalse(missing["gameEvent"])
        self.assertEqual(missing["personalActions"], 0)
        used = exercise(box, progress=counts, carried="Explosive Barrel")
        self.assertFalse(used["gameEvent"])
        self.assertEqual((used["interactions"], used["itemsHeld"]), (1, {}))
        repeat = exercise(box, progress=counts, carried="Explosive Barrel",
                          conditions=Conditions(resupply=True))
        self.assertTrue(repeat["gameEvent"])
        self.assertEqual((repeat["interactions"], repeat["propEffects"]), (15, 7))
        self.assertEqual(repeat["slotsFinished"], [2])
        for cfg in (Conditions(grant=False), Conditions(tooltip=False), Conditions(cast_cancelled=True)):
            self.assertFalse(exercise(box, conditions=cfg)["gameEvent"])
        with self.assertRaises(ValueError):
            exercise(box, carried="Explosive Barrel")
        with self.assertRaises(ValueError):
            exercise(box, carried="Explosive Barrel", progress=((1, 1), (15, 15)))

    def test_guarded_visit_quarry_harbor_and_corridor_use_their_own_evidence(self):
        # Require confirmation for the ore model even when progress is close.
        ore = case("More Than Mere Rocks")
        self.assertFalse(exercise(ore, conditions=Conditions(tooltip=False))["gameEvent"])
        self.assertEqual(exercise(ore, progress=((4, 5),))["propEffects"], 1)
        harbor = exercise(case("Abyssal Assault: Stoneborn Harbor"))
        self.assertEqual(harbor["defeated"], ["Planar Invader", "Planar Invader"])
        self.assertTrue(harbor["gameEvent"])
        for title, done in (("Some Disassembly Required", 9), ("Barrel Bashers", 3)):
            q = next(c for c in CASES if c.title == title and c.room == "Mason's Corridor")
            task = exercise(q, progress=((done, 11),))
            self.assertTrue(task["modelCompleted"])
            self.assertEqual(task["interactions"], 11-done)
            self.assertEqual(task["playerHits"], 0)
            self.assertFalse(exercise(q, conditions=Conditions(target=False))["gameEvent"])

    def test_guarded_visit_nests_require_a_supported_landing_and_a_later_event(self):
        # A jumping task must never be synthesized as a click, loot, cast,
        # targeting operation or hover interaction. No jump enters the link.
        q, counters = case("Bug Stompers"), ((4, 20),)
        run = exercise(q, progress=counters)
        self.assertTrue(run["gameEvent"])
        self.assertEqual((run["landings"], run["personalActions"]), (16, 16))
        self.assertEqual((run["casts"], run["selections"], run["interactions"], run["playerHits"]),
                         (0, 0, 0, 0))
        for cfg in (Conditions(target=False), Conditions(support=False), Conditions(landing=False),
                    Conditions(clearance=False), Conditions(passive=True)):
            stopped = exercise(q, conditions=cfg, progress=counters)
            self.assertFalse(stopped["gameEvent"])
            self.assertEqual(stopped["landings"], 0)
        absent = exercise(q, conditions=Conditions(quest_event=False), progress=((19, 20),))
        self.assertEqual(absent["landings"], 1)
        self.assertFalse(absent["gameEvent"])
        shared = exercise(q, conditions=Conditions(shared=True, passive=True), progress=counters)
        self.assertTrue(shared["gameEvent"])
        self.assertEqual((shared["landings"], shared["personalActions"]), (0, 0))

    def test_guarded_visit_group_event_can_preempt_a_jump_but_never_give_a_personal_landing(self):
        q = case("Bug Stompers")
        base = exercise(q, progress=((19, 20),))
        first = next(row["seconds"] for row in base["timeline"] if "Began a jump" in row["event"])
        takeoff = round(first*10)
        for tick in (takeoff, takeoff+1, takeoff+4, takeoff+8):
            with self.subTest(tick=tick):
                result = exercise(q, conditions=Conditions(shared=True, shared_tick=tick), progress=((19, 20),))
                self.assertTrue(result["gameEvent"])
                self.assertEqual((result["landings"], result["personalActions"], result["slotsFinished"]),
                                 (0, 0, []))
        later = exercise(q, conditions=Conditions(shared=True, shared_tick=takeoff+9), progress=((19, 20),))
        self.assertTrue(later["gameEvent"])
        self.assertEqual((later["landings"], later["personalActions"]), (1, 1))

    def test_real_controller_both_styles_finish_every_observed_variant_offline(self):
        for style in ("ranged", "melee"):
            for q in CASES:
                with self.subTest(style=style, title=q.title, room=q.room):
                    run = exercise(q, style)
                    self.assertTrue(run["modelCompleted"], run["reason"])
                    self.assertTrue(run["gameEvent"])
                    self.assertFalse(run["gameInputSent"])
                    self.assertGreater(run["personalActions"], 0)
                    self.assertEqual(run["slotsFinished"], list(range(1, len(q.lines)+1)))
                    self.assertLess(run["seconds"], 150)
                    self.assertEqual(run["itemsHeld"], {})
                    self.assertEqual(run["contacts"], 0)

    def test_late_egg_offer_and_two_slot_umbral_offer_only_do_remaining_work(self):
        eggs = exercise(case("An End to the Pain"), progress=((6, 8),))
        self.assertTrue(eggs["gameEvent"])
        self.assertEqual(eggs["interactions"], 2)
        self.assertEqual(eggs["defeated"], [])
        brood = exercise(case("Painstalker Broodmother"))
        self.assertTrue(brood["gameEvent"])
        self.assertEqual(brood["defeated"], ["Painstalker Broodmother"])
        umbrals = exercise(case("Runeburst Umbrals"), progress=((9, 9), (1, 2)))
        self.assertEqual(umbrals["alreadyDone"], [1])
        self.assertEqual(umbrals["defeated"], ["Deepstruck Umbral"])
        self.assertTrue(umbrals["gameEvent"])

    def test_library_spines_at_five_of_eight_require_three_fresh_interactions(self):
        library = [c for c in CASES if c.title == "Unholy Growths" and c.room == "Library of the Runemasters"]
        self.assertEqual(len(library), 1)
        finished = exercise(library[0], progress=((5, 8),))
        self.assertEqual(finished["interactions"], 3)
        self.assertTrue(finished["gameEvent"])
        self.assertEqual(finished["defeated"], [])
        spent = exercise(library[0], conditions=Conditions(tooltip=False), progress=((5, 8),))
        self.assertFalse(spent["gameEvent"])
        self.assertEqual(spent["interactions"], 0)

    def test_murdantix_reaches_correct_floor_moves_around_hazard_and_engages(self):
        for style in ("ranged", "melee"):
            result = exercise(case("Murdantix"), style)
            self.assertTrue(result["modelCompleted"], result["reason"])
            self.assertEqual(result["defeated"], ["Murdantix"])
            self.assertGreater(result["travel"], 75)
            self.assertGreaterEqual(result["objectiveHits"], 3)
            self.assertGreaterEqual(result["heals"], 1)
            self.assertGreaterEqual(result["replans"], 1)
            self.assertAlmostEqual(result["heightChange"], -11.75, places=1)
            self.assertTrue(all(n <= (25 if style == "ranged" else 4) for n in result["hitDistances"]))
            if style == "ranged":
                self.assertTrue(all(n > 8 for n in result["hitDistances"]))
            self.assertLess(result["lastHit"], result["seconds"])
            self.assertTrue(result["gateWait"] > 0)

    def test_missing_ramp_span_stops_even_when_both_landings_and_the_door_are_good(self):
        # Full health, a supported player, an openable gate and an
        # unobstructed line do not supply the missing middle of the ramp.
        q = case("Murdantix")
        cfg = Conditions(stair_gap=True)
        run = exercise(q, conditions=cfg)
        self.assertFalse(run["gameEvent"])
        self.assertEqual((run["contacts"], run["objectiveHits"], run["heightChange"]), (0, 0, 0))
        self.assertIn("approach", run["reason"])
        self.assertFalse(run["gameInputSent"])
        # A separate replay has the intact floor again.
        self.assertTrue(exercise(q)["modelCompleted"])

    def test_independent_room_sweep_checks_the_front_of_the_body_at_a_drop(self):
        from rift_taxi.ia.guard import Stop
        from rift_taxi.ia.hammer_room import Entrance
        from rift_taxi.ia.navigation import Move

        # Bypass the graph. A half-metre approach leaves the centre on
        # the deck at x=43.6 but the front crosses the lip at x=44.
        # The longer step starts on one side and lands on the other.
        for start, duration in ((43.1, .5/6), (43.9, .4)):
            with self.subTest(start=start):
                room = Entrance(long=True, reach=4., stair_gap=True)
                room.open, room.heading = True, 0.
                room.feet = (start, 20.-11.75*(start-30.)/30., 0.)
                with self.assertRaises(Stop):
                    room.move(Move("W", duration, "test"), duration)
                self.assertEqual((room.contacts, room.travel, room.feet[0]), (1, 0., start))

    def test_side_of_ramp_matters_even_if_the_step_ends_on_the_landing(self):
        from rift_taxi.ia.guard import Stop
        from rift_taxi.ia.hammer_room import Entrance
        from rift_taxi.ia.navigation import Move

        # End beyond x=60 on a broad landing. The diagonal step crossed
        # the right edge z=2 while the narrow section still mattered.
        for sign in (-1, 1):
            with self.subTest(side=sign):
                room = Entrance(long=True, reach=4.)
                room.open, room.heading = True, sign*.8
                room.feet = (59., 20.-11.75*29./30., sign*1.2)
                with self.assertRaises(Stop):
                    room.move(Move("W", .35, "test"), .35)
                self.assertEqual((room.contacts, room.travel), (1, 0.))

    def test_routes_only_on_supported_floor_and_searches_all_provided_areas(self):
        from rift_taxi.ia.approach import SearchArea
        high = SearchArea((97.3, 20., 0.), 20.)
        near = SearchArea((0., 20., 0.), 15.)
        good = SearchArea((97.3, 8.25, 0.), 20.)
        q = case("Murdantix")
        for circles in ((high, near, good), (good, near, high)):
            row = exercise(q, areas=circles)
            self.assertTrue(row["gameEvent"])
            self.assertIn("Murdantix", row["defeated"])
        for circles in ((high, near), (high,), ()):
            row = exercise(q, areas=circles)
            self.assertFalse(row["gameEvent"])
            self.assertEqual((row["contacts"], row["playerHits"]), (0, 0))
            self.assertEqual(row["travel"], 0)

    def test_an_opening_door_is_not_a_passage_an_empty_room_is_not_a_kill(self):
        for setup, reason in ((Conditions(gate=False), "door"), (Conditions(target=False), "candidate"),
                              (Conditions(support=False), "approach"), (Conditions(death=True), "health"),
                              (Conditions(warning=True), "warning"), (Conditions(removed=True), "removed"),
                              (Conditions(replace=True), "changed"), (Conditions(stale=True), "stale")):
            result = exercise(case("Murdantix"), conditions=setup)
            self.assertFalse(result["modelCompleted"])
            self.assertIn(reason, result["reason"].lower())
            self.assertFalse(result["gameEvent"])
            self.assertEqual(result["objectiveHits"], 0)
            self.assertEqual(result["contacts"], 0)
        without = exercise(case("Murdantix"), conditions=Conditions(quest_event=False))
        self.assertEqual(without["defeated"], ["Murdantix"])
        self.assertFalse(without["modelCompleted"])

    def test_actions_depend_on_pilot_and_cannot_be_replaced_with_a_checklist(self):
        with patch.object(Pilot, "choose", return_value=None):
            stalled = exercise(case("Murdantix"))
        self.assertFalse(stalled["modelCompleted"])
        self.assertEqual((stalled["travel"], stalled["objectiveHits"]), (0, 0))

    def test_pair_garau_devour_cast_and_timed_prop(self):
        pair = exercise(case("Rune King Molinar"), conditions=Conditions(reverse_pair=True))
        self.assertEqual(pair["defeated"], ["Prince Dollin", "Rune King Molinar"])
        garau = exercise(case("Inquisitor Garau"))["defeated"]
        self.assertEqual(list(dict.fromkeys(garau)), ["Infused Crawler", "Awakened Construct", "Inquisitor Garau"])
        sea = exercise(case("Akylios"))
        self.assertEqual(sea["interrupts"], ["Devour"])
        self.assertEqual(sea["defeated"], ["Akylios"])
        prop = exercise(case("Barrel Bashers"))
        self.assertEqual(prop["selections"], 0)
        self.assertGreater(prop["propEffects"], 0)
        for task, cond in (("Barrel Bashers", Conditions(tooltip=False)),
                           ("Echolocation Mining", Conditions(loot=False)),
                           ("Dark Idolatry", Conditions(grant=False)),
                           ("They Don't Make Them Like This Anymore!", Conditions(delivery=False))):
            self.assertFalse(exercise(case(task), conditions=cond)["modelCompleted"], task)

    def test_passive_zero_input_is_eligible_for_credit_with_separate_terminal_receipt(self):
        cases = (case("Lost Treasures of Hammerknell"), case("Murdantix"), case("Akylios"))
        passive = Conditions(passive=True, shared=True)
        run = play_chain(cases, conditions=passive)
        self.assertTrue(run["modelCompleted"])
        self.assertEqual((run["travel"], run["selections"], run["casts"], run["interactions"]), (0, 0, 0, 0))
        book = run["credit"]
        self.assertTrue(book["chainCredited"])
        self.assertEqual((book["questsCompleted"], book["questsCredited"], book["personalActions"]), (3, 3, 0))
        self.assertGreater(book["xpGained"], 0)
        self.assertEqual(book["xpAttributed"], book["xpGained"])
        self.assertEqual(book["questXPAttributed"]+book["chainXP"], book["xpGained"])
        no_bonus = play_chain(cases, conditions=passive, chain_receipt="unknown")
        self.assertFalse(no_bonus["modelCompleted"])
        self.assertEqual(no_bonus["credit"]["questsCredited"], 3)
        self.assertTrue(no_bonus["credit"]["chainCompleted"])
        self.assertEqual(no_bonus["credit"]["chainCredit"], "unknown")
        self.assertIsNone(no_bonus["credit"]["chainXP"])
        loss = Conditions(passive=True, shared=True, denial=True)
        denied = play_chain(cases, conditions=loss, chain_receipt="denied")
        self.assertEqual(denied["credit"]["questsDenied"], 3)
        self.assertTrue(denied["credit"]["chainCompleted"])
        self.assertFalse(denied["modelCompleted"])
        self.assertEqual(denied["credit"]["xpGained"], 0)
        self.assertEqual(denied["credit"]["chainCredit"], "denied")
        missing = play_chain(cases, conditions=loss, chain_receipt="unknown")
        self.assertEqual(missing["credit"]["chainCredit"], "unknown")
        self.assertTrue(missing["credit"]["chainCompleted"])
        independent = play_chain(cases, conditions=loss, chain_receipt="confirmed")
        self.assertTrue(independent["credit"]["chainCredited"])
        self.assertEqual(independent["credit"]["questsCredited"], 0)
        self.assertEqual(independent["credit"]["xpGained"], 7)
        self.assertFalse(play_chain(cases, conditions=passive, terminal=False)["credit"]["chainCompleted"])
        self.assertFalse(exercise(cases[1], conditions=Conditions(passive=True))["gameEvent"])

    def test_group_finishes_during_approach_without_issuing_late_actions(self):
        result = exercise(case("Murdantix"), conditions=Conditions(shared=True))
        self.assertTrue(result["gameEvent"])
        self.assertFalse(result["defeated"])
        self.assertGreater(result["travel"], 0)
        self.assertEqual(result["personalActions"], 0)
        self.assertEqual(result["selections"], 0)

    def test_mixed_paid_partial_and_unresolved_quests_keep_separate_outcomes(self):
        normal = Conditions()
        group = Conditions(shared=True, passive=True)
        denied = Conditions(shared=True, passive=True, denial=True)
        cases = (case("Tome Raider"), case("Murdantix"), case("Tomb Scavengers"), case("Sicaron"))
        chain = play_chain(cases, conditions=(group, normal, denied, Conditions(receipt=False)))
        self.assertTrue(chain["modelCompleted"])
        credit = chain["credit"]
        self.assertEqual([row["credit"] for row in credit["events"]],
                         ["confirmed", "confirmed", "denied", "unknown"])
        self.assertEqual((credit["questsCompleted"], credit["questsCredited"], credit["questsDenied"]),
                         (4, 2, 1))
        self.assertEqual(credit["xpGained"], 27)
        self.assertIsNone(credit["terminalQuestXP"])
        self.assertTrue(credit["chainCredited"])
        self.assertEqual([r["arrivalVerified"] for r in chain["outcomes"]], [True]*4)
        self.assertEqual([r["completedBefore"] for r in chain["outcomes"]], [0, 1, 2, 3])
        with self.assertRaises(ValueError):
            play_chain(cases, conditions=(normal, group))

    def test_bad_next_arrival_or_death_preserves_prior_receipt_without_starting_next_stage(self):
        cases = (case("Lost Treasures of Hammerknell"), case("Murdantix"), case("Sicaron"))
        for bad in (Conditions(wrong_zone=True), Conditions(disconnected=True),
                    Conditions(arrival_changed=True), Conditions(death=True), Conditions(removed=True)):
            run = play_chain(cases, conditions=(Conditions(), bad, Conditions()))
            self.assertFalse(run["modelCompleted"])
            self.assertEqual(len(run["outcomes"]), 2)
            self.assertEqual(run["outcomes"][1]["personalActions"], 0)
            self.assertFalse(run["credit"]["chainCompleted"])
            self.assertEqual(run["credit"]["questsCredited"], 1)
            self.assertEqual(run["credit"]["xpGained"], 10)
            if bad.wrong_zone or bad.disconnected or bad.arrival_changed:
                self.assertFalse(run["outcomes"][1]["arrivalVerified"])
                self.assertEqual(run["outcomes"][1]["travel"], 0)
            if bad.death:
                self.assertIn("Graveyard", run["reason"])
            self.assertFalse(run["gameInputSent"])

    def test_mid_quest_admission_skips_full_slots_without_personal_credit(self):
        dwarves = case("Cursed Dwarves of Hammerknell")
        observed = exercise(dwarves, progress=((6, 6), None))
        self.assertTrue(observed["gameEvent"])
        self.assertEqual(observed["alreadyDone"], [1])
        self.assertEqual(observed["slotsFinished"], [2])
        self.assertEqual(set(observed["defeated"]), {"Corrupted Hammerlord"})
        tomb = exercise(case("Tomb Scavengers"), progress=((16, 16), (3, 4)))
        self.assertEqual(tomb["defeated"], ["Crypt Overseer"])
        partial = exercise(case("Fleshknit Abominations"), progress=((14, 16), (3, 4)))
        self.assertEqual(partial["defeated"], ["Fleshknit Abomination"]*2+["Hulking Abomination"])
        reverse = exercise(dwarves, progress=((5, 6), (1, 1)))
        self.assertEqual(reverse["defeated"], ["Cursed Dwarf of Hammerknell"])
        self.assertEqual(reverse["alreadyDone"], [2])
        self.assertTrue(reverse["gameEvent"])

    def test_full_counters_on_arrival_cannot_trigger_a_quest_event(self):
        setup = ((40, 40),)
        for group in (False, True):
            result = exercise(case("Tome Raider"), progress=setup, conditions=Conditions(shared=group))
            self.assertEqual((result["travel"], result["personalActions"]), (0, 0))
            self.assertEqual(result["gameEvent"], group)
            self.assertEqual(result["alreadyDone"], [1])
            self.assertEqual(result["slotsFinished"], [])
        row = exercise(case("Tome Raider"), progress=((32, 40),))
        self.assertTrue(row["gameEvent"])
        self.assertEqual(row["propEffects"], 8)

    def test_rejects_invalid_or_speculative_counts_and_stale_inventory(self):
        for bad in (((1, 0),), ((-1, 3),), ((1, 1), None), ((0, True),),
                    ((1.0, 2),), ((3, 2),), ((0, 65535),), ("0/1",)):
            with self.assertRaises(ValueError):
                exercise(case("Tome Raider"), progress=bad)
        for title in ("Rune King Molinar", "Murdantix", "Abyssal Assault: The Halls of Ingenuity"):
            with self.assertRaises(ValueError):
                exercise(case(title), progress=((1, 2),))
        # Group completion of a supply line does not mean we carry the supply.
        row = exercise(case("Dark Idolatry"), progress=((1, 1), (1, 6)))
        self.assertFalse(row["gameEvent"])
        self.assertEqual((row["interactions"], row["itemsHeld"]), (0, {}))
        self.assertIn("item", row["reason"])

    def test_shared_event_preempts_an_in_flight_prop_effect(self):
        task = case("Tome Raider")
        normal = exercise(task)
        confirm = next(p["seconds"] for p in normal["timeline"] if "Confirmed the world prop" in p["event"])
        shared = exercise(task, conditions=Conditions(shared=True, shared_tick=round(confirm*10)))
        self.assertTrue(shared["gameEvent"])
        self.assertEqual(shared["interactions"], 0)
        self.assertLess(shared["seconds"], normal["seconds"])

    def test_more_icons_require_another_verified_supply_or_reusable_tool(self):
        task = case("Dark Idolatry")
        # The tracker can check off the group's collection while the
        # character still needs to verify a supply of their own.
        counts = ((1, 1), (8, 11))
        for replenish, uses, barrels, ok in ((False, 1, 0, False), (True, 3, 2, True)):
            row = exercise(task, progress=counts, carried="Explosive Barrel",
                           conditions=Conditions(resupply=replenish))
            self.assertEqual(row["gameEvent"], ok)
            self.assertEqual(row["propEffects"], barrels)
            self.assertEqual(row["interactions"], uses+barrels)
            self.assertEqual(row["alreadyDone"], [1])
            self.assertEqual(row["slotsFinished"], [2] if ok else [])
        # Resupply requires the same evidence as the original acquisition.
        row = exercise(task, progress=counts, conditions=Conditions(resupply=True, tooltip=False))
        self.assertFalse(row["gameEvent"])
        self.assertEqual(row["interactions"], 0)
        with self.assertRaises(ValueError):
            exercise(task, progress=counts, carried="Lost Weapon")
        with self.assertRaises(ValueError):
            exercise(case("Murdantix"), carried="Explosive Barrel")

    def test_defense_banner_does_not_terminate_the_active_assignment(self):
        row = exercise(case("Abyssal Assault: The Halls of Ingenuity"))
        self.assertGreater(row["lastHit"], row["waveBannerAt"])
        self.assertEqual(row["defeated"], ["Crocodilian Assailant", "Abyssal Spellblade", "Abyssal Spellweaver"])
        self.assertEqual(row["objectiveHits"], 0)
        self.assertTrue(row["gameEvent"])

    def test_interrupted_cast_or_unconfirmed_prop_never_grants_supply(self):
        row = exercise(case("Dark Idolatry"), conditions=Conditions(cast_cancelled=True))
        self.assertEqual(row["propEffects"], 0)
        self.assertEqual(row["itemsHeld"], {})
        self.assertFalse(row["gameEvent"])
        self.assertEqual(row["slotsFinished"], [])
        row = exercise(case("Akylios"), conditions=Conditions(interrupt=False))
        self.assertFalse(row["gameEvent"])
        self.assertIn("Devour", row["reason"])

    def test_cli_exposes_simulations_without_any_live_option(self):
        for mode in ("hammerknell", "murdantix", "hammerknell-group", "hammerknell-chain"):
            code, out, err = invoke("ia", "practice", "--scenario", mode, "--json")
            self.assertEqual((code, err), (0, ""), out[:300])
            result = json.loads(out)
            self.assertEqual(result["schema"], "taxi.practice/1")
            self.assertEqual(result["classification"], "SYNTHETIC_MODEL_ONLY")
            self.assertFalse(result["gameInputSent"])
            self.assertTrue(result["modelCompleted"])
            if mode == "hammerknell":
                self.assertEqual(result["casesCompleted"], len(CASES))
            if mode in ("hammerknell-group", "hammerknell-chain"):
                self.assertTrue(result["credit"]["chainCredited"])
                self.assertEqual(result["credit"]["questsCredited"], 5)
                self.assertEqual(result["personalActions"] > 0, mode == "hammerknell-chain")
            code, out, err = invoke("ia", "practice", "--scenario", mode, width=54)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("No game input", out)
            self.assertIn("Murdantix", out)
            self.assertNotIn(" units", out)
            if mode == "murdantix":
                self.assertIn("stairs", out)
                self.assertIn("door", out)
                self.assertIn("hazard", out)
            self.assertLessEqual(max(map(len, out.splitlines())), 54)
