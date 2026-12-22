"""Inert prototype adapter checks on a synthetic surface."""
import hashlib
import json
import subprocess
import sys
import unittest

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

    def test_startup_and_gallery_examples_are_complete_editable_routes(self):
        # Ship the same starter geometry tested from a fresh window, without
        # depending on any mutable user route or private terrain pack here.
        starter, examples = build_prototype.examples(self.data, RouteSurface(self.data))
        self.assertEqual(len(starter["points"]), 7)
        for doc, groups, turns in ((starter, 0, []), (examples[0], 20, [8]), (examples[1], 18, [4, 4])):
            result = adapter.run(encode(doc), self.data)
            model = result["model"]
            self.assertEqual(model["status"], "arrived")
            self.assertEqual(model["requiredStops"], model["settledStops"])
            self.assertFalse(model["lateTrialIncomplete"])
            self.assertEqual([len(j["passedTurns"]) for j in model["rejoins"]], turns)
            self.assertEqual(len(model["reinforcements"]), groups)
            self.assertTrue(model["releasedAtEnd"])
            if groups:
                self.assertEqual(result["singlePairModel"]["reason"], "last-stand-reinforced")
            else:
                self.assertEqual(len(model["simulatedActions"]), 1)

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
