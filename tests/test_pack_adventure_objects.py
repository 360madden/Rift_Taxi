"""Synthetic tests for the offline, private adventure object packer.

Run python -B -m unittest tests.test_pack_adventure_objects from Taxi.
All geometry is invented. No game installation, retained archive, external
reader or sibling checkout is required. Writes only temporary test files.
"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface
from scripts import pack_adventure_objects as objects


def grid(x=0, z=0):
    """A flat two-unit source lattice under a hypothetical 256-unit tile."""
    return dict(xMin=x, zMin=z, step=2, cols=129, rows=129,
                heights=[10.] * 129**2, invalidCells=[])


def tree():
    """Slanted trunk triangle with its upper two corners above walking height."""
    return dict(kind="strict-shape", shape="hkpMoppBvTreeShape", offset=32,
                vertices=[[1, 9, 1], [3, 15, 1], [1, 15, 3]], faces=[[0, 1, 2]],
                bounds=[[1, 9, 1], [3, 15, 3]])


def source():
    """Translation is already baked into world coordinates. Never add it again."""
    row = dict(name="N_F_MockPineTree_01", xyz=[2, 10, 2], asset="1", ordinal=0,
               matrix=[1, 0, 0, 2, 0, 1, 0, 10, 0, 0, 1, 2, 0, 0, 0, 1],
               status=objects.MATCHED, bodies=[tree()])
    return dict(schema="taxi.adventure-source/1", tileXZ=[0, 0], frame="rift-source-xyz",
                build=objects.BUILD, manifestSha256=objects.MANIFEST, databaseSha256=objects.DATABASE,
                sourceCdr={"sha256": "c"*64}, censusSha256="d"*64,
                assets={"1": {"idPrefix": "f"*16}}, placements=[row], **objects.OFFLINE)


def project(doc):
    return objects.project(doc, (0, 0), objects._bands([grid()]),
                           source_sha="a"*64, terrain_sha="b"*64)


class ObjectProjectionTests(unittest.TestCase):
    def test_low_branch_and_high_crown_use_distinct_geometry(self):
        doc = source()
        original = deepcopy(doc)
        out = project(doc)
        self.assertEqual(doc, original)
        mesh, = out["bodies"]
        shape, = out["features"]
        trunk, = out["footprints"]
        self.assertEqual(shape["kind"], "tree")
        self.assertEqual(shape["id"], mesh["id"])
        self.assertEqual(trunk["bodyId"], mesh["id"])
        self.assertEqual(mesh["vertices"], tree()["vertices"])
        self.assertEqual(mesh["faces"], tree()["faces"])
        self.assertEqual(trunk["ymin"], 10.05)
        self.assertEqual(trunk["ymax"], 12.)
        self.assertLess(max(x for x, z in trunk["polygon"]), 3)
        self.assertTrue(out["provenance"]["STOP"])
        self.assertFalse(out["provenance"]["executionEligible"])
        # Confirm the actual desktop sweep tests the face. The opposite end
        # of the same projected crown is too high for the synthetic actor.
        surface = RouteSurface(dict(terrain=[grid()], features=[shape], treeMesh=out))
        with self.assertRaisesRegex(TraceError, "mapped obstacle tree"):
            surface.validate_sweep((1.25, 10, 1.25), (1.25, 10, 1.25))
        surface.validate_sweep((2.95, 10, 1.04), (2.95, 10, 1.04))

    def test_analytical_tree_body_still_blocks_and_no_anchor_becomes_a_box(self):
        doc = source()
        row, = doc["placements"]
        row["bodies"] = [dict(kind="cylinder", shape="hkpCylinderShape", offset=9,
                              bounds=[[1, 10, 1], [2, 12, 2]])]
        doc["placements"].extend([
            dict(ordinal=1, name="water_chunk_test", xyz=[10, 10, 10], status="no-7318"),
            dict(ordinal=2, name="N_W_sample_lava", xyz=[20, 10, 20], status="empty-7318"),
            dict(ordinal=3, name="Lost pose", xyz=None, status="placement-unresolved")])
        out = project(doc)
        feature, = out["features"]
        self.assertEqual(feature["kind"], "bound")
        self.assertEqual(out["bodies"], [])
        self.assertEqual(out["footprints"], [])
        info = out["provenance"]
        self.assertEqual(len(info["unknowns"]), 3)
        self.assertEqual(info["waterReferences"][0]["xyz"], [10, 10, 10])
        self.assertEqual(info["lavaReferences"][0]["xyz"], [20, 10, 20])
        self.assertEqual(info["representedPlacementCount"], 1)
        with self.assertRaisesRegex(TraceError, "mapped obstacle"):
            RouteSurface(dict(terrain=[grid()], features=[feature])).validate_sweep(
                (1.5, 10, 1.5), (1.5, 10, 1.5))

    def test_display_names_and_unverified_crossings(self):
        for name, expected in [
                ("N_X_Palm_01", "tree"), ("N_X_RootGround_01", "tree"),
                ("N_X_Sapling_02", "tree"), ("N_X_GranitewoodTreeLg", "tree"),
                ("N_X_Poderosa_Pine_01", "tree"), ("N_X_Willow_02", "tree"),
                ("N_P_Mock_Branch_01", "tree"), ("P_X_Branch_01", "bound"),
                ("N_X_Alder_01", "tree"), ("N_X_FallenLog02", "tree"),
                ("N_X_Bare_Pine_02", "tree"), ("N_X_Pine_Clump_01", "tree"),
                ("N_X_Pine_Snow_Bluffs_01", "bound"), ("A_X_Willow_Fence", "building"),
                ("N_X_TreeBridge_01", "bridge"), ("A_X_Footbridge", "bridge"),
                ("P_X_Fence_Fallen", "bound"), ("N_X_Outcrop_Lg", "rock"),
                ("A_X_Tower", "building"), ("A_X_Road_02", "other"),
                ("A_X_Roadblock_02", "building")]:
            with self.subTest(name=name):
                self.assertEqual(objects._kind(name), expected)

    def test_vegetation_and_icicles_are_not_water_level_anchors(self):
        doc = source()
        names = ["N_W_underwater_plant_01", "N_W_mock_icicle_02",
                 "N_W_mock_underwater_ice_01", "N_W_mock_snow_bluffs_01", "N_W_mock_ice_plate_01",
                 "N_W_mock_icepool_01", "N_L_iron_pine_frozen_lake_mock"]
        doc["placements"].extend(dict(ordinal=n, name=name, xyz=[1, 2, 3], status="no-7318")
                                 for n, name in enumerate(names, 1))
        info = project(doc)["provenance"]
        self.assertEqual([row["name"] for row in info["waterReferences"]], names[-2:])
        self.assertEqual([row["name"] for row in info["unknowns"]], names)

    def test_unlabeled_hub_tree_requires_an_independent_tree_asset(self):
        doc = source()
        row = doc["placements"][0]
        row["name"] = "N_D_droughtlands_cat_clawed_02"
        asset = doc["assets"]["1"]
        asset["basename"] = "n_d_mock_cliff.hkx"
        self.assertEqual(project(doc)["features"][0]["kind"], "bound")
        asset["basename"] = "n_d_tree_mock_03.hkx"
        self.assertEqual(project(doc)["features"][0]["kind"], "tree")
        self.assertEqual(project(doc)["bodies"][0]["faces"], tree()["faces"])

    def test_large_cave_budget_does_not_admit_unrelated_or_unpinned_geometry(self):
        body = tree()
        body.update(vertices=[[1, 2, 3]]*11005, faces=[[0, 1, 2]]*21974)
        for label, category in (("mock", "bound"), ("world_4096_4096.cdr|193@192", "tree"),
                                ("world_4096_4096.cdr|193@192", "bound")):
            with self.subTest(label=label, category=category):
                with self.assertRaisesRegex(ValueError, "unexpected large mesh"):
                    objects._geometry(body, label, "Mock", category)

    def test_parent_grid_stride_and_mask_continue_into_the_second_tile(self):
        for cols, rows, x, z in ((257, 129, 256, 0), (129, 257, 0, 256)):
            with self.subTest(cols=cols, rows=rows):
                g = grid()
                # Raise the second half so silently wrapping back to the
                # first 129 samples or rows cannot produce the right answer.
                g.update(cols=cols, rows=rows,
                         heights=[20. if i >= 128 or j >= 128 else 10.
                                  for j in range(rows) for i in range(cols)])
                g["invalidCells"] = [x//2+1 + (cols-1)*(z//2+1)]
                sample = objects._bands([g])
                self.assertEqual(sample(0, 0), (10.05, 12.))
                self.assertEqual(sample(x, z), (20.05, 22.))
                self.assertIsNone(sample(x+2, z+2))
                self.assertIsNone(sample(x+256, z+256))
                self.assertIs(objects._owners([g])[(x, z)][0], g)
                with self.assertRaisesRegex(ValueError, "unique aligned"):
                    objects._bands([g, grid(x, z)])

    def test_masked_neighbors_and_both_diagonals(self):
        g = grid()
        g["heights"][:3] = [10, 14, 12]
        g["heights"][129:132] = [13, 18, 10]
        surface = RouteSurface(dict(terrain=[g]))
        sample = objects._bands([g])
        # Independent comparison with RouteSurface on even and odd cells.
        for x in range(4):
            for z in range(2):
                y = [surface.terrain(i, j) for i in (x, x+1) for j in (z, z+1)]
                self.assertEqual(sample(x, z), (min(y)+.05, max(y)+2.))
        g["invalidCells"] = [1]
        neighbor = grid(256)
        neighbor["heights"] = [12.] * 129**2
        sample = objects._bands([g, neighbor])
        self.assertIsNone(sample(-1, 1))
        self.assertIsNone(sample(2, 1))
        self.assertIsNotNone(sample(1, 1))
        self.assertEqual(sample(255, 1), (10.05, 12.))
        self.assertEqual(sample(256, 1), (12.05, 14.))
        with self.assertRaisesRegex(ValueError, "unique aligned"):
            objects._bands([g, g])

    def test_recovered_faces_have_an_explicit_record_audit(self):
        doc = source()
        body, = doc["placements"][0]["bodies"]
        body.update(kind="raw-record-inspection",
                    inspection=dict(totalRecords=3, zeroAreaOrdinals=[0, 2]))
        out = project(doc)
        self.assertEqual(out["provenance"]["zeroAreaRecordsExcluded"], 2)
        for invalid in ([0], [0, 0], [0, 3], [-1, 2], [0, True]):
            body["inspection"]["zeroAreaOrdinals"] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "record audit"):
                project(doc)

    def test_partial_compound_keeps_unknown_offset_and_all_valid_siblings(self):
        doc = source()
        doc["placements"][0]["bodies"].append(dict(
            kind="unsupported", offset=75, shape="hkpListShape", reason="unknown children"))
        out = project(doc)
        self.assertEqual(len(out["features"]), 1)
        info = out["provenance"]
        self.assertEqual(info["bodyCount"], 2)
        self.assertEqual(info["unsupportedShapeCounts"], {"hkpListShape": 1})
        marker, = info["unknowns"]
        self.assertTrue(marker["id"].endswith("|0@75"))
        self.assertEqual(marker["xyz"], [2, 10, 2])
        self.assertEqual(marker["reason"], "unknown children")

    def test_proxy_requires_control_join_and_stays_identifiable(self):
        doc = source()
        row, = doc["placements"]
        row.update(status="corroborated-lamp", controlCount=3, templateKey=8,
                   reason="unused unknown field")
        row["bodies"][0].update(kind="proxy-bound")
        with patch.object(objects, "LAMP_CONTROL", objects.sha(objects.encode([3, 8, "f"*16]))):
            out = project(doc)
            self.assertEqual(out["features"][0]["kind"], "bound")
            self.assertEqual(len(out["provenance"]["corroboratedBounds"]), 1)
            row["templateKey"] = 9
            with self.assertRaisesRegex(ValueError, "uncorroborated"):
                project(doc)

    def test_reject_corrupted_identity_status_transform_and_topology(self):
        for changes in [dict(tileXZ=[0, 256]), dict(build="another build"), dict(STOP=1),
                        dict(offlineOnly=False), dict(navigationQualified=True),
                        dict(frame="flipped"), dict(manifestSha256="0"*64)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project(dict(source(), **changes))
        for changes in [dict(ordinal=True), dict(xyz=[2, 9, 2]), dict(asset="2"),
                        dict(status="no-7318"), dict(bodies=[tree(), tree()])]:
            doc = source()
            doc["placements"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project(doc)
        for changes in [dict(faces=[[0, 1, 1]]), dict(faces=[[0, 1, 3]]),
                        dict(faces=[[0, 1, True]]), dict(bounds=[[1, 9, 1], [4, 15, 3]]),
                        dict(bounds=[[1, 9, 1], [3, float("nan"), 3]])]:
            doc = source()
            doc["placements"][0]["bodies"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project(doc)


class ObjectPackagingTests(unittest.TestCase):
    def test_hub_tile_uses_all_prior_grid_owners_including_links(self):
        self._check_prior_grids("hub")

    def test_passages_are_separate_and_bind_hub_neighbors(self):
        self._check_prior_grids("passage")

    def test_landmarks_are_separate_and_bind_passage_neighbors(self):
        self._check_prior_grids("landmark")

    def test_islands_are_separate_and_bind_landmark_neighbors(self):
        self._check_prior_grids("island")

    def _check_prior_grids(self, survey):
        which = survey.upper()
        selection = {survey+"s": True}
        index = dict(schema="taxi.adventure-source-index/1", databaseSha256=objects.DATABASE,
                     manifestSha256=objects.MANIFEST, placesSha256=objects.PLACES,
                     files={"0_0": {"rawSha256": "c"*64}})
        grids = {getattr(objects, which+"_ROOT"): [grid()], objects.ROOT: [grid(256)],
                 objects.REGION_ROOT: [grid(512)], objects.LINK_ROOT: [grid(768)]}
        neighbors = [objects.GRIDS_SHA256, objects.REGION_GRIDS_SHA256,
                     objects.CITY_GRIDS_SHA256, objects.LINK_GRIDS_SHA256]
        previous = objects.LINK_ROOT
        if survey in ("passage", "landmark", "island"):
            previous = objects.HUB_ROOT
            grids[previous] = [grid(1280)]
            neighbors.append(objects.HUB_GRIDS_SHA256)
        if survey in ("landmark", "island"):
            previous = objects.PASSAGE_ROOT
            grids[previous] = [grid(1536)]
            neighbors.append(objects.PASSAGE_GRIDS_SHA256)
        if survey == "island":
            previous = objects.LANDMARK_ROOT
            grids[previous] = [grid(1792)]
            neighbors.append(objects.LANDMARK_GRIDS_SHA256)
        with patch.multiple(objects, read=lambda *args: objects.encode(index),
                            inventory=lambda *args: source(), _watch_grids=lambda: [grid(1024)],
                            _terrain=lambda root, *args: grids[root]):
            with self.assertRaisesRegex(ValueError, "select one"):
                list(objects.packed_tiles(links=True, **selection))
            ((tile, raw),) = list(objects.packed_tiles(**selection))
            self.assertEqual(tile, (0, 0))
            info = json.loads(raw)["provenance"]
            self.assertEqual(info["terrainArraySha256"], getattr(objects, which+"_GRIDS_SHA256"))
            self.assertEqual(info["sourceIndexSha256"], getattr(objects, which+"_INDEX_SHA256"))
            self.assertEqual(info["neighborTerrainArraySha256"], neighbors)
            grids[previous] = [grid()]
            with self.assertRaisesRegex(ValueError, "unique aligned"):
                list(objects.packed_tiles(**selection))

    def test_link_branches_clip_against_earlier_grids_without_reissuing_them(self):
        doc = source()
        doc["tileXZ"] = [256, 0]
        row, = doc["placements"]
        row["name"] = "N_P_Mock_Branch_01"
        row["matrix"][3] = row["xyz"][0] = 256
        body, = row["bodies"]
        for point in body["vertices"] + body["bounds"]:
            point[0] += 254
        index = dict(schema="taxi.adventure-source-index/1", databaseSha256=objects.DATABASE,
                     manifestSha256=objects.MANIFEST, placesSha256=objects.PLACES,
                     files={"256_0": {"rawSha256": "b"*64}})
        parent = grid()
        grids = {objects.LINK_ROOT: [grid(256)], objects.ROOT: [parent],
                 objects.REGION_ROOT: [grid(512)]}
        with patch.multiple(objects, read=lambda *args: objects.encode(index),
                            inventory=lambda *args: doc, _watch_grids=lambda: [grid(768)],
                            _terrain=lambda root, *args: grids[root]):
            with self.assertRaisesRegex(ValueError, "select one"):
                list(objects.packed_tiles(links=True, regions=True))
            ((tile, raw),) = list(objects.packed_tiles(links=True))
            self.assertEqual(tile, (256, 0))
            layer = json.loads(raw)
            info = layer["provenance"]
            self.assertEqual(info["terrainArraySha256"], objects.LINK_GRIDS_SHA256)
            self.assertEqual(info["sourceIndexSha256"], objects.LINK_INDEX_SHA256)
            self.assertEqual(info["neighborTerrainArraySha256"],
                             [objects.GRIDS_SHA256, objects.REGION_GRIDS_SHA256,
                              objects.CITY_GRIDS_SHA256])
            reach = 256 - objects.HALF_WIDTH
            self.assertTrue(any(x < reach for f in layer["footprints"] for x, z in f["polygon"]))
            # When the west cell is missing a walking center on the east
            # side can still reach across the seam by one actor half-width.
            # The complete triangle remains available to the actual sweep.
            parent["invalidCells"] = [127, 255]
            changed = json.loads(next(objects.packed_tiles(links=True))[1])
            self.assertEqual(layer["bodies"], changed["bodies"])
            self.assertEqual(min(x for f in changed["footprints"] for x, z in f["polygon"]), reach)

    def test_regions_bind_new_tiles_and_only_missing_city_tiles_to_their_parents(self):
        # One synthetic city parent covers two tiles. Only its eastern
        # half lacks objects. Preserve the digest of the entire parent.
        regional = [grid()]
        city = [dict(grid(256), cols=257, heights=[10.] * (257*129))]
        city[0].pop("invalidCells")
        index = dict(schema="taxi.adventure-source-index/1", databaseSha256=objects.DATABASE,
                     manifestSha256=objects.MANIFEST, placesSha256=objects.PLACES,
                     files={"0_0": {"rawSha256": "b"*64}, "512_0": {"rawSha256": "c"*64}})
        docs = {"index.json": index, "terrain.json": dict(terrain=regional),
                "geometry-extended.json": dict(terrain=city)}

        def read(path, limit, expected):
            return objects.encode(docs[path.name])

        def inventory(path, record):
            tile = [int(n) for n in path.name.split(".")[0].split("_")]
            return dict(source(), tileXZ=tile)

        def digest(value):
            return objects.sha(objects.encode(value))

        with patch.multiple(objects, CITY_TILES=((512, 0),), REGION_GRIDS_SHA256=digest(regional),
                            CITY_GRIDS_SHA256=digest(city), read=read, inventory=inventory):
            products = dict(objects.packed_tiles(regions=True))
            self.assertEqual(list(products), [(0, 0), (512, 0)])
            for tile, parent in zip(products, (regional, city)):
                info = json.loads(products[tile])["provenance"]
                self.assertEqual(info["sourceIndexSha256"], objects.REGION_INDEX_SHA256)
                self.assertEqual(info["terrainArraySha256"], digest(parent))
                self.assertEqual(info["gridSha256"], digest(parent[0]))
                self.assertEqual(info["terrainSha256"], digest(parent[0]))
            city[0]["heights"][0] += 1
            with self.assertRaisesRegex(ValueError, "Watch terrain"):
                list(objects.packed_tiles(regions=True))

    def test_compressed_and_decoded_pins_and_length_are_independent(self):
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        raw = objects.encode(source())
        path = folder / "inventory.json.gz"
        packed = gzip.compress(raw)
        path.write_bytes(packed)
        pins = dict(sha256=objects.sha(packed), size=len(raw), rawSha256=objects.sha(raw))
        self.assertEqual(objects.inventory(path, pins), source())
        for changed in [dict(sha256="0"*64), dict(rawSha256="0"*64),
                        dict(size=len(raw)-1), dict(size=9*objects.MIB)]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                objects.inventory(path, dict(pins, **changed))

    def test_larger_inventory_allowance_is_limited_to_the_specific_tile_and_digest(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        path = root / "7424_6144.json.gz"
        raw = objects.encode(source())
        packed = gzip.compress(raw)
        path.write_bytes(packed)
        other = root / "7424_6400.json.gz"
        other.write_bytes(packed)
        pins = dict(sha256=objects.sha(packed), size=len(raw), rawSha256=objects.sha(raw))
        with patch.object(objects, "HUB_SOURCE", root), patch.object(
                objects, "read", wraps=objects.read) as read:
            objects.inventory(path, pins)
            read.assert_called_with(path, 4*objects.MIB, pins["sha256"])
            with patch.object(objects, "LARGE_INVENTORY_SHA256", pins["sha256"]):
                objects.inventory(other, pins)
                read.assert_called_with(other, 4*objects.MIB, pins["sha256"])
                objects.inventory(path, pins)
                read.assert_called_with(path, 4_743_226, pins["sha256"])
                with self.assertRaisesRegex(ValueError, "inventory size"):
                    objects.inventory(path, dict(pins, size=11_254_302))

    def test_whole_set_preflight_then_byte_exact_read_only_verification(self):
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        products = [((0, 0), b"first"), ((0, 256), b"next")]
        digest = objects.sha(objects.encode([[x, z, objects.sha(raw)] for (x, z), raw in products]))
        # Refuse a reordered selection, a duplicate, or a partial set before
        # creating any files. A wrong final tile must not leave an orphan.
        for invalid in (products[::-1], products[:1], products*2):
            with self.assertRaises(ValueError):
                objects.publish(folder, invalid, digest, verify=False)
            self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual(objects.publish(folder, products, digest, verify=False), (2, 9))
        objects.publish(folder, products, digest, verify=True)
        with self.assertRaises(ValueError):
            objects.publish(folder, products, digest, verify=False)
        path = folder / "0_256.json"
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed object"):
            objects.publish(folder, products, digest, verify=True)
        self.assertEqual(path.read_bytes(), b"changed")
