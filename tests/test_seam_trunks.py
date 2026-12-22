"""Synthetic two-survey seam. The old tree reaches the newer, lower bank."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi import adventure_layers as atlas, seam_trunks
from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts.pack_adventure_objects import encode, sha
from scripts.pack_seam_trunks import project, targets


def grid(x=256, y=850):
    return dict(xMin=x, zMin=0, rows=129, cols=129, step=2, heights=[y]*129**2)


def tree():
    vertices = [[256.1,851,2.1], [257.1,851,2.1], [256.1,851,3.1]]
    faces = [[0,1,2]]
    return dict(id="older-body", name="Oak", vertices=vertices, faces=faces,
                sha256=sha(encode([vertices, faces])))


def source():
    return dict(bodies=[tree()], footprints=[])


class SeamTrunkTests(unittest.TestCase):
    def test_only_new_real_low_parts_and_no_holes_or_existing_duplicates(self):
        g, layer = grid(), source()
        original = deepcopy(layer)
        (low, receipt), = project(layer, targets([g]))
        self.assertEqual(layer, original)
        self.assertEqual(low["id"], "older-body#trunk-seam-1")
        self.assertEqual(receipt["bodySha256"], tree()["sha256"])
        self.assertEqual(receipt["gridXZ"], [256, 0])
        self.assertEqual((low["kind"], low["ymin"], low["ymax"]), ("trunk", 851, 851))
        self.assertEqual(set(low["polygon"]), {(256.1,2.1), (257.1,2.1), (256.1,3.1)})
        self.assertFalse(list(project(layer, targets([grid(y=820)]))))
        # A supported square above the hole still permits .35 of actor
        # overhang. Removing that cell as well leaves no walking band.
        (edge, _), = project(layer, targets([dict(g, invalidCells=[128])]))
        self.assertAlmostEqual(max(z for x, z in edge["polygon"]), 2.35)
        self.assertFalse(list(project(layer, targets([dict(g, invalidCells=[0,128])]))))
        layer["footprints"].append(dict(low, id="older-body#trunk-1"))
        self.assertFalse(list(project(layer, targets([g]))))

    def test_wide_grid_is_clipped_once_even_when_both_tiles_touch(self):
        g = dict(grid(0), cols=257, heights=[850]*257*129)
        (low, record), = project(source(), targets([g]))
        self.assertEqual(record["gridXZ"], [0, 0])
        self.assertEqual(low["bodyId"], tree()["id"])

    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()

    def _survey(self, name, g, objects, **parents):
        folder = self.folder / name
        for leaf in ("objects", "terrain"):
            (folder / leaf).mkdir(parents=True)
        x = g["xMin"]
        heights = encode(dict(schema="terrain", terrain=[g]))
        (folder / "terrain/terrain.json").write_bytes(heights)
        key = sha(encode(g))
        item = encode(dict(schema="taxi.adventure-objects/1", tileXZ=[x,0],
                           features=[], provenance=dict(terrainSha256=key), **objects))
        (folder / f"objects/{x}_0.json").write_bytes(item)
        row = dict(tileXZ=[x,0], gridSha256=key, extent=[x,0,x+258,256], objectsSha256=sha(item))
        index = encode(dict(schema=atlas.SCHEMA, build=atlas.BUILD, frame=atlas.FRAME,
                            geometrySha256="base", placesSha256="places", treeSha256="trees",
                            terrainSha256=sha(heights), tiles=[row], summary={}, **atlas.OFFLINE, **parents))
        (folder / "atlas.json").write_bytes(index)
        return sha(index)

    def _fixture(self):
        first = self._survey("first", grid(0,860), source())
        second = self._survey("second", grid(), dict(bodies=[], footprints=[]), firstSha256=first)
        self.enterContext(patch.object(atlas, "surveys", return_value=(
            ("first", first, "firstSha256", "first", "terrain"),
            ("second", second, "secondSha256", "second", "terrain"))))
        (feature, record), = project(source(), targets([grid()]))
        proof = dict(source="RiftWorld", frame=atlas.FRAME, build=atlas.BUILD,
                     geometrySha256="base", treeSha256="trees", coverage="partial",
                     firstSha256=first, secondSha256=second, records=[record], **atlas.OFFLINE)
        return dict(schema=seam_trunks.SCHEMA, provenance=proof, features=[feature])

    def _load(self, region=None):
        data = dict(terrain=[], features=[], treeMesh=dict(bodies=[]), treeSha256="trees",
                    alternatingTriangles=True, provenance=dict(bodyTilesXZ=[]))
        atlas.attach(self.folder, data, geometry_sha="base", places_sha="places", region=region)
        return data

    def _install(self, layer):
        raw = encode(layer)
        (self.folder / seam_trunks.FILENAME).write_bytes(raw)
        return patch.object(seam_trunks, "SHA256", sha(raw))

    def test_streaming_retains_cross_border_mesh_and_only_relevant_projection(self):
        layer = self._fixture()
        before = self._load()
        self.assertNotIn("seamTrunksSha256", before)
        self.assertEqual(before["features"], [])
        with self._install(layer):
            full = self._load()
            local = self._load((345,1,346,2))
            self.assertEqual(len(local["terrain"]), 1)
            self.assertEqual(local["features"], full["features"])
            self.assertEqual(local["seamTrunksSha256"], seam_trunks.SHA256)
            self.assertEqual(len(local["features"]), 1)
            self.assertEqual(self._load((0,1,1,2))["features"], [])
        # Cache identity tracks every selected survey, even when the
        # physical mesh was already present in the previous snapshot.
        self.assertNotEqual(RouteSurface._identity(full), RouteSurface._identity(before))
        self.assertEqual(RouteSurface._identity(full), RouteSurface._identity(local))
        for data in (before, full, local):
            self.assertEqual(data["treeMesh"], before["treeMesh"])
            surface = RouteSurface(data)
            with self.assertRaisesRegex(TraceError, "tree older-body"):
                surface.validate_sweep((256.2,850,2.3), (256.2,850,2.3))

    def test_stale_sources_and_missing_mesh_never_publish_a_projection(self):
        layer = self._fixture()
        with self._install(layer):
            (self.folder / seam_trunks.FILENAME).write_bytes(b"changed")
            with self.assertRaisesRegex(TraceError, "digest changed"):
                self._load()
        for key in ("firstSha256", "secondSha256", "geometrySha256", "treeSha256", "STOP"):
            changed = deepcopy(layer)
            changed["provenance"][key] = "stale"
            with self._install(changed), self.assertRaisesRegex(TraceError, "installed surveys"):
                self._load()
        layer["provenance"]["records"][0]["bodySha256"] = "another tree"
        with self._install(layer), self.assertRaisesRegex(TraceError, "seam tree body"):
            self._load((345,1,346,2))

    def test_layer_without_any_parent_is_refused(self):
        with self._install({}), self.assertRaisesRegex(TraceError, "installed surveys"):
            self._load()

    def test_extra_layer_depends_on_the_new_grid_and_preserves_original_ids(self):
        old = self._fixture()
        extra = deepcopy(old)
        low, record = next(project(source(), targets([grid()]), landmarks=True))
        self.assertNotEqual(low["id"], old["features"][0]["id"])
        self.assertEqual(low["bodyId"], old["features"][0]["bodyId"])
        extra["features"] = [low]
        extra["provenance"]["records"] = [record]
        old["provenance"].pop("secondSha256")
        first, second, third = seam_trunks.layers()
        self.assertEqual((first[3], second[3], third[3]), (5, 6, 7))
        island, island_record = next(project(source(), targets([grid()]), islands=True))
        self.assertEqual(island["id"], "older-body#trunk-seam-island-1")
        self.assertEqual(island["bodyId"], low["bodyId"])
        self.assertEqual(island_record, dict(record, id=island["id"]))
        with self.assertRaisesRegex(ValueError, "one seam survey"):
            next(project(source(), targets([grid()]), landmarks=True, islands=True))
        newer = self.folder / second[0]
        raw = encode(extra)
        with self._install(old):
            newer.write_bytes(raw)
            pair = ((first[0], seam_trunks.SHA256, first[2], 1),
                    (second[0], sha(raw), second[2], 2))
            with patch.object(seam_trunks, "layers", return_value=pair):
                data = self._load()
                self.assertEqual(data[first[2]], seam_trunks.SHA256)
                self.assertEqual(data[second[2]], sha(raw))
                self.assertEqual([f["id"] for f in data["features"]],
                                 [old["features"][0]["id"], low["id"]])
                newer.write_bytes(raw+b" ")
                with self.assertRaisesRegex(TraceError, "digest changed"):
                    self._load()
