"""Exercise the offline Hammerknell resolver against independent field cases."""
from unittest import TestCase

from rift_taxi.ia import hammerknell as hk
from rift_taxi.ia.link import Kind


class AssignmentTests(TestCase):
    def test_spawns_of_murdantix_counted_hunt_is_separate_from_the_boss(self):
        # The town journal captured slot 1 up to 7/8 before completion.
        # Its plural instruction gave neither the unit name nor a room.
        title = "Spawns of Murdantix"
        task = "Kill Spawns of Murdantix"
        for suffix in ("", " 0/8", " 3/8", " 7/8", " #/#", " 1/5"):
            with self.subTest(suffix=suffix):
                line = hk.resolve(title, 1, task+suffix)
                self.assertIsNotNone(line)
                self.assertEqual((line.instruction, line.kind, line.boss), (task, Kind.KILL, False))
                self.assertEqual((line.names, line.room), ((), ""))
        self.assertNotIn(title, {case.title for case in hk.CASES})
        self.assertIsNone(hk.resolve(title, 2, task))
        self.assertIsNone(hk.resolve(title, 1, task+" 9/8"))
        self.assertIsNone(hk.resolve(title, 1, "Kill Spawn of Murdantix 1/8"))
        boss = "Kill Murdantix in the Great Hall"
        self.assertIsNone(hk.resolve(title, 1, boss))
        self.assertIsNone(hk.resolve("Murdantix", 1, task+" 1/8"))
        self.assertTrue(hk.resolve("Murdantix", 1, boss).boss)

    def test_bonfire_is_recognized_for_journals_only(self):
        # In town the counter first showed zero, then caught up to the
        # group. The instruction identifies a room, with no verified target.
        title = "Bonfire of Forbidden Works"
        task = "Burn piles of books in the Halls of Knowledge"
        for suffix in ("", " 0/11", " 8/11", " 9/11", " 10/11", " #/#", " 2/6"):
            with self.subTest(suffix=suffix):
                line = hk.resolve(title, 1, task+suffix)
                self.assertIsNotNone(line)
                self.assertEqual((line.instruction, line.room), (task, "Halls of Knowledge"))
                self.assertEqual((line.kind, line.names, line.item), (Kind.UNKNOWN, (), ""))
        self.assertNotIn(title, {case.title for case in hk.CASES})
        self.assertIsNone(hk.resolve(title, 2, task))
        self.assertIsNone(hk.resolve(title, 1, task+" 12/11"))
        other_room = task.replace("Halls of Knowledge", "Library of the Runemasters")
        self.assertIsNone(hk.resolve(title, 1, other_room))
        # A subsequent hunt reused the room. A shared room never joins
        # these two titles or authorizes the next assignment.
        hunt = "Defeat the Burning Cognizance in the Halls of Knowledge"
        self.assertIsNone(hk.resolve(title, 1, hunt))
        self.assertIsNone(hk.resolve("Burning Cognizance", 1, task))
        self.assertTrue(hk.resolve("Burning Cognizance", 1, hunt).boss)

    def test_guarded_visit_labels_match_only_their_room_role_and_slot(self):
        # Independent tracker lines. A similarly named boss, duplicate
        # room, checked first step or unseen use step must stay distinct.
        cases = (
            ("Vladmal Prime", 1,
             "Defeat Vladmal Prime in the Boundless Quarry",
             "Boundless Quarry", Kind.KILL, "Vladmal Prime", True),
            ("Burning Cognizance", 1,
             "Defeat the Burning Cognizance in the Halls of Knowledge",
             "Halls of Knowledge", Kind.KILL, "Burning Cognizance", True),
            ("Ebon Runewings", 1,
             "Kill Ebon Runewings",
             "", Kind.KILL, "Ebon Runewing", False),
            ("More Than Mere Rocks", 1,
             "Recover Rich Ore in the Boundless Quarry",
             "Boundless Quarry", Kind.PROP, "Rich Ore", False),
            ("Barrel Bashers", 1,
             "Smash open the Tainted Kegs of Hammerknell Ale in the Mason's Corridor",
             "Mason's Corridor", Kind.PROP, "Tainted Keg of Hammerknell Ale", False),
            ("Some Disassembly Required", 1,
             "Sabotage deactivated Golems in the Mason's Corridor",
             "Mason's Corridor", Kind.OPERATE, "Deactivated Golem", False),
            ("Abyssal Assault: Stoneborn Harbor", 1,
             "Defend Stoneborn Harbor from the Planar Invaders",
             "Stoneborn Harbor", Kind.DEFEND, "Planar Invader", False),
            ("Onslaught of Death: The Library of the Runemasters", 1,
             "Defend the Library of the Runemasters from the Planar Invaders",
             "Library of the Runemasters", Kind.DEFEND, "Planar Invader", False),
            ("You Don't Want to Know What's in the Box", 1,
             "Collect an Explosive Barrel",
             "Stoneborn Harbor", Kind.COLLECT, "Explosive Barrel", False),
            ("You Don't Want to Know What's in the Box", 2,
             "Use Explosive Barrels to blowup otherworldly supply crates in the Stoneborn Harbor",
             "Stoneborn Harbor", Kind.USE, "Otherworldly Supply Crate", False),
            ("Corrupted Rune Vessels", 1,
             "Smash Corrupted Rune Vessels in the Throne of the Rune King 13/15",
             "Throne of the Rune King", Kind.PROP, "Corrupted Rune Vessel", False),
            ("Bug Stompers", 1,
             "Crush all the Creep Eggs by jumping on the nests in the Mausoleum",
             "Mausoleum", Kind.TRAVEL, "Creep Egg Nest", False),
        )
        for title, slot, label, room, kind, name, boss in cases:
            with self.subTest(title=title, slot=slot):
                line = hk.resolve(title, slot, label)
                self.assertIsNotNone(line)
                self.assertEqual((line.room, line.kind, line.names, line.boss),
                                 (room, kind, (name,), boss))
                self.assertIsNone(hk.resolve(title, 3-slot, label))
                self.assertIsNone(hk.resolve(title, slot, label+" elsewhere"))
        self.assertIsNone(hk.resolve("Vladmal Prime", 1, "Kill Valeri Prime in the Great Hall"))
        self.assertIsNone(hk.resolve("Abyssal Assault: Stoneborn Harbor", 1,
                                     "Defend the Stoneborn Harbor from the Planar Invaders"))
        self.assertIsNone(hk.resolve("Some Disassembly Required", 1,
                                     "Sabotage deactivated Golems in the Mausoleum"))

    def test_same_spines_in_two_rooms_keep_separate_search_areas(self):
        title = "Unholy Growths"
        for room in ("Library of the Runemasters", "Halls of Shaping"):
            for counter in ("0/8", "5/8", "#/#"):
                task = f"Destroy Death Spines in the {room} {counter}"
                line = hk.resolve(title, 1, task)
                self.assertIsNotNone(line, task)
                self.assertEqual((line.room, line.kind, line.names), (room, Kind.PROP, ("Death Spine",)))
                self.assertIsNone(hk.resolve(title, 2, task))
        # The player can arrive in this corridor before the Library door opens.
        self.assertIsNone(hk.resolve(title, 1, "Destroy Death Spines in the Halls of Knowledge 0/8"))

    def test_egg_and_broodmother_in_one_room_are_different_objectives(self):
        eggs = hk.resolve("An End to the Pain", 1,
                          "Destroy Painstalker Drake eggs in the Halls of Knowledge 6/8")
        hunt = hk.resolve("Painstalker Broodmother", 1,
                          "Kill the Painstalker Broodmother in the Halls of Knowledge")
        self.assertIsNotNone(eggs)
        self.assertIsNotNone(hunt)
        self.assertEqual((eggs.room, eggs.kind, eggs.names),
                         ("Halls of Knowledge", Kind.PROP, ("Painstalker Drake Egg",)))
        self.assertEqual((hunt.room, hunt.kind, hunt.names),
                         (eggs.room, Kind.KILL, ("Painstalker Broodmother",)))
        self.assertIsNone(hk.resolve("An End to the Pain", 1, hunt.instruction))
        self.assertIsNone(hk.resolve("Painstalker Broodmother", 1, eggs.instruction))

    def test_umbral_quest_names_alone_would_select_the_wrong_tracker_slot(self):
        first = hk.resolve("Runeburst Umbrals", 1, "Kill Runeburst Umbrals 1/9")
        second = hk.resolve("Runeburst Umbrals", 2, "Kill Deepstruck Umbrals 0/2")
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual(first.names, ("Runeburst Umbral",))
        self.assertEqual(second.names, ("Deepstruck Umbral",))
        self.assertEqual(second, hk.resolve("Deepstruck Umbrals", 1, "Kill Deepstruck Umbrals"))
        self.assertIsNone(hk.resolve("Runeburst Umbrals", 1, second.instruction))
        self.assertIsNone(hk.resolve("Deepstruck Umbrals", 2, second.instruction))
        self.assertIsNone(hk.resolve("Runeburst Shades", 2, second.instruction))

    def test_two_molinar_targets_and_two_different_primes(self):
        king = hk.resolve("Rune King Molinar", 1,
                          "Kill Rune King Molinar and Prince Dollin in the Throne of the Rune King")
        self.assertEqual(king.names, ("Rune King Molinar", "Prince Dollin"))
        self.assertEqual(king.room, "Throne of the Rune King")
        self.assertEqual(king.kind, Kind.KILL)
        valeri = hk.resolve("Valeri Prime", 1, "Kill Valeri Prime in the Great Hall")
        self.assertEqual(valeri.names, ("Valeri Prime",))
        self.assertIsNone(hk.resolve("Valeri Prime", 1, "Kill Vladmal Prime in the Great Hall"))
        self.assertEqual(hk.resolve("Akylios", 1, "Defeat Akylios in the Stoneborn Harbor").names,
                         ("Akylios",))

    def test_name_alone_and_whole_quest_progress_are_insufficient(self):
        for slot, task in ((0, "Kill Murdantix in the Great Hall"), (True, "Kill Murdantix in the Great Hall"),
                           (2, "Kill Murdantix in the Great Hall"), (1, "Kill Murdantix in the Harbor"),
                           (1, "Kill Murdantix in the Great Hall and wait"), (1, "Kill Armored Murdantix"),
                           (1, ""), (1, None)):
            self.assertIsNone(hk.resolve("Murdantix", slot, task), task)
        self.assertIsNone(hk.resolve("Unknown", 1, "Kill Murdantix in the Great Hall"))
        self.assertEqual(hk.resolve("Murdantix", 1, "Kill Murdantix in the Great Hall").names, ("Murdantix",))

    def test_garau_requires_distinct_slots_not_three_boss_attacks(self):
        lines = ("Kill the Infused Crawlers in the Construct Foundry 2/7",
                 "Kill the Awakened Constructs #/#", "Kill Inquisitor Garau")
        self.assertEqual([hk.resolve("Inquisitor Garau", i, line).names for i, line in enumerate(lines, 1)],
                         [("Infused Crawler",), ("Awakened Construct",), ("Inquisitor Garau",)])
        self.assertIsNone(hk.resolve("Inquisitor Garau", 1, lines[-1]))

    def test_incomplete_history_and_different_venues(self):
        for room in ("Great Hall", "Throne of the Rune King"):
            for count in ("", " #/#", " 0/1", " 3/10", " 15/15"):
                task = hk.resolve("Lost Treasures of Hammerknell", 1, "Collect Lost Treasure in the "+room+count)
                self.assertEqual((task.names, task.room), (("Lost Treasure",), room))
        for count in (" -2/9", " 0/0", " 15/1", " 2/3 4/5", " 0/9 in the Great Hall"):
            self.assertIsNone(hk.resolve("Corrupted Rune Vessels", 1,
                                        "Smash Corrupted Rune Vessels in the Mason's Corridor"+count))
        self.assertEqual(hk.resolve("Revoking the Abyssal Claim", 1,
                                    "Destroy the Abyssal Totems defiling the Stoneborn Harbor").names,
                         ("Abyssal Totem",))

    def test_do_not_drop_the_second_line_or_use_a_carried_item_before_pickup(self):
        step = hk.resolve("Dark Idolatry", 2, "Use Explosive Barrels to blowup Death Icons in the Mausoleum 1/8")
        self.assertEqual((step.kind, step.names, step.item), (Kind.USE, ("Death Icon",), "Explosive Barrel"))
        self.assertEqual(hk.resolve("Risen Minions of Death in Hammerknell", 2, "Kill Runebone Commanders").names,
                         ("Runebone Commander",))
        self.assertEqual(hk.resolve("Corpse Harvester", 2, "Kill Bone Weavers").names, ("Bone Weaver",))

    def test_same_subject_can_be_first_or_second(self):
        task = "Kill Runevoid Tormentors 2/8"
        self.assertEqual(hk.resolve("Runevoid Tormentors", 1, task),
                         hk.resolve("Runevoid Constructs", 2, task))
        self.assertIsNone(hk.resolve("Runevoid Constructs", 1, task))

    def test_catalog_distinguishes_rooms_and_complete_slots(self):
        self.assertGreaterEqual(len({case.title for case in hk.CASES}), 49)
        self.assertEqual(len(hk.CASES), len({(c.title, c.room, c.lines[0].instruction) for c in hk.CASES}))
        for case in hk.CASES:
            with self.subTest(case=case.title, room=case.room):
                self.assertTrue(case.lines)
                for i, line in enumerate(case.lines, 1):
                    self.assertEqual(hk.resolve(case.title, i, line.instruction), line)
                    self.assertTrue(line.names)
                    self.assertEqual(line.room, case.room)
                    self.assertNotIn(line.kind, (Kind.UNKNOWN, Kind.IDLE))

    def test_two_assignments_with_one_title_and_different_first_lines(self):
        title = "Abyssal Darktide Cultists"
        for label, name in (("Kill Abyssal Darktide Cultists 1/22", "Abyssal Darktide Cultist"),
                            ("Kill Abyssal Darktide Minions", "Abyssal Darktide Minion")):
            self.assertEqual(hk.resolve(title, 1, label).names, (name,))
        self.assertEqual(hk.resolve(title, 2, "Kill Cruel Cephalords 4/5").names, ("Cruel Cephalord",))
        self.assertIsNone(hk.resolve("Abyssal Darktide Minions", 1, "Kill Abyssal Darktide Cultists"))
        # The same title, slot and text must mean the same thing in each variant.
        for c in hk.CASES:
            for i, line in enumerate(c.lines, 1):
                self.assertEqual(hk.resolve(c.title, i, line.instruction), line)
