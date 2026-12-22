"""Exercise the conservative outline packer using only invented geometry.

Run python -B -m unittest tests.test_pack_zone_outlines from Taxi.
No map files, game installation or sibling tools are required.
"""
from copy import deepcopy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.route_surface import _near_polygon
from scripts import pack_zone_outlines as outlines
from scripts.pack_adventure_objects import encode, sha


def alcove():
    """An invented sloping low wall with two high arms around an empty gap."""
    vertices = [[0,1,0], [64,3,0], [64,4,64], [48,4,64], [48,3,16],
                [32,2,16], [16,3,16], [16,4,64], [0,2,64]]
    # The long edge across Z=0 has no middle vertex at X=32. The outline
    # must still include that edge when tightening the far side at X=32.
    faces = [[0,1,5], [0,5,6], [1,4,5], [0,6,8], [6,7,8], [1,2,4], [2,3,4]]
    return dict(vertices=vertices, faces=faces, offset=17, shape="hkpMoppBvTreeShape",
                kind="strict-shape", bounds=[[0,1,0], [64,4,64]])


def layers(kind="building", *, transpose=False):
    body = alcove()
    if transpose:
        body["vertices"] = [p[::-1] for p in body["vertices"]]
    feature = dict(id="world_0_0.cdr|9@17", name="Gallery", kind=kind,
                   polygon=[[0,0], [64,0], [64,64], [0,64]], ymin=1, ymax=4)
    return (dict(tileXZ=[0, 0], features=[feature]),
            dict(tileXZ=[0, 0], placements=[dict(ordinal=9, bodies=[body])]))


