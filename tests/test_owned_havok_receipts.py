"""Exercise the optional owned-Havok receipt across capture, series, and disk replay.

The process and data come exclusively from injected capture/series harnesses.
The rigid matrix is synthetic, and its distinct mock pointers model one owned
chain. Changing the final pointer while retaining the same owner reproduces
world replacement within a single process epoch.
"""
from copy import deepcopy
from dataclasses import replace
import struct
import unittest

from rift_taxi.native_capture import CandidateCaptureRefused
from rift_taxi.native_series import SeriesUnavailable
from rift_taxi.owned_havok import OwnedHavokCandidate
from rift_taxi.verify_native_series import SeriesAuditRefused, audit_document
from test_native_capture import CaptureFixture
from test_native_series import SeriesHarness
from test_verify_native_series import PIN


def candidate():
    """Model an identity basis and a finite translation in Havok column order."""
    transform = (1,0,0,0, 0,1,0,0, 0,0,1,0, 4,5,6,0)
    words = struct.unpack("<16I", struct.pack("<16f", *transform))
    return OwnedHavokCandidate(0x10000,0x20000,0x30000,0x40000,0x50000,0x60000,words)


def series(*, drift=None):
    """Build the actual series envelope and optionally swap one validated binding."""
    h = SeriesHarness()
    def decode(session, **kwargs):
        raw = h.decode(session, **kwargs)
        value = candidate()
        if drift and h.decodes == 2:
            value = replace(value, **{drift: 0x70000})
        return replace(raw, owned_havok_candidate=value)
    return h.run(decode=decode, include_owned_havok_candidate=True,
                 include_matrix_candidate=False, include_refresh_guard_candidate=False)


class OwnedHavokReceiptTests(unittest.TestCase):
    def test_one_shot_preserves_default_shape_and_requires_requested_evidence(self):
        h = CaptureFixture()
        self.assertNotIn("ownedHavokEvidence", h.capture())
        h = CaptureFixture()
        with self.assertRaises(CandidateCaptureRefused):
            h.capture(include_owned_havok_candidate=True)
        h = CaptureFixture()
        h.result = replace(h.result, owned_havok_candidate=candidate())
        with self.assertRaises(CandidateCaptureRefused):
            h.capture()
        h = CaptureFixture()
        h.result = replace(h.result, owned_havok_candidate=candidate())
        report = h.capture(include_owned_havok_candidate=True)
        self.assertEqual(report["ownedHavokEvidence"], candidate().to_report())
        self.assertIs(report["evidence"]["ownedHavokEvidenceRequested"], True)

    def test_read_and_replay_require_same_full_binding(self):
        report = series()
        payload = candidate().to_report()
        self.assertEqual(audit_document(report, **PIN)["ownedHavokBinding"], payload["binding"])
        for field in ("world", "phantom", "character"):
            with self.subTest(change=field), self.assertRaises(SeriesUnavailable):
                series(drift=field)
            # This alternate payload is independently valid. Only continuity
            # across the original observations detects the changed identity.
            changed = deepcopy(report)
            changed["observations"][1]["ownedHavokEvidence"] = replace(
                candidate(), **{field:0x70000}).to_report()
            with self.subTest(saved_change=field), self.assertRaises(SeriesAuditRefused):
                audit_document(changed, **PIN)

    def test_replay_refuses_missing_unsolicited_or_promoted_evidence(self):
        for mutation in ("missing", "legacy-unsolicited", "disabled-unsolicited", "promoted", "extra"):
            doc = series()
            row = doc["observations"][0]
            if mutation == "missing":
                del row["ownedHavokEvidence"]
            elif mutation == "legacy-unsolicited":
                del doc["optionalEvidenceRequested"]["ownedHavok"]
            elif mutation == "disabled-unsolicited":
                doc["optionalEvidenceRequested"]["ownedHavok"] = False
            elif mutation == "promoted":
                row["ownedHavokEvidence"]["passiveFreshnessVerified"] = True
            else:
                row["ownedHavokEvidence"]["unexpected"] = "extra"
            with self.subTest(mutation=mutation), self.assertRaises(SeriesAuditRefused):
                audit_document(doc, **PIN)
