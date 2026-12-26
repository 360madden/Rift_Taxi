from copy import deepcopy
import json
import math
import unittest

from rift_taxi.survey_markers import review_markers


def anchor(name, xyz=(20, 840, 30), status="placement-unresolved"):
    return dict(name=name, xyz=list(xyz), status=status, id="private", ordinal=67,
                reason="private", bodies=[{"vertices": [1, 2, 3]}])


class SurveyMarkerTests(unittest.TestCase):
    def test_unresolved_rocks_and_cliffs_keep_only_unverified_locations(self):
        marks = review_markers(dict(unknowns=[
            anchor("N_J_spike_rock_06"),anchor("N_G_cliff_plateau_02",(34,835,17)),
            anchor("N_J_rocks_01",status="empty-7318"),anchor("N_F_rock_bridge"),
            anchor("VOL_darkrock_caverns_01"),anchor("N_G_cliff_rock",status="matched"),
            anchor("N_J_rock_boulder",status=None),anchor("N_J_outcrop",status=[]) ]))
        self.assertEqual(marks,[
            dict(kind="rock",name="Unverified rock",xyz=[20,840,30]),
            dict(kind="rock",name="Unverified cliff",xyz=[34,835,17])])

    def test_tree_anchors_are_uncertain_even_when_a_collision_slot_is_empty(self):
        p = dict(tileXZ=[0, 0], unknowns=[
            anchor("N_F_woodlargetree_01", (260, 963.75, 3)),
            anchor("N_F_wood_root_01", (20, 920, 31), "empty-7318"),
            anchor("N_F_canopy_02", (20, 842, 29), "no-7318"),
            anchor("N_F_tree_stump_03", (22, 890, 24), "unsupported-body"),
            anchor("N_F_tree_bridge"), anchor("A_F_treehouse"), anchor("N_F_iron_pine_ice"),
            anchor("N_F_oak_tree", status="matched"), anchor("N_F_tree", status=None)])
        before = deepcopy(p)
        pins = review_markers(p)
        self.assertEqual(p, before)
        self.assertEqual(pins, [
            dict(kind="tree", xyz=[20, 842, 29], name="Unverified canopy"),
            dict(kind="tree", xyz=[20, 920, 31], name="Unverified roots"),
            dict(kind="tree", xyz=[22, 890, 24], name="Unverified stump"),
            dict(kind="tree", xyz=[260, 963.75, 3], name="Unverified tree")])
        pins[0]["xyz"][0] = 0
        self.assertEqual(p, before)

    def test_local_hazards_only_and_no_receipts_or_raw_names(self):
        p = dict(waterReferences=[
            anchor("water_chunk_test"), anchor("N_W_great_lake_water_chunk_01"),
            anchor("N_W_ocean_chunk"), anchor("N_W_southern_oCeAn_01"),
            anchor("N_W_garden_pond_01 #123456", (4, 810, 4)),
            anchor("N_L_iron_pine_frozen_lake_chunk_01", (8, 1040, 3)),
            anchor("N_W_misplaced_lava_01"), anchor("N_W_<script>")],
            lavaReferences=[anchor("N_W_crater_lava_01 #456789"), anchor("N_W_brook")])
        self.assertEqual(review_markers(p), [
            dict(kind="lava", xyz=[20, 840, 30], name="Possible lava"),
            dict(kind="water", xyz=[4, 810, 4], name="Possible pond"),
            dict(kind="water", xyz=[8, 1040, 3], name="Possible lake ice")])

    def test_sort_and_collapse_only_same_kind_and_xyz_independent_of_order(self):
        rows = [anchor("N_W_icepool_01"), anchor("N_W_icepool_02"),
                anchor("N_W_small_lake_03"), anchor("N_W_pond", (20, 843, 30))]
        result = review_markers(dict(waterReferences=rows, unknowns=[anchor("N_F_willow")]))
        rows.reverse()
        again = review_markers(dict(unknowns=[anchor("N_F_willow")], waterReferences=rows))
        self.assertEqual(json.dumps(result), json.dumps(again))
        self.assertEqual(result, [
            dict(kind="tree", xyz=[20, 840, 30], name="Unverified tree"),
            dict(kind="water", xyz=[20, 840, 30], name="Possible water"),
            dict(kind="water", xyz=[20, 843, 30], name="Possible pond")])

    def test_skip_missing_nonfinite_out_of_world_and_malformed_anchors(self):
        for p in (None, [], {}, dict(unknowns={}, waterReferences=None, lavaReferences="bad")):
            self.assertEqual(review_markers(p), [])
        row = anchor("N_P_tree")
        broken = [None, {}, "x", [], [1, 2], [0, 1, 2, 3], [True, 3, 9], [1, "1", 3],
                  [math.nan, 1, 2], [1, math.inf, 3], [1, 0, -math.inf], [0, 10**500, 1],
                  [-1, 0, 2], [2, 0, 16384], [1, 1000001, 2]]
        bad = [dict(row, xyz=xyz) for xyz in broken]
        bad += [dict(row, status=[]), dict(row, name=None), dict(row, name="N_F_tree_"+"a"*256),
                None, {}, []]
        self.assertEqual(review_markers(dict(unknowns=bad)), [])


if __name__ == "__main__":
    unittest.main()
