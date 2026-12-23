"""Survey storage can act only on byte-matched files in temporary local folders.

Run python -B -m unittest discover -s tests -p test_survey_storage.py.
The Windows round trip uses the same compression API as the real script.
No actual planner folders, user drafts or private data are read.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from rift_taxi import adventure_layers as atlas
from rift_taxi.contracts import TraceError
from scripts import survey_storage as storage


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class SurveyStorageTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(storage, "LAYERS", root))
        if os.name == "nt":
            try:
                storage.disk._check_volume(root)
            except RuntimeError as error:
                self.skipTest(str(error))
        self.root = root
        base = root / "links"
        (base / "objects/candidate").mkdir(parents=True)
        (base / "terrain").mkdir()
        self.terrain = base / "terrain/terrain.json"
        self.body = base / "objects/256_0.json"
        self.copy = base / "objects/candidate/256_0.json"
        self.index = base / "atlas.json"
        self.terrain.write_bytes(b"1,2,3,4,"*12000)
        self.body.write_bytes(b"5,4,3,2,"*12000)
        self.copy.write_bytes(self.body.read_bytes())
        self.index.write_bytes(json.dumps(dict(schema=atlas.SCHEMA,
            terrainSha256=digest(self.terrain.read_bytes()), tiles=[dict(tileXZ=[256,0],
            objectsSha256=digest(self.body.read_bytes()))])).encode())
        self.enterContext(patch.object(atlas, "LINK_SHA256", digest(self.index.read_bytes())))
        # Avoid dependence on filesystem timestamp granularity.
        self.enterContext(patch.object(storage.time, "time_ns", return_value=time.time_ns()+10**9))

    def test_only_named_pinned_bytes_are_candidates(self):
        self.assertEqual(storage.inventory()["candidateFiles"], 3)
        self.copy.write_bytes(self.terrain.read_bytes())
        (self.root / "draft.json").write_bytes(self.body.read_bytes())
        self.body.with_name("256_256.json").write_bytes(self.body.read_bytes())
        self.assertEqual(storage.inventory()["candidateFiles"], 2)
        # A second directory entry can turn an apparently generated file
        # into a user-facing file. Neither link may be opened for writing.
        os.link(self.body, self.root / "saved.json")
        self.assertEqual(storage.inventory()["candidateFiles"], 1)
        self.index.write_bytes(self.index.read_bytes()+b" ")
        with self.assertRaisesRegex(TraceError, "digest"):
            storage.inventory()

    def test_only_matched_tree_seam_outputs_join_the_inventory(self):
        target = self.root / "landmark-seam-trunks.json"
        target.write_bytes(self.terrain.read_bytes())
        with patch.object(atlas.seam_trunks,"LANDMARK_SHA256",digest(target.read_bytes())):
            self.assertEqual(storage.inventory()["candidateFiles"],4)
            target.write_bytes(self.body.read_bytes())
            self.assertEqual(storage.inventory()["candidateFiles"],3)

    def test_only_matched_bridge_approach_is_included(self):
        target = self.root / atlas.APPROACH_NAME
        target.write_bytes(self.terrain.read_bytes())
        with patch.object(atlas,"APPROACH_SHA256",digest(target.read_bytes())):
            self.assertEqual(storage.inventory()["candidateFiles"],4)
            target.write_bytes(self.body.read_bytes())
            self.assertEqual(storage.inventory()["candidateFiles"],3)

    def test_no_other_source_or_unrelated_copy_is_modified(self):
        if os.name != "nt":
            with self.assertRaisesRegex(RuntimeError,"Windows"):
                storage.inventory(compact=True)
            return
        self.copy.write_bytes(self.terrain.read_bytes())
        paths = (self.index,self.body,self.copy,self.terrain)
        hashes = [digest(p.read_bytes()) for p in paths]
        results = storage.inventory(compact=True)
        self.assertEqual(results["verifiedFiles"], 2)
        self.assertGreater(results["savedBytes"], 0)
        self.assertEqual(hashes,[digest(p.read_bytes()) for p in paths])
        repeated = storage.inventory(compact=True)
        self.assertEqual(repeated["verifiedFiles"], 0)
        self.assertEqual(repeated["alreadyCompressed"], 2)
