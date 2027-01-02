"""Synthetic tests for offline per-tile tree sampling and outcome accounting.

Run python -B -m unittest discover -s tests -p test_tree_tile_review.py.
The invented source names test ownership. No packs, Node, game or files.
"""
import unittest
from unittest.mock import Mock, patch

from rift_taxi.contracts import TraceError
from scripts import check_zone_trees as review


def fixture():
    """Put two parts of one tree over the edge, a second on another tile."""
    def part(x, letter):
        return dict(kind="trunk", bodyId=f"world_{x}_0.cdr|{letter}@1",
                    polygon=[[290, 20], [292, 20], [291, 21]])

    return dict(features=[part(0, "a"), part(0, "a"), part(256, "b"), dict(kind="tree")],
                places=[dict(kind="questhub", x=250, z=20)],
                provenance=dict(bodyTilesXZ=[[0, 0], [256, 0], [512, 0]]))


class TreeTileTests(unittest.TestCase):
    def test_source_ownership_preserves_empty_tiles_and_crossing_parts(self):
        data = fixture()
        groups = review._tree_tiles(data)
        self.assertEqual([len(group) for group in groups.values()], [2, 1, 0])
        data["features"][0]["bodyId"] = "world_1024_0.cdr|a@1"
        with self.assertRaisesRegex(ValueError, "unattributed"):
            review._tree_tiles(data)

    def test_held_tiles_and_dry_ground_refusals_stay_in_counts(self):
        # One tile only yields a valid example on its second attempt.
        # A neighboring tile is screened out in the editor both times.
        def stream(name, pins, trunks, surface, stats, *, owner):
            for i in range(2):
                yield dict(zone=name, bodyId=trunks[0]["bodyId"], index=i)

        def propose(data, cases):
            return [dict(points=[[0, 1, 2]]) if row["zone"] == "Tile 0 0" else
                    dict(reason="obstructed") for row in cases]

        def rehearse(case, guides, data, surface, *, dry):
            self.assertTrue(dry)
            if not case["index"]:
                raise review._FootprintRefusal("possible-water")
            return dict(case, direct=dict(forward="automatic bypass", reverse="blocked")), None

        with patch.object(review, "_cases", stream), patch.object(review, "_edge_cases", return_value=iter(())), \
                patch.object(review, "_proposals", propose), \
                patch.object(review, "_rehearse", rehearse):
            result = review._tile_examples(fixture(), None)
        self.assertEqual(result["checkedTiles"], 2)
        self.assertEqual(result["passedTiles"], 1)
        self.assertEqual(result["totalTiles"], 3)
        self.assertEqual(result["missing"], ["Tile 256 0"])
        self.assertEqual(result["withoutTrunks"], [(512, 0)])
        self.assertEqual(result["repairedDirections"], 2)
        self.assertEqual(result["directDirections"], {"automatic bypass": 1, "blocked": 1})
        self.assertEqual(result["rejected"]["Tile 0 0"]["possible-water"], 1)
        self.assertEqual(result["rejected"]["Tile 256 0"]["obstructed"], 2)

    def test_shorter_exposed_side_still_requires_three_exact_body_contacts(self):
        data, surface = fixture(), Mock()
        piece = data["features"][0]
        surface.height_at.return_value = 10.
        surface.validate_sweep.side_effect = TraceError("mapped obstacle tree "+piece["bodyId"])
        from collections import Counter
        with patch.object(review, "_contacts", side_effect=[2, 1, 3]) as contacts:
            found = next(review._edge_cases("Source", data["places"], [piece], surface, Counter()))
        self.assertTrue(found["exposedSide"])
        self.assertEqual(found["contactSteps"], 3)
        self.assertEqual(contacts.call_count, 3)
        # A different tree at this location does not count for this tile.
        surface.validate_sweep.side_effect = TraceError("mapped obstacle tree other")
        self.assertFalse(list(review._edge_cases("Source", data["places"], [piece], surface, Counter())))

    def test_ground_width_rejection_cannot_hide_a_collision_recheck_failure(self):
        surface = Mock()
        model = dict(displacements=[], samples=[dict(xyz=[0, 0, 0], forwardSeconds=.05),
                                                dict(xyz=[0, 0, .3])])
        surface.validate_footprint.side_effect = TraceError("possible-water")
        with self.assertRaises(review._FootprintRefusal):
            review._travel(model, surface, dry=True)
        surface.validate_sweep.side_effect = TraceError("possible-water")
        with self.assertRaises(TraceError):
            review._travel(model, surface, dry=True)
