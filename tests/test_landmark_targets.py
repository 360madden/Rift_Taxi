"""Check exterior landmark identity and terrain selection without client data."""
import unittest
from unittest.mock import patch

from scripts import landmark_targets as targets
from scripts import pack_adventure_terrain as terrain
from scripts import pack_landmark_terrain as landmark


def places():
    """Construct shuffled pins with invented positions inside the chosen tiles."""
    hubs, markers = {}, []
    for i, (zone, hub, name, (x, z)) in enumerate(targets.LANDMARKS):
        group = dict(zone=zone, zoneId="id-" + zone)
        hubs.setdefault((zone, hub), dict(group, kind="questhub", name=hub, x=i, z=51))
        markers.append(dict(group, kind="other", name=name, x=x+10+i, z=z+1))
    return list(reversed(markers)) + list(hubs.values())


class LandmarkTargetTests(unittest.TestCase):
    def test_original_roles_stable_order_and_two_hillcrests(self):
        rows = places()
        pairs = targets.pairs(rows)
        self.assertEqual(len(pairs), 19)
        self.assertEqual(pairs, targets.pairs(rows[::-1]))
        self.assertEqual({id(p) for pair in pairs for p in pair}, set(map(id, rows)))
        self.assertTrue(all(a["kind"] == "questhub" and b["kind"] == "other"
                            and a["zoneId"] == b["zoneId"] for a, b in pairs))
        self.assertEqual(sum(map(len, targets.hubs(rows).values())), 12)
        grouped = targets.landmarks(rows)
        self.assertEqual(len(grouped), 7)
        self.assertEqual(sum(map(len, grouped.values())), len(pairs))
        hills = [p for p in grouped["Stillmoor"] if p["name"] == "Hillcrest"]
        self.assertEqual(len(hills), 2)
        self.assertLess(hills[0]["x"], hills[1]["x"])
        self.assertNotEqual(hills[0]["z"], hills[1]["z"])

    def test_landmark_requires_unambiguous_world_identity(self):
        rows = places()
        hill = next(p for p in rows if p["name"] == "Hillcrest")
        rows.remove(hill)
        # Neither the other Hillcrest nor a portal at the same position is a match.
        for change in ([], [hill, dict(hill)], [dict(hill, kind="portal")],
                       [dict(hill, approximate=True)], [dict(hill, mapId="instance")],
                       [dict(hill, zoneId="another")], [dict(hill, x=hill["x"]+256)],
                       [dict(hill, x=True)], [dict(hill, z=float("nan"))]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                targets.tiles(rows + change)
        with self.assertRaises(ValueError):
            targets.tiles(places()[:-1])

    def test_survey_order_reuses_earlier_terrain_and_preserves_pack_binding(self):
        rows = places()
        origins = targets.tiles(rows)
        self.assertEqual(len(origins), 20)
        self.assertEqual(origins, sorted(set(origins)))
        self.assertTrue(all(v % 256 == 0 for origin in origins for v in origin))
        self.assertNotIn((2048, 2816), origins)  # Existing Stillmoor coverage.
        self.assertIn((1536, 3072), origins)
        self.assertIn((6400, 1024), origins)
        self.assertIn((8192, 7168), origins)
        self.assertEqual(set(targets.OMITTED), {(2816, 3840), (4352, 2816)})
        self.assertTrue(set(origins).isdisjoint(targets.OMITTED))
        self.assertEqual(targets.requested_tiles(rows), sorted([*origins, *targets.OMITTED]))
        with self.assertRaises(ValueError):
            targets.tiles(rows, margin=0)
        self.assertEqual(landmark.OUTPUT, terrain.LAYERS / "landmarks/terrain/terrain.json")
        with patch.object(terrain, "pack_survey") as build:
            landmark.pack("world", "install", "scratch")
            build.assert_called_once_with("world", "install", "scratch", targets,
                                          "taxi.landmark-terrain/1", landmark.PAYLOADS, landmark.GRIDS,
                                          omissions=targets.OMITTED)
