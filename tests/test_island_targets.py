"""Exercise island selection and authoring without private maps or a client."""
import unittest
from unittest.mock import patch

from scripts import island_targets as targets
from scripts import pack_adventure_terrain as terrain
from scripts import pack_island_terrain as island


def places():
    """Use synthetic coordinates inside the five previously owned cells."""
    return [dict(zone="Ember Isle", zoneId="island", name=name, kind="questhub",
                 x=x+10, z=z+12) for name, (x, z) in (
        ("Atia", (13312, 4096)), ("Ember Watch", (12800, 3328)),
        ("Farhall", (13312, 2560)), ("Talos Landing", (12288, 2816)),
        ("Fort Zarnost", (12288, 3840)))]


class IslandTargetsTests(unittest.TestCase):
    def test_reuse_exact_hubs_only_in_the_reviewed_connections(self):
        rows = places()
        atia, watch, farhall, talos, fort = rows
        # A feature at the same location cannot replace another source role.
        choices = [dict(watch, kind="other"), *reversed(rows)]
        self.assertEqual(targets.pairs(choices), [(watch, farhall), (fort, atia)])
        self.assertEqual(targets.groups(choices), [(talos, watch, farhall)])
        self.assertIs(targets.pairs(choices)[0][0], watch)
        self.assertIs(targets.groups(choices)[0][0], talos)
        self.assertEqual(targets.hubs(choices), {"Ember Isle": [talos, watch, farhall, fort, atia]})

    def test_missing_or_displaced_quest_hub_is_not_an_approach(self):
        farhall = places()[2]
        for change in ([], [farhall, dict(farhall)], [dict(farhall, approximate=True)],
                       [dict(farhall, kind="portal")], [dict(farhall, zoneId="other")],
                       [dict(farhall, mapId="other")], [dict(farhall, x=farhall["x"]-256)],
                       [dict(farhall, z=float("nan"))]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                targets.tiles(places()[:2]+change+places()[3:])

    def test_surveys_extend_existing_owners_in_fixed_order(self):
        rows = places()
        chosen = targets.tiles(rows)
        self.assertEqual(chosen, [(12544, 3840), (12800, 3840), (13056, 2816),
                                  (13056, 3072), (13312, 2816), (13312, 3072),
                                  (13312, 3328)])  # East neighbor of the Obsidian Bridge.
        self.assertTrue(set(chosen).isdisjoint((p["x"]//256*256, p["z"]//256*256)
                                               for p in rows))
        for margin in (23, 24.0, True):
            with self.assertRaises(ValueError):
                targets.tiles(rows, margin=margin)
        self.assertEqual(island.OUTPUT, terrain.LAYERS / "islands/terrain/terrain.json")
        with patch.object(terrain, "pack_survey") as build:
            island.pack("world", "install", "scratch")
            build.assert_called_once_with("world", "install", "scratch", targets,
                                          "taxi.island-terrain/1", island.PAYLOADS, island.GRIDS)
