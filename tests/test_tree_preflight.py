"""Fresh, stationary departures around wide trees on a surveyed dry map."""
import hashlib
import json
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_surface import RouteSurface
from rift_taxi.tree_bypass import tree_paths
from scripts import prototype_run
from scripts.check_zone_trees import _travel


def trial(extent=3.75, destination=12):
    grid = dict(xMin=-14, zMin=-4, cols=15, rows=11, step=2, heights=[0.]*(15*11))
    tree = dict(id="cedar", faces=[[0,1,2],[1,2,3]],
                vertices=[[-extent,-2,6],[extent,-2,6],[-extent,4,6],[extent,4,6]])
    data = dict(terrain=[grid], treeMesh=dict(bodies=[tree]), mapSha256="a"*64,
                adventureSha256="b"*64, mapId="telara-world", alternatingTriangles=True)
    points = [dict(name=kind, kind=kind, xyz=[0.,0.,z], action="travel", radius=None)
              for kind,z in (("guide",0),("destination",destination))]
    plan = dict(schema="taxi.route-plan/1", name="Cedar", zone="Synthetic", mapId=data["mapId"],
                mapSha256=data["mapSha256"], intent="travel", axisOrder=["x","y","z"], upAxis="y",
                requiresFreshQualification=True, executionEligible=False, points=points)
    return json.dumps(plan).encode()+b"\n", data


class TreePreflightTests(unittest.TestCase):
    def test_new_departure_preserves_plan_heading_and_first_refusal(self):
        raw, data = trial()
        original = prototype_run.run(raw, data, allow_tight=False)["model"]
        self.assertEqual(original["reason"], "mapped obstacle tree cedar")
        result = prototype_run.run(raw, data)
        self.assertEqual(result["standardModel"], original)
        model = result["model"]
        self.assertEqual(model["planSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(model["status"], "arrived")
        self.assertEqual(model["requiredStops"], [1])
        self.assertEqual(model["settledStops"], [1])
        self.assertFalse(model["gameInputSent"] or model["executionEligible"])
        self.assertTrue(model["releasedAtEnd"] and model["lastObservedRelease"])
        samples = model["samples"]
        for key in ("xyz", "yaw", "time"):
            self.assertEqual(samples[0][key], original["samples"][0][key])
        self.assertTrue(all(row["pointIndex"] == 1 for row in samples))
        self.assertGreater(max(abs(row["xyz"][0]) for row in samples), 4.1)
        self.assertGreater(_travel(model, RouteSurface(data), dry=True), 12.)
        leg, = model["rejoins"]
        self.assertTrue(leg["reroute"] and leg["preplanned"])
        self.assertEqual(leg["anchor"], [0,0,12])
        self.assertEqual(leg["guides"][0], samples[0]["xyz"])
        self.assertEqual(leg["guides"][-1], leg["anchor"])
        settle, = [s for s in samples if s["state"] == "settled"]
        self.assertEqual(leg["settledAt"], settle["time"])
        self.assertLessEqual(leg["missXZ"], .30)
        self.assertEqual([e["state"] for e in model["events"] if e["state"].startswith("rejoin")],
                         ["rejoining", "rejoined"])

    def test_second_tree_after_a_completed_rejoin_needs_a_new_departure(self):
        # The local corridor clears the cedar. A wider fir blocks the
        # remaining leg, so only a fresh approach can round both trees.
        raw, data = trial(extent=.7, destination=14)
        data["treeMesh"]["bodies"].append(dict(id="fir", faces=[[0,1,2],[1,2,3]],
            vertices=[[-3.75,-2,11],[3.75,-2,11],[-3.75,4,11],[3.75,4,11]]))
        result = prototype_run.run(raw, data)
        first, fresh = result["standardModel"], result["model"]
        self.assertEqual(first["reason"], "mapped obstacle tree fir")
        self.assertLess(first["rejoins"][0]["settledAt"], first["elapsedSeconds"])
        self.assertFalse(first["settledStops"])
        self.assertTrue(first["releasedAtEnd"])
        self.assertEqual(first["planSha256"], fresh["planSha256"])
        self.assertEqual(fresh["status"], "arrived")
        self.assertEqual(fresh["settledStops"], [1])
        self.assertEqual(fresh["samples"][0]["xyz"], first["samples"][0]["xyz"])
        self.assertTrue(fresh["rejoins"][0]["preplanned"])
        self.assertGreater(_travel(fresh, RouteSurface(data), dry=True), 14.)

    def test_no_detour_for_occupied_stop_missing_banks_or_unverified_survey(self):
        raw, holes = trial()
        holes["terrain"][0]["invalidCells"] = [row*14+c for row in range(10) for c in (5,8)]
        _, old_map = trial()
        del old_map["adventureSha256"]
        for doc, data in (trial(destination=6), (raw, holes), (raw, old_map)):
            result = prototype_run.run(doc, data)
            self.assertEqual(set(result), {"model"})
            self.assertEqual(result["model"]["reason"], "mapped obstacle tree cedar")
            self.assertFalse(result["model"]["settledStops"])
            self.assertTrue(result["model"]["releasedAtEnd"])

    def test_no_search_on_local_success_or_out_of_range(self):
        raw, data = trial(extent=.6)
        with patch.object(prototype_run, "tree_paths", side_effect=AssertionError):
            result = prototype_run.run(raw, data)
        self.assertEqual(set(result), {"model"})
        self.assertEqual(result["model"]["status"], "arrived")
        self.assertFalse(list(tree_paths(RouteSurface(data), (0.,0.,0.), (0.,0.,25.))))

    def test_obstacle_still_blocks_a_bad_candidate(self):
        raw, data = trial()
        with patch.object(prototype_run, "tree_paths", return_value=[((0.,0.,6.),)]):
            result = prototype_run.run(raw, data)
        self.assertEqual(set(result), {"model"})
        self.assertEqual(result["model"]["status"], "blocked")
        self.assertFalse(result["model"]["rejoins"])

    def test_guides_require_ground_checks_and_cannot_change_timed_trials(self):
        raw, data = trial()
        guides = ((-5.,0.,6.),)
        with self.assertRaisesRegex(TraceError, "mapped travel"):
            rehearse_bytes(raw, tree_guides=guides)
        surface = RouteSurface(data)
        with self.assertRaisesRegex(TraceError, "scheduled trial"):
            rehearse_bytes(raw, tree_guides=guides, attack_at=(1.,), surface_profile=surface.profile,
                           height_at=surface.height_at, validate_sweep=surface.validate_motion)
