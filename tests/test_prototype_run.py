"""Inert prototype adapter checks on a synthetic surface."""
import hashlib
import json
import math
import subprocess
import sys
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_plan import dumps_plan
from rift_taxi.route_surface import RouteSurface
from scripts import build_prototype, check_chain_patrol, prototype_run as adapter


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


class PrototypeRunTests(unittest.TestCase):
    def setUp(self):
        grid = dict(xMin=7110, zMin=3030, step=2, rows=21, cols=60, heights=[10.]*(21*60))
        self.data = dict(mapId="telara-world", mapSha256="a"*64,
                         alternatingTriangles=True, terrain=[grid])
        self.plan = check_chain_patrol.plan(self.data, RouteSurface(self.data))
        self.trial = dict(schema="taxi.blocked-trial/1", plan=self.plan,
                          firstGuide=2, lastGuide=17, mode="mixed")

    def test_bare_route_keeps_exact_bytes_and_only_planned_fights(self):
        self.plan["name"] = "Café"
        for fight in (True, False):
            if not fight:
                self.plan["intent"] = "travel"
                self.plan["points"][17].update(action="travel", radius=None)
            raw = encode(self.plan) + b"\n"
            result = adapter.run(raw, self.data)
            self.assertEqual(set(result), {"model"})
            model = result["model"]
            self.assertEqual(model["planSha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(model["scenario"], "recovered")
            self.assertEqual(model["status"], "arrived")
            self.assertFalse(model["blockers"])
            self.assertEqual([a["pointIndex"] for a in model["simulatedActions"]], [17] if fight else [])

    def test_cached_surface_remains_bound_to_the_same_private_map(self):
        # The adventure trail builder reuses one index across many pairs.
        # Two dictionaries with equal base digests can have different
        # object inventories, even when their terrain is identical.
        raw = encode(self._road([7120,7123]))
        self.data["adventureSha256"] = "c"*64
        self.data["landmarkSha256"] = "d"*64
        self.data["landmarkOutlineSha256"] = "f"*64
        surface = RouteSurface(self.data)
        result = adapter.run(raw, self.data, surface=surface)
        self.assertEqual(result, adapter.run(raw, self.data))
        self.assertEqual(result["model"]["adventureSha256"], "c"*64)
        for key in ("landmarkSha256", "landmarkOutlineSha256"):
            self.assertEqual(result["model"][key], self.data[key])
            with patch.dict(self.data,{key:"0"*64}), self.assertRaises(TraceError):
                adapter.run(raw, self.data, surface=surface)
        with self.assertRaises(TraceError):
            adapter.run(raw, dict(self.data), surface=surface)
        self.data["adventureSha256"] = "b"*64
        with self.assertRaises(TraceError):
            adapter.run(raw, self.data, surface=surface)

    def test_startup_and_gallery_examples_are_complete_editable_routes(self):
        # Ship the same starter geometry tested from a fresh window, without
        # depending on any mutable user route or private terrain pack here.
        starter, examples = build_prototype.examples(self.data, RouteSurface(self.data))
        self.assertEqual(len(starter["points"]), 7)
        for doc, groups, turns in ((starter, 0, []), (examples[0], 20, [8]), (examples[1], 18, [4, 4])):
            result = adapter.run(encode(doc), self.data)
            model = result["model"]
            self.assertEqual(model["status"], "arrived")
            self.assertNotIn("routeIssue", model)
            self.assertEqual(model["requiredStops"], model["settledStops"])
            self.assertFalse(model["lateTrialIncomplete"])
            self.assertEqual([len(j["passedTurns"]) for j in model["rejoins"]], turns)
            self.assertEqual(len(model["reinforcements"]), groups)
            self.assertTrue(model["releasedAtEnd"])
            if groups:
                self.assertEqual(result["singlePairModel"]["reason"], "last-stand-reinforced")
                self.assertNotIn("routeIssue", result["singlePairModel"])
            else:
                self.assertEqual(len(model["simulatedActions"]), 1)

    def _road(self, xs):
        """Horizontal synthetic road with known grid cuts and one final stop."""
        return dict(self.plan, points=[
            dict(self.plan["points"][-1 if i == len(xs) - 1 else 0], xyz=[x, 10, 3040])
            for i, x in enumerate(xs)])

    def test_hand_drawn_plan_cannot_walk_with_half_a_foot_over_an_unknown_edge(self):
        # The endpoints and all centers are on level supported ground.
        # Only the full actor width reaches beyond the first row.
        self.data["adventureSha256"] = "e"*64
        plan = self._road([7120, 7126])
        for p in plan["points"]:
            p["xyz"][2] = 3030.2
        model = adapter.run(encode(plan), self.data)["model"]
        self.assertEqual(model["status"], "blocked")
        self.assertEqual(model["reason"], "unsupported terrain edge")
        self.assertTrue(model["releasedAtEnd"])
        for p in plan["points"]:
            p["xyz"][2] = 3030.4
        self.assertEqual(adapter.run(encode(plan), self.data)["model"]["status"], "arrived")

    def _hillside(self):
        # The two authored arms stay level. Cutting inside this 45° bend
        # leaves the 0.10-unit band on a perfectly known triangulated bank.
        plan = self._road([7120, 7120, 7126])
        plan["points"][0]["xyz"][2] = 3034
        plan["points"][2]["xyz"][2] = 3046
        self.data["terrain"][0]["heights"] = [
            10 + min(abs(x), abs(z-x)/math.sqrt(2))
            for z in range(-10, 31, 2) for x in range(-10, 109, 2)]
        return encode(plan)

    def test_tighter_arrival_keeps_the_original_blocked_run(self):
        raw = self._hillside()
        baseline = adapter.run(raw, self.data, allow_tight=False)["model"]
        self.assertEqual(baseline["reason"], "outside-ground-support")
        result = adapter.run(raw, self.data)
        self.assertEqual(result["standardModel"], baseline)
        model = result["model"]
        self.assertEqual((model["status"], model["tightBends"]), ("arrived", [1]))
        self.assertEqual(model["planSha256"], baseline["planSha256"])
        self.assertEqual(model["settledStops"], baseline["requiredStops"])
        self.assertTrue(model["releasedAtEnd"] and model["surfaceModel"])
        self.assertFalse(model["executionEligible"] or model["gameInputSent"])

    def test_close_tree_on_a_flat_bend_changes_steering_only_after_a_block(self):
        # The first guide is only one unit from the start. Ordinary steering
        # looks beyond it and cuts into a low limb beside the inside corner.
        plan = self._road([7120, 7121, 7126])
        plan["points"][2]["xyz"][2] = 3056
        raw = encode(plan)
        vertices = [[7120.6,10.5,3040.85],[7120.6,10.5,3041.7],[7120.6,11.5,3041]]
        self.data["treeMesh"] = dict(bodies=[dict(id="test-trunk", vertices=vertices, faces=[[0,1,2]])])
        baseline = adapter.run(raw, self.data, allow_tight=False)["model"]
        self.assertEqual(baseline["reason"], "mapped obstacle tree test-trunk")
        self.assertFalse(baseline["rejoins"])
        result = adapter.run(raw, self.data)
        model = result["model"]
        self.assertEqual(model["status"], "arrived")
        self.assertEqual(model["tightBends"], [1])
        self.assertEqual(result["standardModel"], baseline)
        self.assertEqual(model["planSha256"], baseline["planSha256"])
        self.assertEqual(model["settledStops"], [2])
        self.assertTrue(model["lastObservedRelease"] and model["releasedAtEnd"])
        self.assertFalse(model["executionEligible"] or model["gameInputSent"])
        surface = RouteSurface(self.data)
        for a, b in zip(model["samples"], model["samples"][1:]):
            if a["forwardSeconds"]:
                surface.validate_sweep(a["xyz"], b["xyz"])

        # Fill the exit as well. A speculative turn must never count a
        # partial advance or drop the first refusal from the result.
        self.data["treeMesh"]["bodies"].append(dict(
            id="exit", vertices=[[7110,10,3041],[7140,10,3041],[7120,18,3041]], faces=[[0,1,2]]))
        self.assertEqual(adapter.run(raw, self.data), {"model": baseline})

    def test_wrong_height_and_timed_trials_do_not_use_the_turn_retry(self):
        plan = self._road([7120, 7124, 7130])
        plan["points"][1]["xyz"][1] += 2
        with patch.object(adapter, "rehearse_bytes", wraps=adapter.rehearse_bytes) as simulate:
            result = adapter.run(encode(plan), self.data)
            self.assertEqual(simulate.call_count, 1)
            self.assertEqual(result["model"]["routeIssue"]["pointIndex"], 1)
        with patch.object(adapter, "_try_turns", side_effect=AssertionError("trial retried")):
            self.assertEqual(adapter.run(encode(self.trial), self.data)["model"]["status"], "arrived")

    def test_failed_or_incomplete_turn_retry_keeps_the_first_refusal(self):
        # An 'arrived' label cannot override a missed stop, wrong plan
        # digest or a trace ending with movement still held.
        raw = self._hillside()
        baseline = adapter.run(raw, self.data, allow_tight=False)["model"]
        original = adapter.rehearse_bytes
        for change in (dict(settledStops=[]), dict(planSha256="b"*64), dict(releasedAtEnd=False),
                       dict(status="blocked"), dict(tightBends=[])):
            def simulate(payload, **opts):
                model = original(payload, **opts)
                if opts.get("tight_bends"):
                    model.update(change)
                return model
            with self.subTest(change=change), patch.object(adapter, "rehearse_bytes", simulate):
                self.assertEqual(adapter.run(raw, self.data), {"model": baseline})

    def test_wrong_saved_height_focuses_exact_waypoint_across_a_fight(self):
        for index in (0, 1, 4):
            # A harmless Y discrepancy earlier in the span must not hide
            # the real failure. Index 4 follows the simulated fight at 3.
            plan, _ = build_prototype.examples(self.data, RouteSurface(self.data))
            plan["points"][0]["xyz"][1] = 10.09
            plan["points"][index]["xyz"][1] = 13
            model = adapter.run(encode(plan), self.data)["model"]
            self.assertEqual(model["reason"], "outside-ground-support")
            self.assertEqual(model["settledStops"], [3] if index == 4 else [])
            self.assertEqual(model["events"][-1]["pointIndex"], 6 if index == 4 else 3)
            to = max(1, index)
            self.assertEqual(model["routeIssue"], {
                "kind": "height", "pointIndex": index, "from": to-1, "to": to,
                "savedY": 13, "surfaceY": 10})
            self.assertTrue(model["releasedAtEnd"])
            self.assertFalse(model["gameInputSent"])

    def test_distinguish_a_missing_waypoint_height_from_a_gap_between_guides(self):
        plan = self._road([7120, 7124, 7130, 7134])
        grid = self.data["terrain"][0]
        for reason, x, y, holes in (("unknown-height", 7130, None, []),
                                    ("missing-ground", 100, 10, []),
                                    ("unsupported-surface", 7130, 10, [5*59+8])):
            # The last case removes the interior cell at 7126,3040.
            # Both authored heights stay correct and changing Y cannot help.
            plan["points"][2]["xyz"] = [x, y, 3040]
            grid["invalidCells"] = holes
            model = adapter.run(encode(plan), self.data)["model"]
            self.assertEqual(model["reason"], reason)
            self.assertEqual(model["routeIssue"], {
                "kind": "unknown", "pointIndex": 2, "from": 1, "to": 2, "atWaypoint": not holes})

    def test_flat_endpoints_do_not_hide_a_steep_interior_knot(self):
        self.data["terrain"][0]["heights"][5*60+8] = 12
        plan = self._road([7120, 7124, 7130, 7134])
        model = adapter.run(encode(plan), self.data)["model"]
        self.assertEqual(model["routeIssue"], {
            "kind": "steep", "pointIndex": 2, "from": 1, "to": 2, "grade": 1.})

    def test_length_issue_reports_the_edge_crossing_the_actual_knot_budget(self):
        # Sixteen cuts per span plus the shared origin give 4,097 knots
        # after 256 legs. A following leg triggers the earlier profile guard.
        for legs, reason in ((256, "invalid-surface-profile"), (257, "surface profile too long")):
            plan = self._road([7120 + 32*(i%2) for i in range(legs+1)])
            model = adapter.run(encode(plan), self.data)["model"]
            self.assertEqual(model["reason"], reason)
            self.assertEqual(model["routeIssue"], {
                "kind": "length", "pointIndex": 256, "from": 255, "to": 256})
        # Two valid grid tiles can also be too far apart for a single leg.
        self.data["terrain"].append(dict(self.data["terrain"][0], xMin=10110))
        model = adapter.run(encode(self._road([7120, 7124, 10130])), self.data)["model"]
        self.assertEqual(model["reason"], "surface leg too long")
        self.assertEqual(model["routeIssue"], {"kind": "length", "pointIndex": 2, "from": 1, "to": 2})

    def test_mapped_obstruction_is_not_mislabeled_as_a_later_bad_height(self):
        plan = self._road([7120, 7124, 7130, 7134])
        plan["points"][1]["kind"] = "hard_stop"
        plan["points"][2]["xyz"][1] = 13
        self.data["features"] = [dict(
            kind="building", name="Gate", ymin=9, ymax=12,
            polygon=[[7122, 3030], [7125, 3030], [7125, 3050], [7122, 3050]])]
        model = adapter.run(encode(plan), self.data)["model"]
        self.assertEqual(model["reason"], "mapped obstacle Gate")
        self.assertNotIn("routeIssue", model)

    def test_split_trial_shares_plan_and_barriers_with_single_pair_comparison(self):
        self.plan["points"].insert(9, dict(name="Post", kind="hard_stop", action="fight",
                                          xyz=[7167, 10, 3045], radius=4))
        self.trial.update(lastGuide=9, mode="three", extraDamage=True,
                          additionalSections=[dict(firstGuide=11, lastGuide=18)])
        result = adapter.run(encode(self.trial).ljust(adapter.MAX_BYTES), self.data)
        model, comparison = result["model"], result["singlePairModel"]
        digest = hashlib.sha256(dumps_plan(self.plan).encode()).hexdigest()
        for row in result.values():
            self.assertEqual(row["planSha256"], digest)
            self.assertTrue(row["surfaceModel"] and row["releasedAtEnd"])
            self.assertFalse(row["executionEligible"] or row["gameInputSent"])
        self.assertEqual(model["blockers"], comparison["blockers"])
        self.assertEqual(model["settledStops"], [9,18,19])
        self.assertEqual(model["lateDamagePerSecond"], 1)
        self.assertEqual(model["status"], "arrived")
        self.assertEqual(comparison["reason"], "last-stand-reinforced")

    def test_mixed_continuous_trial_has_no_pair_comparison(self):
        result = adapter.run(encode(self.trial), self.data)
        self.assertEqual(set(result), {"model"})
        self.assertEqual(result["model"]["lateCounts"], [1,2,1,2])
        self.assertEqual(result["model"]["settledStops"], [17,18])

    def test_missing_or_mismatched_map_cannot_fall_back_to_a_chord(self):
        for change in (dict(mapId="elsewhere"), dict(mapSha256="b"*64),
                       dict(alternatingTriangles=False), dict(terrain=[])):
            for doc in (self.plan, self.trial):
                with self.assertRaises(TraceError):
                    adapter.run(encode(doc), dict(self.data, **change))
        self.plan["mapSha256"] = None
        with self.assertRaises(TraceError):
            adapter.run(encode(self.plan), dict(self.data, mapSha256=None))

    def test_invalid_documents_fail_before_rehearsal(self):
        raw = encode(self.trial)
        for bad in (raw + raw, raw.ljust(adapter.MAX_BYTES+1), raw.decode().encode("utf-16"),
                    raw.replace(b'"mode":', b'"mode":"four","mode":'),
                    encode(dict(self.trial, path="other.json")), encode(dict(self.plan, executionEligible=True))):
            with self.assertRaises(TraceError):
                adapter.run(bad, self.data)

    def test_isolated_cli_never_echoes_duplicate_keys_or_a_traceback(self):
        result = subprocess.run([sys.executable, "-I", "-B", str(adapter.ROOT / "scripts/prototype_run.py")],
                                input=b'{"private-key":1,"private-key":2}', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertNotIn(b"private-key", result.stderr)
        self.assertTrue(0 < len(result.stderr) < 100)
