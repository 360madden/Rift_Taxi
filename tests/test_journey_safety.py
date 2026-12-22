"""Deterministic travel decisions from synthetic observations only.

Run with python -B -m unittest discover -s tests -p test_journey_safety.py.
No external clock, key sender, client, combat result or physical release is used.
"""
from dataclasses import FrozenInstanceError, replace
import unittest

from rift_taxi.journey_safety import HealthSample, TravelSafety


IDENTITY = "synthetic-session/actor"
CLEAR = HealthSample(tick=0.0, identity=IDENTITY, current=100, maximum=100, combat=False,
                     dead=False, target=False, released=True, attacked=False, stop=False, fresh=True)


class JourneySafetyTests(unittest.TestCase):
    def test_extra_rest_only_on_observed_rise_and_pressure_always_terminates(self):
        for fault in (dict(current=69),dict(combat=True),dict(target=True),dict(attacked=True)):
            gate = TravelSafety(IDENTITY)
            for n in range(21):
                sample = replace(CLEAR,tick=n/2,current=60)
                gate.update(sample)
            self.assertFalse(gate._credit_rest(sample,[]))
            rise = replace(sample,tick=10.5,current=70)
            gate.update(rise)
            self.assertTrue(gate._credit_rest(rise,[]))
            self.assertFalse(gate._credit_rest(rise,[]))
            self.assertEqual(gate.hold_deadline,14.5)
            self.assertEqual(gate.update(replace(rise,tick=11,**fault)),"stop")
            self.assertEqual(gate.reason,"rest-interrupted")

    def setUp(self):
        self.gate = TravelSafety(IDENTITY)
        self.assertEqual(self.gate.update(CLEAR), "move")

    def step(self, tick, expected, **changes):
        """The driver supplies one complete sample for each step."""
        decision = self.gate.update(replace(CLEAR, tick=tick, **changes))
        self.assertEqual(decision, expected, (tick, changes, self.gate.reason))

    def test_hazard_while_moving_requires_fresh_health_and_quiet(self):
        # At 50 ms per step, uninterrupted motion can retain its held keys.
        self.step(.05, "move", released=False)
        self.step(.10, "hold", released=False, attacked=True, combat=True, current=80)
        self.step(.15, "hold", combat=True)
        self.step(.20, "hold", current=99)
        for i in range(5, 45):
            self.step(i / 20, "hold")
        self.assertEqual(self.gate.resumes, 0)
        self.step(2.25, "move")
        self.step(2.30, "move", released=False)
        self.assertEqual(self.gate.resumes, 1)
        # A second encounter cannot spend the previous quiet interval again.
        self.step(2.35, "hold", attacked=True, released=False)
        for i in range(48, 88):
            self.step(i / 20, "hold")
        self.step(4.4, "move")
        self.assertEqual(self.gate.resumes, 2)

    def test_every_pressure_signal_interrupts_and_restarts_quiet(self):
        for hazard in (dict(combat=True), dict(target=True), dict(current=99), dict(attacked=True)):
            with self.subTest(hazard=hazard):
                self.gate = TravelSafety(IDENTITY, quiet_seconds=1.0)
                self.step(0, "hold", **hazard)
                self.step(.5, "hold")
                self.step(1, "hold")
                self.step(1.5, "hold", **hazard)
                self.step(2, "hold")
                self.step(2.5, "hold")
                self.step(3, "move")
                self.assertEqual(self.gate.resumes, 1)

    def test_continued_pressure_cannot_extend_deadline_or_clear_stop(self):
        self.step(.5, "hold", attacked=True)
        for i in range(2, 25):
            self.step(i / 2, "hold", attacked=i % 2 == 0)
        self.step(12.5, "stop", attacked=True)
        self.assertEqual(self.gate.reason, "recovery-timeout")
        for i in range(26, 33):
            self.step(i / 2, "stop")
        self.assertEqual(self.gate.resumes, 0)

    def test_reduction_credit_is_atomic_and_bound_to_the_admitted_frame(self):
        peer = TravelSafety(IDENTITY)
        for i in range(1,18):
            sample = replace(CLEAR,tick=i/2,combat=True,target=True,current=95)
            self.assertEqual(self.gate.update(sample), "hold")
            if i < 17:
                peer.update(sample)
        self.assertFalse(self.gate._credit_reduction(sample,4,2,[peer]))
        self.assertEqual(self.gate.hold_deadline,12.5)
        self.assertEqual(peer.hold_deadline,12.5)
        peer.update(sample)
        self.assertFalse(self.gate._credit_reduction(replace(sample),4,2,[peer]))
        for before, remaining in ((2,2),(2,4),(True,0),(4,1),(1,-1)):
            self.assertFalse(self.gate._credit_reduction(sample,before,remaining,[peer]))
        self.assertTrue(self.gate._credit_reduction(sample,4,2,[peer]))
        self.assertFalse(self.gate._credit_reduction(sample,4,2,[peer]))
        self.assertEqual(self.gate.hold_deadline,13.5)
        self.assertEqual(peer.hold_deadline,13.5)

    def test_extensions_do_not_suppress_terminal_faults_or_credit_stale_progress(self):
        for fault,reason in ((dict(stop=True),"stop-requested"),(dict(dead=True),"dead"),
                             (dict(released=False),"release-failed"),(dict(fresh=False),"stale-feed"),
                             (dict(identity="other"),"identity-changed")):
            gate = TravelSafety(IDENTITY)
            for n in range(17):
                sample = replace(CLEAR,tick=n/2,combat=True,target=True,current=91)
                gate.update(sample)
            self.assertTrue(gate._credit_reduction(sample,3,1,[]))
            self.assertEqual(gate.update(replace(sample,tick=8.5,**fault)), "stop")
            self.assertFalse(gate._credit_reduction(sample,3,1,[]))
            self.assertEqual(gate.update(replace(sample,tick=9)), "stop")
            self.assertEqual(gate.reason,reason)

    def test_missing_release_latches_at_start_after_hold_or_during_quiet(self):
        for stage in ("start", "after-hazard", "during-quiet"):
            with self.subTest(stage=stage):
                self.gate = TravelSafety(IDENTITY)
                if stage != "start":
                    self.step(0, "move")
                    self.step(.1, "hold", attacked=True, released=False)
                if stage == "during-quiet":
                    self.step(.2, "hold")
                self.step(.3, "stop", released=False, combat=True)
                self.step(.4, "stop")
                self.assertEqual(self.gate.reason, "release-failed")

    def test_fault_on_would_be_resume_sample_wins_and_stays_latched(self):
        for changes, reason in ((dict(stop=True, attacked=True, released=False), "stop-requested"),
                                (dict(dead=True), "dead"), (dict(current=0), "dead"),
                                (dict(identity=IDENTITY.upper()), "identity-changed"),
                                (dict(fresh=False), "stale-feed"),
                                (dict(current=80, maximum=80), "invalid-health")):
            with self.subTest(fault=changes):
                self.gate = TravelSafety(IDENTITY)
                self.step(0, "hold", attacked=True)
                for t in (.5, 1., 1.5, 2.):
                    self.step(t, "hold")
                self.step(2.5, "stop", **changes)
                self.step(3., "stop")
                self.assertEqual(self.gate.reason, reason)
                self.assertEqual(self.gate.resumes, 0)

    def test_lost_feed_and_invalid_clocks_never_count_as_elapsed_quiet(self):
        for tick in (.5, .4, 1.11, 3., True, -1., float("nan"), float("inf"), 10**500):
            with self.subTest(tick=tick):
                self.gate = TravelSafety(IDENTITY)
                self.step(0., "hold", attacked=True)
                self.step(.5, "hold")
                self.step(tick, "stop")
                self.assertEqual(self.gate.reason, "stale-feed")
                self.step(.55, "stop")

    def test_no_unknown_flags_malformed_health_or_missing_observation(self):
        for name in ("attacked", "combat", "dead", "stop", "released", "fresh", "target"):
            for value in (0, 1, None):
                with self.subTest(field=name, value=value):
                    self.assertEqual(TravelSafety(IDENTITY).update(replace(CLEAR, **{name: value})), "stop")
        for current, maximum in ((101, 100), (-1, 100), (1, 0), (True, True), (100., 100), (1, None)):
            self.assertEqual(TravelSafety(IDENTITY).update(
                replace(CLEAR, current=current, maximum=maximum)), "stop")
        self.assertEqual(self.gate.update(None), "stop")
        self.step(.1, "stop")

    def test_sample_is_immutable_and_configuration_must_be_valid(self):
        with self.assertRaises(FrozenInstanceError):
            CLEAR.stop = True
        for token in ("", " ", " bad", None, 1):
            with self.assertRaises(ValueError):
                TravelSafety(token)
        for options in (dict(quiet_seconds=0), dict(quiet_seconds=True), dict(max_wait_seconds=2),
                        dict(max_wait_seconds=float("inf")), dict(max_gap_seconds=-.1)):
            with self.assertRaises(ValueError):
                TravelSafety(IDENTITY, **options)
