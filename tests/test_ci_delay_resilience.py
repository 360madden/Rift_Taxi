"""Synthetic delay regression; no physical qualification."""
import unittest
from pathlib import Path
from rift_taxi.contracts import load_trace, TraceError
from rift_taxi.synthetic_journey_demo import journey

ROOT = Path(__file__).resolve().parents[1]

class DelayResilience(unittest.TestCase):
    def test_delay_envelope(self):
        trace = load_trace(ROOT / "samples/synthetic_continuous.json")
        for delay, duration, duty in [(0,6.5,.95),(1,7,.93),(2,7.5,.90),(3,10,.85),(4,18,.65)]:
            with self.subTest(delay=delay):
                r = journey(trace, delay_steps=delay)["summary"]
                self.assertTrue(r["finalModelSettled"])
                self.assertLessEqual(r["totalElapsedSeconds"], duration)
                self.assertGreaterEqual(r["totalForwardDutyRatio"], duty)
                self.assertLessEqual(r["finalObservedErrorXZ"], .30)

    def test_constraint_rejection(self):
        trace = load_trace(ROOT / "samples/synthetic_constrained_straight.json")
        with self.assertRaisesRegex(TraceError, "constraint controller required"):
            journey(trace)
