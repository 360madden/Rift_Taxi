"""Evaluate staged interactions independently of the encounter simulator."""
from dataclasses import replace
from unittest import TestCase

from rift_taxi.ia.credit import Binding
from rift_taxi.ia.intrepid import Board, Candidate, Cast, decide, verify_prop
from rift_taxi.ia.link import Kind


class TaskTests(TestCase):
    def setUp(self):
        self.key = Binding("player", "session", "test", 1, "Hammerknell Fortress", "q000000000000000A")
        self.boss = Board(self.key, "Murdantix", 1, "Kill Murdantix in the Great Hall")
        self.unit = Candidate(self.key, 1, 11, "Murdantix", Kind.KILL, (10, 5, 0), hostile=True)

    def test_spawn_hunt_does_not_infer_a_target_from_the_plural_or_the_boss(self):
        # Even current hostile candidates with the right tracker tooltip
        # cannot supply a missing association between unit and objective.
        board = Board(self.key, "Spawns of Murdantix", 1, "Kill Spawns of Murdantix 3/8", 3, 8)
        for name in ("Murdantix", "Spawns of Murdantix", "Spawn of Murdantix"):
            unit = replace(self.unit, name=name, tooltip=(board.title, board.label))
            self.assertIsNone(decide(board, (unit,)), name)
        self.assertEqual(decide(self.boss, (self.unit,)), self.unit)

    def test_bonfire_action_icon_cannot_supply_a_target(self):
        # Even a synthetic grant and two consistent matching hovers cannot
        # turn a tracker-only record into a verified selection mechanism.
        board = Board(self.key, "Bonfire of Forbidden Works", 1,
                      "Burn piles of books in the Halls of Knowledge 9/11", 9, 11, grant=True)
        for kind in (Kind.USE, Kind.TOOL, Kind.PROP, Kind.OPERATE, Kind.UNKNOWN):
            candidate = Candidate(self.key, 1, 2, "piles of books", kind, (2, 0, 0),
                                  hover=kind == Kind.PROP, tooltip=(board.title, board.label))
            self.assertIsNone(decide(board, (candidate,)), kind)
            self.assertFalse(verify_prop(board, candidate, candidate, (0, 0, 0), .1))

    def test_guarded_visit_nests_are_never_targeted_and_wave_names_stay_local(self):
        # The jumping task has no unit or prop mechanism in the optical link.
        board = Board(self.key, "Bug Stompers", 1,
                      "Crush all the Creep Eggs by jumping on the nests in the Mausoleum 4/20", 4, 20)
        for kind in Kind:
            c = replace(self.unit, kind=kind, name="Creep Egg Nest", hostile=False, hover=kind == Kind.PROP)
            self.assertIsNone(decide(board, (c,)))
        harbor = Board(self.key, "Abyssal Assault: Stoneborn Harbor", 1,
                       "Defend Stoneborn Harbor from the Planar Invaders", wave=(11,))
        caster = replace(self.unit, name="Abyssal Spellweaver", kind=Kind.DEFEND)
        self.assertIsNone(decide(harbor, (caster,)))
        member = replace(caster, name="Planar Invader")
        self.assertEqual(decide(harbor, (member,)), member)
        self.assertIsNone(decide(replace(harbor, wave=()), (member,)))

    def test_wrong_add_dead_player_stale_or_ambiguous_identity_cannot_be_engaged(self):
        for alt in (dict(name="Armored Murdantix"), dict(name="Murdantix Pup"), dict(hostile=False),
                    dict(alive=False), dict(slot=2), dict(player=True), dict(eligible=False),
                    dict(fresh=False), dict(point=(10, float("inf"), 0)), dict(token=0),
                    dict(binding=replace(self.key, occurrence=2)), dict(binding=replace(self.key, zone="town")),
                    dict(binding=replace(self.key, quest="q000000000000000B"))):
            other = replace(self.unit, **alt)
            self.assertIsNone(decide(self.boss, (other,)), alt)
        self.assertIsNone(decide(self.boss, (self.unit, replace(self.unit, name="Wrong"))))
        self.assertEqual(decide(self.boss, (self.unit,)), self.unit)
        self.assertIsNone(decide(replace(self.boss, passive=True), (self.unit,)))
        self.assertIsNone(decide(replace(self.boss, in_instance=False), (self.unit,)))
        for zone in ("town", "unknown", "Intrepid Chronicle: Hammerknell Fortress"):
            wrong = replace(self.key, zone=zone)
            self.assertIsNone(decide(replace(self.boss, binding=wrong), (replace(self.unit, binding=wrong),)))
        self.assertIsNone(decide(replace(self.boss, mode="standard"), (self.unit,)))
        self.assertIsNone(decide(replace(self.boss, done=2, total=2), (self.unit,)))
        self.assertIsNone(decide(replace(self.boss, done=0, total=0), (self.unit,)))

    def test_pair_reassigns_only_a_living_outstanding_name(self):
        board = Board(self.key, "Rune King Molinar", 1,
                      "Kill Rune King Molinar and Prince Dollin in the Throne of the Rune King")
        king = replace(self.unit, name="Rune King Molinar")
        prince = replace(self.unit, token=12, name="Prince Dollin")
        self.assertEqual(decide(replace(board, defeated=(king.name,)), (king, prince)), prince)
        self.assertIsNone(decide(replace(board, defeated=(king.name, prince.name)), (king, prince)))

    def test_accepted_history_line_does_not_authorize_finished_or_conflicting_tracker(self):
        board = Board(self.key, "Acidic Oozes", 1, "Kill Acidic Oozes 2/4", 2, 4)
        unit = replace(self.unit, name="Acidic Ooze")
        self.assertEqual(decide(board, (unit,)), unit)
        for alt in (dict(label="Kill Acidic Oozes 4/4"), dict(done=1), dict(total=6),
                    dict(label="Kill Acidic Oozes #/#", done=None, total=None),
                    dict(done=None, total=None), dict(in_instance=None)):
            self.assertIsNone(decide(replace(board, **alt), (unit,)), alt)

    def test_exact_observed_untargeted_explosive_barrels_not_unrelated_barrel(self):
        board = Board(self.key, "Dark Idolatry", 1, "Collect an Explosive Barrel")
        prop = Candidate(self.key, 1, 2, "Explosive Barrels", Kind.PROP, (2, 0, 0), hover=True)
        self.assertTrue(verify_prop(board, prop, prop, (0, 0, 0), .1))
        self.assertIsNone(decide(board, (replace(prop, name="Explosive Barrel Decoration"),)))
        self.assertIsNone(decide(replace(board, item="Explosive Barrel"), (prop,)))

    def test_defense_of_wardstone_requires_verified_wave_context(self):
        row = Board(self.key, "Abyssal Assault: The Halls of Ingenuity", 1,
                    "Defend the Halls of Ingenuity from the Planar Invaders")
        foe = replace(self.unit, name="Crocodilian Assailant", kind=Kind.DEFEND)
        self.assertIsNone(decide(row, (foe,)))
        self.assertEqual(decide(replace(row, wave=(foe.token,)), (foe,)), foe)
        self.assertIsNone(decide(replace(row, wave=(foe.token,)), (replace(foe, hostile=False),)))
        self.assertIsNone(decide(replace(row, wave=(foe.token,)), (replace(foe, name="Wardstone"),)))

    def test_warblade_needs_current_cultist_tooltip_including_progress(self):
        label = "Kill Abyssal Darktide Cultists 11/22"
        row = Board(self.key, "Abyssal Darktide Cultists", 1, label, 11, 22)
        blade = replace(self.unit, name="Darktide Warblade")
        self.assertIsNone(decide(row, (blade,)))
        checked = replace(blade, tooltip=(row.title, label))
        self.assertEqual(decide(row, (checked,)), checked)
        for change in (dict(fresh=False), dict(eligible=False), dict(hostile=False), dict(slot=2),
                       dict(tooltip=("Another quest", label)), dict(tooltip=(row.title, label[:-5] + "10/22")),
                       dict(tooltip=(row.title, "Kill Abyssal Darktide Minions 11/22"))):
            self.assertIsNone(decide(row, (replace(checked, **change),)))
        self.assertIsNone(decide(replace(row, label="Kill Abyssal Darktide Minions 11/22"), (checked,)))
        self.assertIsNone(decide(replace(row, done=12, label=label.replace("11", "12")), (checked,)))

    def test_contradictory_current_tooltip_disqualifies_even_an_exact_name(self):
        self.assertIsNone(decide(self.boss, (replace(self.unit, tooltip=("Defend", "Not this quest")),)))

    def test_two_compatible_untargeted_prop_readings_at_interaction_range(self):
        task = Board(self.key, "Barrel Bashers", 1,
                     "Smash open the Tainted Kegs of Hammerknell Ale in the Halls of Ingenuity")
        prop = Candidate(self.key, 1, 2, "Tainted Keg of Hammerknell Ale", Kind.PROP, (2, 0, 0), hover=True)
        self.assertTrue(verify_prop(task, prop, prop, (0, 0, 0), .1))
        self.assertFalse(verify_prop(task, None, prop, (0, 0, 0), .1))
        for delta in (.0, .4, float("nan")):
            self.assertFalse(verify_prop(task, prop, prop, (0, 0, 0), delta))
        for alt in (dict(hover=False), dict(hostile=True), dict(token=1), dict(name="Smash"),
                    dict(slot=2), dict(point=(3., 0, 0)), dict(binding=replace(self.key, occurrence=3))):
            self.assertFalse(verify_prop(task, prop, replace(prop, **alt), (0, 0, 0), .1))
        self.assertFalse(verify_prop(task, prop, prop, (2, 3.8, 0), .1))
        self.assertFalse(verify_prop(replace(task, passive=True), prop, prop, (0, 0, 0), .1))

    def test_supply_must_exist_before_use_or_delivery(self):
        title = "They Don't Make Them Like This Anymore!"
        label = "Recover Lost Weapons and deliver them to the Runeguard staging area in the Throne of the Rune King"
        row = Board(self.key, title, 1, label)
        weapon = Candidate(self.key, 1, 5, "Lost Weapon", Kind.COLLECT, (2, 0, 0))
        receiver = replace(weapon, token=6, name="Runeguard staging area", kind=Kind.DELIVER)
        self.assertEqual(decide(row, (receiver, weapon)), weapon)
        self.assertIsNone(decide(row, (receiver,)))
        self.assertEqual(decide(replace(row, item="Lost Weapon"), (receiver, weapon)), receiver)
        row = Board(self.key, "Dark Idolatry", 2, "Use Explosive Barrels to blowup Death Icons in the Mausoleum")
        icon = replace(weapon, slot=2, name="Death Icon", kind=Kind.USE)
        self.assertIsNone(decide(row, (icon,)))
        assigned = replace(row, grant=True)
        self.assertIsNone(decide(assigned, (icon,)))
        self.assertEqual(decide(replace(assigned, item="Explosive Barrel"), (icon,)), icon)
        self.assertIsNone(decide(replace(row, item="Explosive Barrel"), (icon,)))

    def test_only_loot_a_confirmed_matching_corpse_with_rights(self):
        board = Board(self.key, "Echolocation Mining", 1,
                      "Collect Deep Ore Samples from Enraged Quarry Embers in the Boundless Quarry")
        dead = replace(self.unit, name="Enraged Quarry Ember", alive=False, hostile=False, kind=Kind.LOOT)
        self.assertIsNone(decide(board, (dead,)))
        own = replace(dead, lootable=True)
        self.assertIsNone(decide(board, (own,)))
        self.assertEqual(decide(replace(board, corpse=own.token), (own,)), own)
        self.assertIsNone(decide(replace(board, corpse=12), (own,)))

    def test_interrupt_is_cast_specific_and_expires(self):
        target = replace(self.unit, name="Akylios")
        cast = Cast(self.key, target.token, "Devour", interruptible=True, remaining=2.)
        self.assertTrue(cast.urgent(target, distance=25., reach=35.))
        for alt in (dict(binding=replace(self.key, occurrence=2)), dict(token=9), dict(remaining=0),
                    dict(remaining=float("nan")), dict(interruptible=False), dict(name="Unconfirmed")):
            self.assertFalse(replace(cast, **alt).urgent(target, distance=25., reach=35.))
        self.assertFalse(cast.urgent(self.unit, distance=25., reach=35.))
        self.assertFalse(cast.urgent(target, distance=36., reach=35.))
