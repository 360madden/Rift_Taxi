"""Offline quality guard for the established synthetic journey fixture."""
import unittest
from pathlib import Path
from rift_taxi.contracts import load_trace
from rift_taxi.synthetic_journey_demo import journey

ROOT = Path(__file__).resolve().parents[1]


class MotionQualityRegression(unittest.TestCase):
    def test_reference_journey_quality(self):
        # Initial conservative envelope, not a physical qualification.
        report = journey(load_trace(ROOT / "samples/synthetic_continuous.json"),
                         delay_steps=2)
        summary = report["summary"]
        metrics = report["approach"]["metrics"]
        self.assertTrue(summary["finalModelSettled"])
        self.assertLessEqual(summary["finalObservedErrorXZ"], 0.25)
        self.assertLessEqual(metrics["maxCrossTrackErrorXZ"], 0.35)
        self.assertGreaterEqual(summary["totalForwardDutyRatio"], 0.90)
        self.assertLessEqual(summary["totalElapsedSeconds"], 7.5)
        self.assertLessEqual(metrics["turnSignRuns"], 6)
        self.assertFalse(report["physicalQualification"])
        self.assertFalse(report["gameInputSent"])