class ProjectionTests(unittest.TestCase):
    def test_separated_pillars_retain_faces_and_the_exterior_opens_only_in_the_gap(self):
        hull = [[0,0], [7,-3], [10,0], [10,10], [7,13], [0,10]]
        points = [[x, y, z] for y, (x, z) in enumerate(hull)]
        faces = [[0,1,2], [3,4,5]]
        polygon = outlines.pillar_gap(hull, points, faces)
        self.assertLess(outlines.area(polygon), outlines.area(hull))
        self.assertFalse(_near_polygon(5, 5, polygon, .5))
        self.assertTrue(_near_polygon(.1, 5, polygon, .01))
        for x, z in hull:
            self.assertTrue(_near_polygon(x, z, polygon, .001))
        outlines.verify_edges(points, faces, polygon, 2)
        # A sloping barrier can pass through the gap without a single
        # vertex in it. Testing vertex elevations or names would miss it.
        joined = faces+[[0,2,3]]
        with self.assertRaisesRegex(ValueError, "no separated"):
            outlines.pillar_gap(hull, points, joined)
        with self.assertRaisesRegex(ValueError, "excludes a source edge"):
            outlines.verify_edges(points, joined, polygon, 2)

    def test_reject_mixing_island_and_landmark_packs(self):
        with self.assertRaisesRegex(ValueError, "select one"):
            outlines.pack(islands=True, landmarks=True)

    def test_choose_smaller_axis_keep_raw_height_and_exact_identity(self):
        for swap, axis in ((False, "x"), (True, "z")):
            with self.subTest(axis=axis):
                layer, source = layers("rock" if swap else "building", transpose=swap)
                before = deepcopy((layer, source))
                (feature, record), = outlines.replacements(layer, source)
                self.assertEqual((layer, source), before)
                original, = layer["features"]
                self.assertEqual(dict(feature, polygon=original["polygon"]), original)
                self.assertEqual(record["axis"], axis)
                self.assertEqual(record["triangles"], 7)
                self.assertEqual(record["id"], original["id"])
                self.assertEqual(record["originalSha256"], sha(encode(original)))
                body = source["placements"][0]["bodies"][0]
                self.assertEqual(record["meshSha256"], sha(encode([body["vertices"], body["faces"]])))
                poly = feature["polygon"]
                self.assertEqual(outlines.area(poly), 3328)
                self.assertTrue(_near_polygon(8, 8, poly, 0))
                x, z = (52, 32) if swap else (32, 52)
                self.assertFalse(_near_polygon(x, z, poly, 0))

    def test_vertices_alone_do_not_prove_coverage_of_an_edge(self):
        body = alcove()
        points, faces = body["vertices"], body["faces"]
        poly = outlines.silhouette(points, faces, 0)
        outlines.verify_edges(points, faces, poly, 0)
        # A tiny V in the bottom edge cuts away a source segment while
        # leaving every vertex of every triangle inside the polygon.
        poly.insert(1, (32, .00000001))
        self.assertTrue(all(_near_polygon(x, z, poly, 0) for x, y, z in points))
        with self.assertRaisesRegex(ValueError, "excludes a source edge"):
            outlines.verify_edges(points, faces, poly, 0)

    def test_vertical_edges_shared_tips_and_fractional_intersections(self):
        # A sloped outer edge crossing two different stations includes
        # non-dyadic interpolation results on a translated world grid.
        vertices = [[9000., 1, 9000.], [9003., 1, 9001.],
                    [math.nextafter(9001.25, math.inf), 1, 9003.], [9002.25, 1, 9003.]]
        faces = [[0, 1, 2], [1, 3, 2]]
        for axis in (0, 2):
            poly = outlines.silhouette(vertices, faces, axis)
            self.assertEqual(len(set(poly)), len(poly))
            outlines.verify_edges(vertices, faces, poly, axis)
            # Outward lattice rounding may add a minute sliver.
            expected = outlines.area(outlines.objects.hull((x, z) for x, y, z in vertices))
            self.assertAlmostEqual(outlines.area(poly), expected, places=8)
        self.assertIsNone(outlines.silhouette([[1,0,1], [1,1,2], [1,2,3]], [[0,1,2]], 0))

    def test_closed_roof_preserves_interior_and_no_analytic_or_tree_substitution(self):
        layer, source = layers()
        body = source["placements"][0]["bodies"][0]
        # A roof spans the whole recess. Even if elevated it must keep
        # the projected interior covered at the full original height.
        body["faces"].extend([[0, 1, 2], [0, 2, 8]])
        self.assertEqual(list(outlines.replacements(layer, source)), [])
        for kind in ("tree", "trunk", "bound", "bridge", "other"):
            self.assertEqual(list(outlines.replacements(*layers(kind))), [])
        layer, source = layers()
        source["placements"][0]["bodies"][0].update(kind="cylinder")
        self.assertEqual(list(outlines.replacements(layer, source)), [])

    def test_reject_changed_source_height_and_unproven_outline(self):
        layer, source = layers()
        layer["features"][0]["ymax"] = 5
        with self.assertRaisesRegex(ValueError, "disagree"):
            list(outlines.replacements(layer, source))
        with self.assertRaisesRegex(ValueError, "placement tile"):
            list(outlines.replacements(layer, dict(source, tileXZ=[256,0])))
        with patch.object(outlines, "silhouette", return_value=[(0,0), (30,0), (0,30)]):
            with self.assertRaisesRegex(ValueError, "changed outline span"):
                list(outlines.replacements(*layers()))

    def test_tile_budget_and_ties_preserve_original_order(self):
        layer, source = layers()
        placement, = source["placements"]
        feature, = layer["features"]
        placement["bodies"] = [dict(alcove(), offset=n) for n in range(30)]
        layer["features"] = [dict(feature, id=f"world_0_0.cdr|9@{n}") for n in range(30)]
        with patch.object(outlines, "silhouette", wraps=outlines.silhouette) as project:
            rows = list(outlines.replacements(layer, source))
        self.assertEqual(project.call_count, 2*18)
        self.assertEqual([f["id"] for f, record in rows],
                         [f["id"] for f in layer["features"][:6]])

    def test_pin_before_writing_and_read_only_replay(self):
        path = Path(self.enterContext(TemporaryDirectory())).resolve() / "outlines.json"
        raw = encode(dict(features=[next(outlines.replacements(*layers()))[0]]))
        with self.assertRaises(ValueError):
            outlines.publish(path, raw, "0"*64, verify=False)
        self.assertFalse(path.exists())
        outlines.publish(path, raw, sha(raw), verify=False)
        outlines.publish(path, raw, sha(raw), verify=True)
        with self.assertRaises(FileExistsError):
            outlines.publish(path, raw, sha(raw), verify=False)
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed installed"):
            outlines.publish(path, raw, sha(raw), verify=True)
        self.assertEqual(path.read_bytes(), b"changed")

    def test_later_outlines_use_only_their_own_sources_and_nested_pins(self):
        with self.assertRaisesRegex(ValueError, "select one"):
            outlines.pack(links=True, hubs=True)
        with self.assertRaisesRegex(ValueError, "select one"):
            outlines.pack(hubs=True, passages=True)
        for survey in ("link", "hub", "passage"):
            with self.subTest(survey=survey):
                self._check_pack(survey)

    def _check_pack(self, survey):
        layer, doc = layers()
        source_sha = sha(encode(doc))
        index = dict(files={"0_0": dict(rawSha256=source_sha)})
        index_sha = sha(encode(index))
        layer.update(provenance=dict(sourceIndexSha256=index_sha, sourceSha256=source_sha))
        layer_sha = sha(encode(layer))
        atlas = dict(tiles=[dict(tileXZ=[0, 0], objectsSha256=layer_sha)])
        atlas_sha = sha(encode(atlas))
        object_sha = sha(encode([[0, 0, layer_sha]]))
        files = {"atlas.json": atlas, "0_0.json": layer, "index.json": index}
        which = survey.upper()
        root = getattr(outlines.objects, which+"_ROOT")
        selection = {survey+"s": True}

        def read(path, limit, expected):
            self.assertTrue(path.is_relative_to(root))
            raw = encode(files[path.name])
            self.assertEqual(sha(raw), expected)
            return raw

        def inventory(path, pin):
            self.assertEqual(path, root/"objects/source-v2/0_0.json.gz")
            self.assertEqual(pin["rawSha256"], source_sha)
            return doc

        pins = {which+"_INDEX_SHA256": index_sha, which+"_TILES_SHA256": object_sha}
        resources = {which+"_ATLAS_SHA256": atlas_sha, "read": read, "inventory": inventory}
        with patch.multiple(outlines.objects, **pins), patch.multiple(outlines, **resources):
            data = json.loads(outlines.pack(**selection))
            self.assertEqual(len(data["features"]), 1)
            self.assertEqual(data["provenance"][survey+"Sha256"], atlas_sha)
            self.assertEqual(data["provenance"][survey+"ObjectsSha256"], object_sha)
            if survey in ("hub", "passage"):
                self.assertEqual(data["provenance"]["linkSha256"], outlines.LINK_ATLAS_SHA256)
                self.assertEqual(data["provenance"]["linkObjectsSha256"],
                                 outlines.objects.LINK_TILES_SHA256)
            else:
                self.assertNotIn("hubSha256", data["provenance"])
            if survey == "passage":
                self.assertEqual(data["provenance"]["hubSha256"], outlines.HUB_ATLAS_SHA256)
                self.assertEqual(data["provenance"]["hubObjectsSha256"],
                                 outlines.objects.HUB_TILES_SHA256)
            else:
                self.assertNotIn("passageSha256", data["provenance"])
            self.assertTrue(data["provenance"]["STOP"])
            self.assertFalse(data["provenance"]["executionEligible"])
            with patch.object(outlines.objects, which+"_TILES_SHA256", "0"*64):
                with self.assertRaisesRegex(ValueError, "changed object set"):
                    outlines.pack(**selection)


if __name__ == "__main__":
    unittest.main()
