"""Exercise storage checks under an isolated temporary root.

Run python -B -m unittest discover -s tests -p test_planner_storage.py.
On Windows only a synthetic replay in the temporary folder receives
native compression. These tests never inventory the real report trees.
"""
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import time
import unittest
from unittest.mock import patch

from scripts import planner_storage as storage


_HTML = "<!doctype html><title>Watch · Journey replay</title>".encode() + b"<div>frame</div>" * 12000
_JSON = b'{"classification":"OFFLINE_SIMULATION_ONLY","courseSHA256":"abc","sample":"' + b"x"*90000 + b'"}'
_CSV = (b"policyId,seed,scene,passed,status,reason,contacts,minTrafficClearance,quietSeconds\n"
        + b"sample,42,road,1,ok,clear,0,3,2\n"*3000)


class StorageTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(storage, "_ROOT", root))
        if os.name == "nt":
            try:
                storage._check_volume(root)
            except RuntimeError as error:
                self.skipTest(str(error))
        self.runs = [root / folder / "Trial" for folder in storage._FOLDERS]
        for target in self.runs:
            target.mkdir(parents=True)
        self.report = self.runs[0] / "replay.html"
        self.report.write_bytes(_HTML)

    def inspect(self, *, compact=False):
        # Advance the inventory clock. File birth times remain authentic.
        with patch.object(storage.time, "time_ns", return_value=time.time_ns()+2*storage._MIN_AGE_NS):
            return storage.inventory(compact=compact)["folders"]

    def test_scope_signatures_and_minimum_age(self):
        first, second = self.runs
        (second / "control.json").write_bytes(_JSON)
        (second / "stress.csv").write_bytes(_CSV)
        (first / "watch.json").write_bytes(_JSON)
        (first / "comparison.json").write_bytes(_JSON[:65536])
        (first / "journey.json").write_bytes(b'{"original":true}' + b" "*90000)
        (first / "originals").mkdir()
        (first / "originals" / "replay.html").write_bytes(_HTML)
        (first.parent / "replay.html").write_bytes(_HTML)
        # The actual clock must exclude everything created above.
        result = storage.inventory()
        self.assertEqual(result["mode"], "dry-run")
        self.assertFalse(any(r["candidateFiles"] for r in result["folders"].values()))
        with patch.object(storage, "_compress", create=True, side_effect=AssertionError("unexpected write")):
            a, b = self.inspect().values()
        self.assertEqual((a["candidateFiles"], a["candidateBytes"]), (1, len(_HTML)))
        self.assertEqual((b["candidateFiles"], b["candidateBytes"]), (2, len(_CSV)+len(_JSON)))

    def test_hardlink_and_redirected_run_are_never_eligible(self):
        first, second = self.runs
        (second / "replay.html").hardlink_to(self.report)
        external = storage._ROOT / "elsewhere"
        external.mkdir()
        (external / "replay.html").write_bytes(_HTML)
        link = first / "nested"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(external), str(link))
        else:
            link.symlink_to(external, target_is_directory=True)
        self.assertFalse(any(r["candidateFiles"] for r in self.inspect().values()))

    def test_reject_a_redirect_at_the_shared_artifacts_root(self):
        # Even if both report trees are real, the script must refuse to
        # follow an artifacts junction pointing at another project.
        project = storage._ROOT / "other"
        project.mkdir()
        link = project / "artifacts"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(storage._ROOT / "artifacts"), str(link))
        else:
            link.symlink_to(storage._ROOT / "artifacts", target_is_directory=True)
        with patch.object(storage, "_ROOT", project):
            self.assertTrue(all(row.get("unavailable") for row in self.inspect().values()))

    def test_changed_file_skipped_and_bad_digest_stops_the_batch(self):
        snapshot = self.report.stat()
        self.report.write_bytes(_HTML + b" ")
        totals = dict(candidateFiles=0, candidateBytes=0, skipped=0)
        cutoff = time.time_ns()+storage._MIN_AGE_NS
        with self.report.open("rb") as stream, patch.object(storage, "_compress", create=True) as compress:
            storage._inspect(stream, self.report, snapshot, cutoff, True, totals)
            compress.assert_not_called()
            self.assertEqual(totals["skipped"], 1)
            with patch.object(storage, "_digest", side_effect=[b"before", b"after"]):
                with self.assertRaisesRegex(RuntimeError, "integrity"):
                    storage._inspect(stream, self.report, self.report.stat(), cutoff, True, totals)
            compress.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "requires NTFS")
    def test_exclusive_verified_ntfs_compression_is_idempotent(self):
        key = storage._FOLDERS[0]
        with self.report.open("rb"):
            self.assertEqual(self.inspect(compact=True)[key]["verifiedFiles"], 0)
        self.assertGreater(self.inspect()[key]["estimatedSavingsBytes"], 0)
        applied = self.inspect(compact=True)[key]
        self.assertEqual(applied["verifiedFiles"], 1)
        self.assertGreater(applied["savedBytes"], 0)
        self.assertTrue(self.report.stat().st_file_attributes & stat.FILE_ATTRIBUTE_COMPRESSED)
        self.assertEqual(hashlib.sha256(self.report.read_bytes()).digest(), hashlib.sha256(_HTML).digest())
        repeated = self.inspect(compact=True)[key]
        self.assertEqual((repeated["alreadyCompressed"], repeated["verifiedFiles"]), (1, 0))
        self.assertEqual(repeated["existingSavingsBytes"], applied["savedBytes"])
