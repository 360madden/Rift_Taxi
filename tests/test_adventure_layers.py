"""Offline integration checks for the optional zone atlas.

Run python -B -m unittest discover -s tests -p test_adventure_layers.py.
All trusted digests and geometry are temporary synthetic fixtures. Test
regional streaming against the full map, including an overhanging tree
whose center is in a tile deliberately *outside* the worker's region.
"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi import adventure_layers as atlas
from rift_taxi.contracts import TraceError
from rift_taxi.route_editor import build
from rift_taxi.route_surface import RouteSurface
from scripts import build_adventure_atlas as author


def _raw(value):
    return json.dumps(value, separators=(",", ":")).encode()


def _sha(value):
    return sha256(_raw(value)).hexdigest()


def _grid(x):
    return dict(xMin=x, zMin=0, cols=129, rows=2, heights=[850.]*258, step=2)


def _tree(x):
    key = f"world_{x}_0.cdr|1@1"
    polygon = [[x-.3,.5], [x+.3,.5], [x-.3,1.5]]
    points = [[a,851.,b] for a,b in polygon]
    faces = [[0,1,2]]
    shell = dict(id=key, kind="tree", name="Tree", polygon=polygon, ymin=851., ymax=851.)
    body = dict(id=key, vertices=points, faces=faces, sha256=_sha([points,faces]))
    return dict(schema="taxi.adventure-objects/1", tileXZ=[x,0], bodies=[body],
                features=[shell], footprints=[dict(shell, kind="trunk", id=key+"#trunk-1", bodyId=key)],
                provenance=dict(terrainSha256=_sha(_grid(x))))


def _base():
    return dict(terrain=[_grid(2048)], features=[], alternatingTriangles=True,
                treeMesh=dict(bodies=[]), provenance=dict(bodyTilesXZ=[[2048,0]]),
                treeSha256="trees", boundsSha256="boxes", waterReviewY=820.)


class ZoneLayerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.layers = Path(temp.name).resolve()
        self.root = self.layers / "adventure"
        for name in ("terrain", "objects"):
            (self.root / name).mkdir(parents=True)
        self.grids = [_grid(x) for x in (0,256,1024)]
        terrain = dict(schema="taxi.adventure-terrain/1", terrain=self.grids)
        (self.root / "terrain/terrain.json").write_bytes(_raw(terrain))
        rows = []
        for g in self.grids:
            x = g["xMin"]
            item = _tree(x)
            # Duplicate the same unqualified origin in consecutive
            # inventories. It must not create any collision or ground.
            if x < 512:
                item["provenance"]["unknowns"] = [
                    dict(name="n_tree_bare", status="no-7318", xyz=[254, 855, 1])]
            (self.root / f"objects/{x}_0.json").write_bytes(_raw(item))
            rows.append(dict(tileXZ=[x,0], objectsSha256=_sha(item), gridSha256=_sha(g),
                             extent=[x-.3,0,x+256,256], waterReviewY=880. if x==1024 else None))
        self.index = dict(schema=atlas.SCHEMA, build=atlas.BUILD, frame=atlas.FRAME,
                          geometrySha256="geometry", placesSha256="places", terrainSha256=_sha(terrain),
                          treeSha256="trees", boundsSha256="boxes", waterReviewY=820.,
                          tiles=rows, summary=dict(tiles=3), **atlas.OFFLINE)
        self.pin = patch.object(atlas, "INDEX_SHA256", _sha(self.index))
        self.pin.start()
        self.addCleanup(self.pin.stop)
        (self.root / "atlas.json").write_bytes(_raw(self.index))

    def load(self, region=None, places="places"):
        snapshot = _base()
        atlas.attach(self.layers, snapshot, geometry_sha="geometry", places_sha=places, region=region)
        return snapshot

    def test_region_retains_objects_from_adjoining_ground_without_granting_floor(self):
        full = self.load()
        part = self.load((2,1,10,1))
        self.assertEqual(len(full["terrain"]),4)
        self.assertEqual(len(part["terrain"]),2)
        self.assertEqual(part["adventureSha256"],full["adventureSha256"])
        self.assertEqual(part["provenance"]["partialTilesXZ"],[[0,0],[256,0]])
        self.assertEqual(part["provenance"]["bodyTilesXZ"][0],[2048,0])
        self.assertEqual(full["survey"]["tiles"],3)
        for data in (full,part):
            with self.assertRaisesRegex(TraceError,"tree world_256_0"):
                RouteSurface(data).validate_sweep((255.8,850,1),(255.8,850,1))
        self.assertTrue(RouteSurface(full).possible_water(1030,1))
        self.assertIsNone(RouteSurface(part).terrain(260,1))
        self.assertEqual(RouteSurface(full).terrain(260,1),850.)

    def test_unverified_origin_is_deduplicated_and_only_for_full_map_display(self):
        full = self.load()
        self.assertEqual(full["reviewMarkers"],
                         [dict(kind="tree", name="Unverified tree", xyz=[254, 855, 1])])
        part = self.load((250, 0, 255, 1))
        self.assertNotIn("reviewMarkers", part)
        for data in (full, part):
            surface = RouteSurface(data)
            self.assertEqual(surface.terrain(254, 1), 850.)
            surface.validate_sweep((254, 850, 1), (254, 850, 1))

    def test_out_of_area_files_are_not_parsed_but_cannot_qualify_any_ground(self):
        (self.root / "objects/1024_0.json").write_bytes(b"changed")
        self.assertIsNone(RouteSurface(self.load((0,0,1,1))).height_at(1025,1))
        for region in (None,(1025,1,1040,1)):
            with self.assertRaisesRegex(TraceError,"zone survey digest"):
                self.load(region)

    def test_overlay_cannot_be_enabled_by_an_imported_map_or_a_stale_place_list(self):
        with self.assertRaisesRegex(TraceError,"base map"):
            self.load(places="old")
        with self.assertRaisesRegex(TraceError,"base map"):
            build(layers=self.layers)
        self.index["executionEligible"] = True
        (self.root / "atlas.json").write_bytes(_raw(self.index))
        with self.assertRaisesRegex(TraceError,"digest"):
            self.load()
        with patch.object(atlas, "INDEX_SHA256", _sha(self.index)):
            with self.assertRaisesRegex(TraceError,"base map"):
                self.load()

    def test_missing_overlay_preserves_earlier_installations(self):
        (self.root / "atlas.json").unlink()
        self.assertEqual(self.load(),_base())

    def test_supplemental_objects_fill_old_ground_once_and_require_their_base(self):
        # The city has an original terrain grid. Treat its separate
        # inventory as additional objects, never as a second floor.
        root = self.layers / "regions"
        (root / "objects").mkdir(parents=True)
        (root / "terrain").mkdir()
        layer = dict(schema="taxi.region-terrain/1", terrain=[_grid(1536)])
        (root / "terrain/terrain.json").write_bytes(_raw(layer))
        index = dict(self.index, tiles=[], baseTiles=1, terrainSha256=_sha(layer),
                     adventureSha256=_sha(self.index), summary=dict(tiles=2))
        for x in (1536,2048):
            item = _tree(x)
            (root / f"objects/{x}_0.json").write_bytes(_raw(item))
            index["tiles"].append(dict(tileXZ=[x,0], objectsSha256=_sha(item),
                gridSha256=_sha(_grid(x)), extent=[x-.3,0,x+256,256]))
        (root / "atlas.json").write_bytes(_raw(index))
        with patch.object(atlas, "REGION_SHA256", _sha(index)):
            data = self.load()
            self.assertEqual(data["regionSha256"],_sha(index))
            self.assertEqual(data["regionalSurvey"]["tiles"],2)
            self.assertEqual([g["xMin"] for g in data["terrain"]],[2048,0,256,1024,1536])
            part = self.load((2048,0,2051,1))
            self.assertEqual(len(part["terrain"]),1)
            with self.assertRaisesRegex(TraceError,"tree world_2048_0"):
                RouteSurface(part).validate_sweep((2048,850,1),(2048,850,1))
            (self.root / "atlas.json").unlink()
            with self.assertRaisesRegex(TraceError,"matching adventure"):
                self.load()

    def test_indexer_binds_component_geometry_and_preserves_cross_tile_limb(self):
        obj = _tree(256)
        digest = obj["provenance"]["terrainSha256"]
        obj["provenance"].update(source="RiftWorld", frame=atlas.FRAME, yUp=True, zFlipped=False,
            build=atlas.BUILD, manifestSha256=author.source.MANIFEST, placesSha256=author.source.PLACES,
            tileSize=256, tileXZ=[256,0], gridSha256=digest, terrainArraySha256=author.source.GRIDS,
            coverage="partial", projection=dict(halfWidth=.35,foot=.05,height=2.,squareSize=1),
            marginPolicy="Core shapes except list bounds including child margins",
            treeBodyCount=1, treeTriangleCount=1, trunkCount=1, featureCounts={"tree":1},
            waterReferences=[], **atlas.OFFLINE)
        receipt = author._inspect(obj,(256,0),digest)
        self.assertEqual(receipt["extent"],[255.7,0,512,256])
        with self.assertRaisesRegex(ValueError,"grid"):
            author._inspect(obj,(256,0),"other")
        obj["bodies"][0]["faces"][0][1] = -1
        with self.assertRaisesRegex(ValueError,"invalid survey tree"):
            author._inspect(obj,(256,0),digest)

    def test_link_can_overhang_an_older_grid_but_cannot_change_its_height(self):
        # The regional worker lives on the west side of X=512. Its
        # terrain is from the first survey. A tree from the third one
        # reaches it and must block the same steps as on the full map.
        def extra(folder, schema, x, **parents):
            root = self.layers / folder
            (root / "objects").mkdir(parents=True, exist_ok=True)
            (root / "terrain").mkdir(exist_ok=True)
            layer = dict(schema=schema, terrain=[_grid(x)])
            (root / "terrain/terrain.json").write_bytes(_raw(layer))
            item = _tree(x)
            (root / f"objects/{x}_0.json").write_bytes(_raw(item))
            row = dict(tileXZ=[x,0], objectsSha256=_sha(item), gridSha256=_sha(_grid(x)),
                       extent=[x-.3,0,x+256,256])
            index = dict(self.index, tiles=[row], terrainSha256=_sha(layer),
                         adventureSha256=_sha(self.index), summary=dict(tiles=1), **parents)
            (root / "atlas.json").write_bytes(_raw(index))
            return _sha(index)

        second = extra("regions", "taxi.region-terrain/1", 1536)
        third = extra("links", "taxi.link-terrain/1", 512, regionSha256=second)
        with patch.multiple(atlas, REGION_SHA256=second, LINK_SHA256=third):
            full, part = self.load(), self.load((300,1,302,1))
            for data in (full,part):
                self.assertEqual(data["linkSha256"],third)
                self.assertEqual(data["linkSurvey"],dict(tiles=1))
                surface = RouteSurface(data)
                with self.assertRaisesRegex(TraceError,"tree world_512_0"):
                    surface.validate_sweep((511.8,850,1),(511.8,850,1))
                data["linkSha256"] = "different"
                self.assertFalse(surface.matches(data))
            self.assertIsNone(RouteSurface(part).height_at(516,1))
            self.assertEqual(RouteSurface(full).height_at(516,1),850.)
            # A final hub tile borders an explicitly rejected source.
            # It cannot grant coverage anywhere in that omitted tile.
            omitted = [dict(tileXZ=[1280,0], reason="invalid terrain")]
            fourth = extra("hubs", "taxi.hub-terrain/1", 768, regionSha256=second,
                           linkSha256=third, omittedTiles=omitted)
            with patch.object(atlas,"HUB_SHA256",fourth):
                data = self.load()
                self.assertEqual(data["hubSha256"],fourth)
                self.assertEqual(data["provenance"]["omittedTilesXZ"],[[1280,0]])
                self.assertNotIn([1280,0],data["provenance"]["partialTilesXZ"])
                surface = RouteSurface(data)
                self.assertIsNone(surface.height_at(1290,1))
                self.assertEqual(surface.height_at(780,1),850.)
                data["hubSha256"] = "stale"
                self.assertFalse(surface.matches(data))
                # A passage may add a nearby corridor, but cannot reuse
                # an omitted tile. The explicit rejection takes priority.
                fifth = extra("passages", "taxi.passage-terrain/1", 1280,
                              regionSha256=second, linkSha256=third, hubSha256=fourth)
                with patch.object(atlas, "PASSAGE_SHA256", fifth):
                    with self.assertRaisesRegex(TraceError,"omitted ground"):
                        self.load()
                # Move the synthetic passage to genuinely new ground.
                # Keep an unrelated second omission on the landmark map.
                fifth = extra("passages", "taxi.passage-terrain/1", 1792,
                              regionSha256=second, linkSha256=third, hubSha256=fourth)
                sixth = extra("landmarks","taxi.landmark-terrain/1",2304,regionSha256=second,
                              linkSha256=third,hubSha256=fourth,passageSha256=fifth,
                              omittedTiles=[dict(tileXZ=[2816,0], reason="unresolved objects")])
                with patch.multiple(atlas,PASSAGE_SHA256=fifth,LANDMARK_SHA256=sixth):
                    current = self.load()
                    self.assertEqual(current["provenance"]["omittedTilesXZ"], [[1280,0],[2816,0]])
                    self.assertEqual(current["landmarkSurvey"], dict(tiles=1))
                    surface = RouteSurface(current)
                    self.assertEqual(surface.height_at(2320,1),850.)
                    self.assertIsNone(surface.height_at(2820,1))
                    current["landmarkSha256"] = "stale"
                    self.assertFalse(surface.matches(current))
                    seventh = extra("islands","taxi.island-terrain/1",3072,regionSha256=second,
                                    linkSha256=third,hubSha256=fourth,passageSha256=fifth,
                                    landmarkSha256=sixth)
                    with patch.object(atlas,"ISLAND_SHA256",seventh):
                        latest = self.load()
                        self.assertEqual(latest["islandSurvey"], dict(tiles=1))
                        self.assertEqual(RouteSurface(latest).height_at(3080,1),850.)
                        for key in ("islandSha256","islandOutlineSha256","obsidianSha256"):
                            snapshot = latest.copy()
                            prepared = RouteSurface(snapshot)
                            snapshot[key] = "changed"
                            self.assertFalse(prepared.matches(snapshot))
                    (self.layers / "islands/atlas.json").unlink()
                    (self.layers / "passages/atlas.json").unlink()
                    with self.assertRaisesRegex(TraceError,"matching passage"):
                        self.load()
                prior = self.layers / "links/atlas.json"
                saved = prior.read_bytes()
                prior.unlink()
                with self.assertRaisesRegex(TraceError,"matching link"):
                    self.load()
                prior.write_bytes(saved)
            (self.layers / "regions/atlas.json").unlink()
            with self.assertRaisesRegex(TraceError,"matching regional"):
                self.load()
        with self.assertRaisesRegex(ValueError,"one survey"):
            author.assemble(self.layers, regions=True, links=True)

    def test_pinned_recess_preserves_walls_and_cannot_swap_floor_or_name(self):
        key = "world_0_0.cdr|10@5"
        box = dict(id=key, name="Courtyard", kind="building", ymin=849., ymax=855.,
                   polygon=[[0,0],[5,0],[5,4],[0,4]])
        shape = dict(box, polygon=[[0,0],[5,0],[5,4],[4,4],[4,1],[1,1],[1,4],[0,4]])
        path = self.layers / "zone-outlines.json"
        doc = dict(schema="taxi.zone-outlines/1", features=[shape],
                   provenance=dict(source="RiftWorld", frame=atlas.FRAME, build=atlas.BUILD,
                       coverage="partial", adventureSha256="first", regionSha256="second",
                       records=[dict(id=key, tileXZ=[0,0], originalSha256=_sha(box))], **atlas.OFFLINE))

        def install():
            path.write_bytes(_raw(doc))
            data = dict(_base(), adventureSha256="first", regionSha256="second",
                features=[box.copy()], terrain=[dict(xMin=0,zMin=0,step=1,rows=5,cols=6,heights=[850.]*30)])
            data["provenance"]["partialTilesXZ"] = [[0,0]]
            with patch.object(atlas, "OUTLINE_SHA256", _sha(doc)):
                atlas._outlines(path, data)
            return RouteSurface(data)

        s = install()
        s.validate_sweep((2,850,3),(2.5,850,3))
        # Refinements for new tiles have their own receipt. Even with
        # identical map and object IDs, never install them on older maps.
        extra = dict(doc, provenance=dict(doc["provenance"],linkSha256="third"))
        new_path = self.layers / "link-outlines.json"
        new_path.write_bytes(_raw(extra))
        data = dict(_base(), adventureSha256="first", regionSha256="second", features=[box.copy()])
        data["provenance"]["partialTilesXZ"] = [[0,0]]
        with patch.object(atlas, "LINK_OUTLINE_SHA256", _sha(extra)):
            with self.assertRaisesRegex(TraceError,"installed surveys"):
                atlas._outlines(new_path, data, name="link")
            data["linkSha256"] = "third"
            surface = RouteSurface(data)
            atlas._outlines(new_path, data, name="link")
            self.assertFalse(surface.matches(data))
            self.assertEqual(data["features"], [shape])
            self.assertEqual(data["linkOutlineSha256"], _sha(extra))
        # The last refinement must bind all previous layers and force a
        # new prepared index even when the visible terrain is unchanged.
        latest = dict(extra, provenance=dict(extra["provenance"],hubSha256="fourth"))
        hub_path = self.layers / "hub-outlines.json"
        hub_path.write_bytes(_raw(latest))
        data.update(features=[box.copy()])
        with patch.object(atlas, "HUB_OUTLINE_SHA256", _sha(latest)):
            with self.assertRaisesRegex(TraceError,"installed surveys"):
                atlas._outlines(hub_path, data, name="hub")
            data["hubSha256"] = "fourth"
            surface = RouteSurface(data)
            atlas._outlines(hub_path, data, name="hub")
            self.assertFalse(surface.matches(data))
            self.assertEqual(data["hubOutlineSha256"], _sha(latest))
        with self.assertRaisesRegex(TraceError,"mapped obstacle Courtyard"):
            s.validate_sweep((1.1,850,3),(1.7,850,3))
        for change in (dict(ymin=1010.),dict(name="Decorative"),dict(kind="other")):
            doc["features"] = [dict(shape,**change)]
            with self.assertRaisesRegex(TraceError,"original object"):
                install()
