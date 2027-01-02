"""Offline seam projection tests using only synthetic boxes and temp files.

Run python -B -m unittest discover -s tests -p test_pack_planner_bounds.py.
The source fixture mirrors the inventory counts without any private meshes.
"""
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import pack_planner_bounds as bounds


def scene():
    """Represent multiple bodies per placement plus anchors without shapes."""
    rows = [["watch-mesh", [1, 2, "ignored"], [[1, 2, 3], [4, 5, 6]], 0]]
    for i in range(150):
        shape = "hkpMoppBvTreeShape" if i < 69 else "hkpBoxShape" if i < 126 else "hkpCylinderShape"
        rows.append(["east-mesh" if i < 126 else "east-cylinder", [i % 80, i, shape],
                     [[1, 2, 3], [4, 5, 6]], bounds.MARGIN])
    for i in range(80, 126):
        rows.append(["east-no-7318" if i < 88 else "east-empty-7318",
                     f"world_7168_3072.cdr|{i} shrub", [[1, 2, 3], [1, 2, 3]], 0])
    source = dict(schema="rr2.static-seam/1", STOP=True, inputSent=False, executionEligible=False,
                  navigationQualified=False, worldCollisionVerified=False, rows=rows,
                  sources={"sample_493e8cc897ee7320.bin": "A"*64,
                           "post-update-20261219-legion/assets64.manifest": "B"*64})
    return source, dict(features=[], provenance=dict(frame="rift-source-xyz", buildReview="test"))


class BoundsTests(unittest.TestCase):
    def temporary_root(self):
        # Hosted Windows TEMP can be an alias. Resolve the trusted fixture
        # root before creating any paths the packer must check for redirects.
        return Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_each_body_keeps_both_heights_and_rounds_away_from_the_box(self):
        row = bounds._feature([12, 192, "hkpBoxShape"], [[7168, -2, 3072], [7170, 1, 3074]], bounds.MARGIN)
        self.assertEqual(row["polygon"], [[7167.9499, 3071.9499], [7170.0501, 3071.9499],
                                         [7170.0501, 3074.0501], [7167.9499, 3074.0501]])
        self.assertEqual((row["ymin"], row["ymax"]), (-2.0501, 1.0501))
        self.assertEqual(row["id"], "world_7168_3072.cdr|12@192")

    def test_anchors_and_existing_watch_rows_are_excluded(self):
        layer = bounds._project(*scene())
        self.assertEqual(len(layer["features"]), 150)
        self.assertEqual({p["kind"] for p in layer["features"]}, {"bound"})
        self.assertEqual(layer["provenance"]["placementCount"], 80)
        self.assertEqual(layer["provenance"]["anchorOnlyCount"], 46)
        self.assertTrue(layer["offlineOnly"] and layer["STOP"])
        self.assertFalse(layer["executionEligible"] or layer["worldCollisionVerified"])
        self.assertNotIn("sources", layer)

    def test_refuse_missing_duplicate_or_degenerate_geometry(self):
        for fault in ("missing", "duplicate", "flat", "margin", "collision"):
            source, geometry = scene()
            rows = source["rows"]
            if fault == "missing":
                rows.pop()
            elif fault == "duplicate":
                rows[2] = rows[1]
            elif fault == "flat":
                rows[1][2][1][1] = 2
            elif fault == "margin":
                rows[1][-1] = 0
            else:
                geometry["features"].append(dict(id="world_7168_3072.cdr|0@0"))
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                bounds._project(source, geometry)

    def test_redirected_output_directory_is_refused_before_packing(self):
        root = self.temporary_root()
        real, alias = root / "real", root / "redirect"
        real.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(real), str(alias))
        else:
            alias.symlink_to(real, target_is_directory=True)
        self.enterContext(patch.object(bounds, "TARGET", alias / "east-bounds.json"))
        self.enterContext(patch("sys.argv", ["pack", str(root / "index.json")]))
        errors = self.enterContext(patch("sys.stderr", io.StringIO()))
        with self.assertRaises(SystemExit) as refused:
            bounds.main()
        self.assertEqual(refused.exception.code, 2)
        self.assertIn("redirected bounds layer", errors.getvalue())
        self.assertFalse((real / "east-bounds.json").exists())

    def test_verify_checks_both_inputs_and_never_replaces_a_modified_output(self):
        root = self.temporary_root()
        index, base, target = root/"index.json", root/bounds.GEOMETRY.name, root/"east-bounds.json"
        for path, doc in zip((index, base), scene()):
            path.write_text(json.dumps(doc), encoding="utf-8")
        def digest(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        self.enterContext(patch.multiple(bounds, SOURCE_SHA256=digest(index), GEOMETRY=base,
                                         LAYER_SHA256={base.name: digest(base)}, TARGET=target))
        raw = json.dumps(bounds.pack(index), separators=(",", ":")).encode()
        self.enterContext(patch.object(bounds, "TARGET_SHA256", hashlib.sha256(raw).hexdigest()))
        self.enterContext(patch("sys.stderr", io.StringIO()))
        self.enterContext(patch("sys.stdout", io.StringIO()))
        args = ["pack", str(index)]
        with patch("sys.argv", args):
            bounds.main()
        self.assertEqual(target.read_bytes(), raw)
        with patch("sys.argv", [*args, "--verify"]):
            bounds.main()
            target.write_bytes(b"edited")
            with self.assertRaises(SystemExit):
                bounds.main()
        with patch("sys.argv", args), self.assertRaises(SystemExit):
            bounds.main()
        self.assertEqual(target.read_bytes(), b"edited")
        for path in (base, index):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "changed"):
                bounds.pack(index)
            path.write_bytes(original)
