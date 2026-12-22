"""Exercise the unattended cross-clock check on fictional batches only.

The driver has independent tests. Use a controlled failure here to catch
mixed-up arms, overlapping seed blocks and hidden losses in matched pairs.
"""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi import watch_lab as lab
from rift_taxi.watch_driver import PREVIOUS, TUNED
from rift_taxi.watch_observations import save_cadence
from rift_taxi.watch_verify import identifier
from scripts import watch_confirmation as trial
from test_watch_sim import fixture


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.course = lab.Course(fixture(), "fictional")
        self.search = self.root/"search"
        self.search.mkdir()
        self.gaps = (80000, 44000, 75000)
        self.clock = self.root/"clock.json"
        save_cadence(self.clock, self.gaps)
        self.out = self.root/"trial"
        lab.write_json(self.search/"incumbent.json", PREVIOUS.parameters())
        lab.write_json(self.search/"policy.json", TUNED.parameters())
        self.prior = dict(schema="taxi.watch-lab/1", courseSHA256="fictional",
                          classification="OFFLINE_SIMULATION_ONLY",
                          policyId=identifier(TUNED.parameters()), selected=TUNED.parameters(),
                          base=PREVIOUS.parameters(),
                          settings=dict(series=10, candidates=4, training=8, validation=1,
                                        repeats=1, faults=1, stress=1, coast=2, convoy=1))
        lab.write_json(self.search/"summary.json", self.prior)
        self.enterContext(patch.object(lab.Course, "open", return_value=self.course))

    def confirm(self, **kwargs):
        return trial.confirm(self.root, self.search, self.clock, self.out,
                             workers=1, series=11, **kwargs)

    def test_reruns_saved_policies_without_tuning_and_verifies_both_failed_batches(self):
        # Mix two opposite failures on the clear road. An unchanged total
        # alone would hide that these clocks passed different cases.
        seed = lab.run(self.course, detail=False)

        def fake_run(course, case, policy, *, recovery, detail):
            clock = isinstance(case.timing, lab.TraceTiming)
            missed = (case.seed == 11300000 and clock or case.seed == 11400000 and not clock)
            return dict(seed, scenario=asdict(case), policy=policy.parameters(), recovery=recovery,
                        status="blocked" if missed else "model-arrived",
                        reason="time-limit" if missed else None)

        with patch.object(lab, "run", side_effect=fake_run), \
                patch.object(lab, "_examples", return_value={}), \
                patch.object(lab, "optimize", side_effect=AssertionError("retuned")):
            result = self.confirm(verify=True)
        self.assertFalse(result["passed"])
        self.assertFalse(result["automaticDeployment"])
        self.assertEqual(result["series"], 11)
        self.assertEqual(result["searchSeries"], 10)
        self.assertEqual(result["clockEffect"]["holdout"]["selected"]["lostSeeds"], [11300000])
        self.assertEqual(result["clockEffect"]["stress"]["base"]["gainedSeeds"], [11400000])
        for name in ("random", "recorded"):
            arm = self.out/name
            self.assertTrue(result["checks"][name]["reproduced"])
            self.assertFalse(result["checks"][name]["passed"])
            self.assertEqual(lab.read_policy(arm/"incumbent.json"), PREVIOUS)
            self.assertEqual(lab.read_policy(arm/"policy.json"), TUNED)
            self.assertEqual((arm/"cadence.json").exists(), name == "recorded")
            self.assertIn(name+"/index.html", (self.out/"index.html").read_text(encoding="utf8"))
        self.assertEqual(json.loads((self.out/"confirmation.json").read_bytes()), result)
        self.assertEqual(json.loads((self.search/"summary.json").read_bytes()), self.prior)
        with self.assertRaises(FileExistsError):
            self.confirm()

    def test_only_the_capture_clock_can_change_in_a_pair(self):
        a = lab.run(self.course, detail=False)
        b = dict(a, scenario=dict(a["scenario"], timing=dict(a["scenario"]["timing"],
                                                             gaps_us=list(self.gaps))))
        self.assertEqual(trial.clock_effect([a], [b], self.gaps)["lostSeeds"], [])
        for bad in (dict(b, scenario=dict(b["scenario"], offset=90)),
                    dict(b, policy=PREVIOUS.parameters()), dict(b, courseSHA256="other"),
                    dict(b, recovery=False), a):
            with self.assertRaises(ValueError):
                trial.clock_effect([a], [bad], self.gaps)
        with self.assertRaises(ValueError):
            trial.clock_effect([a], [], self.gaps)

    def test_rejects_reused_series_and_mismatched_search_before_any_experiment(self):
        path = self.search/"summary.json"
        for changed in (dict(series=11), dict(candidates=None), dict(series=-1)):
            path.write_text(json.dumps(dict(self.prior,
                                            settings=dict(self.prior["settings"], **changed))))
            with self.assertRaises(ValueError):
                self.confirm()
        path.write_text(json.dumps(dict(self.prior, policyId="other")))
        with self.assertRaises(ValueError):
            self.confirm()
        self.assertFalse(self.out.exists())
