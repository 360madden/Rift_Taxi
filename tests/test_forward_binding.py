"""Exercise the build-1179 W diagnostic's scene-to-release binding offline.

The real standalone capture formatter produces each receipt from synthetic
actor, matrix and Havok data. Temporary files exercise the pinned preflight
input. The clock, desktop, release worker, key states and sender are fakes,
including for cases that request physical mode. No process or device is opened.
"""
from contextlib import redirect_stderr
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi.cli import main
from rift_taxi.owned_havok import HAVOK_BUILD, OwnedHavokCandidate
from rift_taxi.release_supervisor import ReleaseLeasePin
from rift_taxi.turn_probe import TurnProbeRefused, run_forward_probe
from test_native_capture import CaptureFixture, EXE
from test_turn_probe import FakeClock, FakeReader, FakeSender, FakeWorker


# Both the baseline and all one-pointer replacements are individually valid.
# The regression concerns continuity of the chain within one unchanged OS epoch.
IDENTITY_BASIS = (1, 0, 0, 0, 1, 0, 0, 0, 1)
MATRIX_WORDS = struct.unpack("<9I", struct.pack("<9f", *IDENTITY_BASIS))
BINDING = OwnedHavokCandidate(
    0x10000, 0x20000, 0x30000, 0x40000, 0x50000, 0x60000,
    struct.unpack("<16I", struct.pack("<16f", 1, 0, 0, 0, 0, 1, 0, 0,
                                     0, 0, 1, 0, 4, 5, 6, 0)),
)
REFUSAL = (ValueError, TurnProbeRefused)


class ForwardBindingTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = FakeClock()
        self.sender = FakeSender()
        self.events = []
        self.worker = None
        self.capture_count = 0
        self.binding_by_read = {}
        self.capture_delays = {}
        self.capture_clock_offsets = {}
        self.renew_delay = 0.
        fixture = CaptureFixture()
        surface = fixture.windows[0]
        self.pin = ReleaseLeasePin(surface.host, surface.pid, surface.start_utc_ticks,
                                   surface.window_handle, EXE, HAVOK_BUILD)
        self.owner = fixture.result.owner_key
        self.binding_path = self.directory / "binding.json"
        receipt = self.document(BINDING, 99., include_matrix_candidate=True,
                                include_owned_havok_candidate=True)
        self.binding_sha256 = self.write_binding(receipt)

    def document(self, binding, at, *, read_start=None, **options):
        """Use injected one-shot capture to build the report shape used by the CLI."""
        fixture = CaptureFixture()
        bracket_start = at if read_start is None else read_start
        fixture.windows = [replace(fixture.windows[0], observed_monotonic_s=bracket_start - .001),
                           replace(fixture.windows[1], observed_monotonic_s=at + .001)]
        fixture.matrix = replace(fixture.matrix, position_secondary_raw_bits=MATRIX_WORDS,
                                 actor_raw_bits=MATRIX_WORDS, position_planar_angle_degrees_candidate=0.,
                                 actor_planar_angle_degrees_candidate=0.,
                                 position_primary_raw_bits=MATRIX_WORDS)
        fixture.result = replace(fixture.result, observed_monotonic_s=at,
                                 native_read_started_monotonic_s=read_start)
        decode = fixture.decode
        fixture.decode = lambda session, **kwargs: replace(
            decode(session, **kwargs),
            owned_havok_candidate=binding if kwargs.get("include_owned_havok_candidate") else None,
        )
        return fixture.capture(**options)

    def write_binding(self, receipt):
        data = (json.dumps(receipt) + "\n").encode("utf-8")
        self.binding_path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def inspect(self, pid, **options):
        window = CaptureFixture().windows[0]
        self.assertEqual(pid, window.pid)
        self.assertTrue(options["require_foreground"])
        return replace(window, observed_monotonic_s=self.clock())

    def capture(self, **kwargs):
        # Capture numbers identify the initial, pre-DOWN, after and settled reads.
        self.capture_count += 1
        self.events.append(("capture", self.capture_count))
        self.assertEqual(kwargs["pid"], self.pin.pid)
        self.assertEqual(kwargs["window_handle"], self.pin.hwnd)
        read_start = self.clock()
        self.clock.sleep(self.capture_delays.get(self.capture_count, .005))
        observed = self.clock() + self.capture_clock_offsets.get(self.capture_count, 0.)
        return self.document(
            self.binding_by_read.get(self.capture_count, BINDING), observed, read_start=read_start,
            include_matrix_candidate=kwargs["include_matrix_candidate"],
            include_owned_havok_candidate=kwargs.get("include_owned_havok_candidate", False),
        )

    def start_release(self, pin, **kwargs):
        """Record the real request order while replacing independent OS effects."""
        self.assertEqual(pin, self.pin)
        events = self.events
        clock = self.clock
        renew_delay = self.renew_delay

        class RecordingWorker(FakeWorker):
            def reserve(self, key):
                events.append(("reserve", key))
                return super().reserve(key)

            def renew(self):
                events.append(("renew", None))
                clock.sleep(renew_delay)
                return super().renew()

        self.worker = RecordingWorker(dry_run=kwargs["dry_run"], clock=self.clock)
        return self.worker

    def forward(self, **overrides):
        options = {
            "pin": self.pin, "expected_owner_key": self.owner, "hold_ms": 100,
            "audit_path": str(self.directory / "release.jsonl"),
            "scene_image_sha256": "b" * 64, "dry_run": False,
            "inspect": self.inspect, "capture": self.capture, "key_factory": FakeReader,
            "sender_factory": lambda: self.sender, "release_start": self.start_release,
            "clock": self.clock, "sleeper": self.clock.sleep,
            "binding_report": str(self.binding_path), "binding_sha256": self.binding_sha256,
        }
        options.update(overrides)
        return run_forward_probe(**options)

    def test_physical_build_1179_refuses_without_independent_binding(self):
        with self.assertRaises(REFUSAL):
            self.forward(binding_report=None, binding_sha256=None)
        self.assertEqual(self.capture_count, 0)
        self.assertIsNone(self.worker)
        self.assertEqual(self.sender.events, [])

    def test_preflight_requires_foreground_bracket_from_the_captured_scene(self):
        receipt = json.loads(self.binding_path.read_bytes())
        receipt["process"]["foregroundAtStartAndEnd"] = False
        with self.assertRaises(REFUSAL):
            self.forward(binding_sha256=self.write_binding(receipt))
        self.assertEqual(self.capture_count, 0)
        self.assertIsNone(self.worker)
        self.assertEqual(self.sender.events, [])

    def test_bad_hash_or_wrong_epoch_in_preflight_refuses_before_capture(self):
        # A wrong digest fails even if the file would otherwise be admissible.
        with self.assertRaises(REFUSAL):
            self.forward(binding_sha256="0" * 64)
        with self.assertRaises(REFUSAL):
            self.forward(dry_run=True, binding_sha256=None)
        # A correct digest cannot make a report from a different epoch admissible.
        receipt = json.loads(self.binding_path.read_bytes())
        receipt["process"]["startUtcTicks"] += 1
        with self.assertRaises(REFUSAL):
            self.forward(binding_sha256=self.write_binding(receipt))
        self.assertEqual(self.capture_count, 0)
        self.assertIsNone(self.worker)
        self.assertEqual(self.sender.events, [])

    def test_rebound_entity_already_present_in_initial_capture_refuses_before_reserve(self):
        # Reproduce a reconnect with the same process, character key and world.
        self.binding_by_read[1] = replace(BINDING, entity=0x70000)
        with self.assertRaises(REFUSAL):
            self.forward()
        self.assertEqual(self.events, [("capture", 1)])
        self.assertIsNone(self.worker)
        self.assertEqual(self.sender.events, [])

    def test_each_binding_address_can_veto_down_after_reserve_before_renew(self):
        for field in ("entity", "movement_component", "character", "proxy", "phantom", "world"):
            with self.subTest(field=field):
                self.events.clear()
                self.sender.events.clear()
                self.capture_count = 0
                self.binding_by_read[2] = replace(BINDING, **{field: 0x70000})
                with self.assertRaises(REFUSAL):
                    self.forward()
                self.assertEqual(self.events, [("capture", 1), ("reserve", "W"), ("capture", 2)])
                self.assertNotIn(("W", True), self.sender.events)
                self.assertIn(("stop", None), self.worker.events)
                self.assertEqual(self.worker.keys, set())

    def test_pre_down_observation_that_ages_during_renew_refuses_down(self):
        # Even a successful lease renewal cannot make a stalled observation fresh.
        self.renew_delay = 1.
        with self.assertRaises(TurnProbeRefused):
            self.forward()
        self.assertIn(("renew", None), self.events)
        self.assertNotIn(("W", True), self.sender.events)
        self.assertIn(("stop", None), self.worker.events)

    def test_slow_pre_down_native_read_refuses_even_with_fresh_completion(self):
        # A late validation result cannot re-age any earlier read in the chain.
        # Starting at zero makes the exact 600 ms boundary representable as the
        # same float passed to the clock, independent of the host's uptime.
        for read_delay in (.6, .650):
            with self.subTest(read_delay=read_delay):
                self.clock.time = 0.
                self.capture_count = 0
                self.events.clear()
                self.sender.events.clear()
                self.capture_delays = {1: 0., 2: read_delay}
                with self.assertRaises(TurnProbeRefused):
                    self.forward()
                self.assertIn(("renew", None), self.events)
                self.assertEqual(self.sender.events, [("W", False)])
                self.assertIn(("stop", None), self.worker.events)

    def test_invalid_live_binding_timing_refuses_down_and_stops_release_worker(self):
        # Alter the receipt after generation to exercise the consumer's own
        # timing checks even if the one-shot producer rejects malformed clocks.
        start = "nativeReadStartMonotonicSeconds"
        completion = "observationMonotonicSeconds"
        missing = object()
        for field, value in (
            (start, missing), (completion, missing), (start, None), (start, True),
            (completion, "100.1"), (start, float("nan")),
            (completion, float("inf")), (start, 10**400), (start, 100.02), (start, -.001),
        ):
            with self.subTest(field=field, value=value):
                self.clock.time = 100.
                self.capture_count = 0
                self.events.clear()
                self.sender.events.clear()

                def malformed_capture(**kwargs):
                    document = self.capture(**kwargs)
                    if self.capture_count == 2:
                        if value is missing:
                            del document["candidate"][field]
                        else:
                            document["candidate"][field] = value
                    return document

                with self.assertRaises(TurnProbeRefused):
                    self.forward(capture=malformed_capture)
                self.assertNotIn(("renew", None), self.events)
                self.assertEqual(self.sender.events, [("W", False)])
                self.assertIn(("stop", None), self.worker.events)

    def test_new_preflight_with_malformed_read_start_refuses_before_capture(self):
        # A legacy receipt omits this field. A new, SHA-matching receipt that
        # supplies invalid timing fails even though its addresses still match.
        receipt = json.loads(self.binding_path.read_bytes())
        receipt["candidate"]["nativeReadStartMonotonicSeconds"] = "98.9"
        with self.assertRaises(TurnProbeRefused):
            self.forward(binding_sha256=self.write_binding(receipt))
        self.assertEqual(self.capture_count, 0)
        self.assertIsNone(self.worker)
        self.assertEqual(self.sender.events, [])

    def test_pinned_preflight_timing_identifies_binding_without_authorizing_down(self):
        # Even a correctly timed saved report cannot supply the fresh read
        # that authorizes DOWN. Its new read must still fit the 600 ms budget.
        receipt = self.document(BINDING, 99., read_start=98.99, include_matrix_candidate=True,
                                include_owned_havok_candidate=True)
        digest = self.write_binding(receipt)
        self.capture_delays[2] = .650
        with self.assertRaises(TurnProbeRefused):
            self.forward(binding_sha256=digest)
        self.assertEqual(self.capture_count, 2)
        self.assertEqual(self.sender.events, [("W", False)])

    def test_pre_down_observation_from_the_future_refuses_down(self):
        # The start is in the past, but completion in another clock domain
        # still cannot authorize DOWN.
        self.capture_clock_offsets[2] = .010
        with self.assertRaises(TurnProbeRefused):
            self.forward()
        self.assertIn(("renew", None), self.events)
        self.assertNotIn(("W", True), self.sender.events)
        self.assertIn(("stop", None), self.worker.events)

    def test_rebind_in_either_post_release_read_refuses_after_up(self):
        for ordinal in (3, 4):
            with self.subTest(capture=ordinal):
                self.sender.events.clear()
                self.capture_count = 0
                self.binding_by_read = {ordinal: replace(BINDING, entity=0x70000)}
                with self.assertRaises(REFUSAL):
                    self.forward()
                self.assertEqual(self.sender.events, [("W", True), ("W", False)])
                self.assertEqual(self.capture_count, ordinal)
                self.assertIn(("stop", None), self.worker.events)
                self.assertEqual(self.worker.keys, set())

    def test_pinned_dry_run_rechecks_every_phase_even_if_transform_changes(self):
        # Movement changes transform bytes without replacing any binding address.
        words = BINDING.transform_raw_bits
        self.binding_by_read[3] = replace(BINDING, transform_raw_bits=words[:12] + (0x40E00000,) + words[13:])
        outcome = self.forward(dry_run=True)
        self.assertEqual(self.events, [("capture", 1), ("reserve", "W"), ("capture", 2),
                                       ("renew", None), ("capture", 3), ("capture", 4)])
        self.assertTrue(outcome["dryRun"])
        self.assertFalse(outcome["action"]["inputInjectedByTaxi"])
        self.assertEqual(self.sender.events, [])

    def test_matching_binding_allows_one_fake_physical_pulse_with_source_receipt(self):
        # The saved reference predates this pulse and lacks the native start.
        # Fresh candidates supply their own times for both ends of the read.
        result = self.forward()
        self.assertEqual(self.sender.events, [("W", True), ("W", False)])
        self.assertEqual(result["source"]["bindingPreflight"]["originalSHA256"], self.binding_sha256)
        self.assertEqual(result["candidateBeforeDown"]["ownedHavokEvidence"]["binding"]["entity"], "0x10000")
        for phase in ("candidateBefore", "candidateBeforeDown", "candidateAfter", "candidateSettledAfterRelease"):
            with self.subTest(phase=phase):
                candidate = result[phase]
                self.assertIn("nativeReadStartMonotonicSeconds", candidate)
                self.assertAlmostEqual(candidate["observedMonotonicSeconds"]
                                       - candidate["nativeReadStartMonotonicSeconds"], .005)
        self.assertFalse(result["action"]["gameInputConsumptionVerified"])

    def test_cli_passes_receipt_and_sha_to_actual_probe(self):
        output = self.directory / "probe.json"
        argv = [
            "probe-w-forward", "--pid", str(self.pin.pid), "--start-ticks", str(self.pin.start_utc_ticks),
            "--exe-path", EXE, "--sha256", HAVOK_BUILD, "--hwnd", str(self.pin.hwnd), "--host", "LEGION",
            "--owner-key", str(self.owner), "--scene-image-sha256", "b" * 64,
            "--audit", str(self.directory / "release.jsonl"), "--out", str(output),
            "--binding-report", str(self.binding_path), "--binding-sha256", self.binding_sha256,
        ]

        def inert_probe(**kwargs):
            # Let the actual dry-run gate consume the CLI arguments. Reading the
            # fixture through a mock response would miss a dropped path or hash.
            self.assertEqual(Path(kwargs["binding_report"]), self.binding_path)
            self.assertEqual(kwargs["binding_sha256"], self.binding_sha256)
            return self.forward(**kwargs)

        with patch("rift_taxi.cli.run_forward_probe", side_effect=inert_probe), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(argv), 0, err.getvalue())
        self.assertTrue(json.loads(output.read_bytes())["dryRun"])
        self.assertEqual(self.capture_count, 4)
        self.assertEqual(self.sender.events, [])
