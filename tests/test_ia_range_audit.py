"""Exercise the offline position/name evidence audit with invented local receipts.

Run through unittest discovery. The fixture writes only to a temporary directory.
No sibling checkout or game required. Distances are hand-checked world coordinates.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.ia_field import range_audit


def bundle(root, label, *, pid=7, minute=0, address="8", changed=False):
    """Make one position digest with a repeated location, one missing and one unqueried name."""
    folder = root / label
    folder.mkdir()
    identity = dict(processId=pid, processStartUtcTicks="12", executableSha256="D" * 64)
    base = f"2026-01-01T01:{minute:02}:00."
    owner = dict(identity=identity, selfKey="me")
    origin = dict(x=0, y=0, z=0)
    rows = [
        dict(unitKey=key, entityAddressDecimal=a, positionCandidate=dict(x=x, y=y, z=0),
             completedAtUtc=base + "020Z")
        for key, a, x, y in (("me", "0", 0, 0), ("first", address, 3, 4),
                             ("other", "9", 3, 4), ("far", "10", 120, -50),
                             ("last", "11", 201, 0))
    ]
    pos = dict(**owner, startedAtUtc=base + "000Z", completedAtUtc=base + "025Z",
               selfPositionCandidate=origin, rows=rows, examined=8, unitLimitReached=False)
    names = dict(**owner, startedAtUtc=base + "360Z", completedAtUtc=base + "450Z", rows=[
        dict(unitKey="first", entityAddressDecimal="12" if changed else address, templateKey=14,
             status="raw-candidate", fallbackText="Private name", completedAtUtc=base + "400Z"),
        dict(unitKey="other", entityAddressDecimal="9", templateKey=15,
             status="cache-miss", fallbackText=None, completedAtUtc=base + "440Z")])
    source = {}
    for key, name, data in (("unitPositions", "positions", pos), ("unitNames", "names", names)):
        raw = json.dumps({"observation": data}).encode()
        (folder / f"unit-{name}-native.json").write_bytes(raw)
        source[key] = hashlib.sha256(raw).hexdigest()
    report = dict(schema="rr2-physical-nearby-units/1", host="example", sourceSha256=source,
                  selfKey="me", process=identity, worldIdentityStatus="unavailable",
                  inputSent=False, samples=[
                      dict(unitKey="first", nameCandidate=None if changed else "Private name"),
                      dict(unitKey="other", nameCandidate=None)])
    (folder / "nearby-report.json").write_text(json.dumps(report), encoding="utf-8")
    return folder


class RangeAuditTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)

    def test_horizontal_boundary_does_not_hide_vertical_exclusion(self):
        bundle(self.path, "one")
        out = range_audit.audit(self.path)
        self.assertEqual(out["horizontal"][0]["samples"], 3)
        self.assertEqual(out["spatial"][0]["samples"], 2)
        self.assertEqual(out["spatial"][1]["samples"], 1)
        self.assertEqual(out["horizontal"][0]["xyz"], 2)
        self.assertEqual(out["horizontal"][0]["entities"], 3)
        self.assertEqual(out["height"]["below"]["samples"], 1)
        self.assertEqual(out["all"]["names"], {"named": 1, "missing": 1, "unqueried": 2})
        self.assertEqual(out["past_status_window"], 2)
        self.assertEqual(out["confirmed_objectives"], 0)
        self.assertNotIn("Private name", json.dumps(out))

    def test_repeated_samples_do_not_merge_across_epochs_or_reused_addresses(self):
        bundle(self.path, "z")
        bundle(self.path, "a", minute=1, address="15", changed=True)
        bundle(self.path, "b", pid=9)
        out = range_audit.audit(self.path)
        self.assertEqual(out["sessions"], 2)
        self.assertEqual(out["all"]["samples"], 12)
        self.assertEqual(out["all"]["keys"], 8)
        self.assertEqual(out["all"]["entities"], 9)
        self.assertEqual(out["all"]["names"]["changed"], 1)
        self.assertEqual(out["revisit"]["over_30s"]["samples"], 3)

    def test_duplicate_digest_or_modified_source_cannot_inflate_coverage(self):
        bundle(self.path, "one")
        other = bundle(self.path, "two")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            range_audit.audit(self.path)
        (other / "unit-positions-native.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "digest"):
            range_audit.audit(self.path)

    def test_foreign_report_owner_cannot_silently_rebind_rows(self):
        path = bundle(self.path, "one") / "nearby-report.json"
        data = json.loads(path.read_bytes())
        data["process"]["processStartUtcTicks"] = "13"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "owner"):
            range_audit.audit(self.path)
