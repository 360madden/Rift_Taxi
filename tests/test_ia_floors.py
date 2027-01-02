"""Offline-only raised surfaces. Synthetic coordinates and miniature pinned tiles."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from rift_taxi.ia import sight_map
from rift_taxi.ia.geometry import Surface
from rift_taxi.ia.link import fingerprint
from rift_taxi.ia.sight import Cell, Scene
from scripts.build_ia_sight import Tile, deposit
from scripts.ia_field import arrivals, floors, terrain_study
from test_ia_arrivals import FIRST, HOME, PRE, Z, journal


def flat(y):
    return Scene(lambda x, z: Cell(y, y, y, y), lambda x, z: ())


def triangle(y):
    return ((1., y, 9.), (9., y, 9.), (1., y, 17.))


def mini_tile(y):
    tile = Tile()
    deposit({(0, 0): tile}, "building", triangle(y))
    return tile.encode(0, 0)


class FloorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.book = self.root/"book"
        self.book.write_text(journal(PRE, FIRST), encoding="utf8")
        layers = patch.object(arrivals, "_layers", return_value={HOME: flat(0), Z: flat(-21)})
        layers.start()
        self.addCleanup(layers.stop)

    def archive(self, **overrides):
        content = mini_tile(-.06)
        doc = dict(schema="taxi.ia-observer-faces/1", frame="rift-source-xyz",
                   build=terrain_study.BUILD, manifest=terrain_study.MANIFEST,
                   templates=sight_map.BUILD, worldCollisionVerified=False, executionEligible=False,
                   tiles=[dict(name="faces-0", zone=Z, basis="candidate", x=0, z=0, size=len(content))])
        doc.update(overrides)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            z.writestr("index.json", json.dumps(doc))
            z.writestr("faces-0", content)
        p = self.root/"objects.zip"
        p.write_bytes(buffer.getvalue())
        change = patch.object(floors, "FACES_SHA256", hashlib.sha256(p.read_bytes()).hexdigest())
        change.start()
        self.addCleanup(change.stop)
        return p

    def test_mismatched_terrain_is_never_overwritten_or_used_for_execution(self):
        proof = floors.review([self.book, self.book], ground="map", faces=self.archive())
        self.assertEqual(proof["journals"], 1)
        self.assertEqual(proof["samples"], 2)
        self.assertEqual(proof["uniquePositions"], 2)
        self.assertFalse(proof["executionEligible"])
        landing, other = sorted(proof["positions"], key=lambda p: p["zone"] != Z)
        self.assertEqual(landing["status"], "observer_mismatch")
        self.assertEqual(landing["terrainOffset"], 21)
        self.assertEqual(landing["feet"], [4, 0, 12])
        hit, = landing["candidates"]
        self.assertEqual((hit["basis"], hit["label"]), ("candidate", "building"))
        self.assertAlmostEqual(hit["offset"], .06)
        self.assertEqual(other["status"], "matched")
        self.assertEqual(other["candidates"], [])
        self.assertEqual(proof["summary"]["withCandidate"], 1)
        for secret in ("secretID", "Demo", str(self.root), "Ridge"):
            self.assertNotIn(secret, json.dumps(proof))

    def test_same_xyz_in_another_zone_or_on_another_floor_cannot_borrow_a_hit(self):
        self.book.write_text(journal(PRE, FIRST, FIRST.replace("y=0", "y=4").replace("at=20", "at=21")),
                             encoding="utf8")
        with patch.object(arrivals, "_layers", return_value={HOME: flat(-21), Z: flat(-21)}):
            result = floors.review([self.book], ground="map", faces=self.archive())
        self.assertEqual(result["uniquePositions"], 3)
        self.assertEqual([p["zone"] for p in result["positions"] if p["candidates"]], [Z])
        self.assertEqual(result["summary"]["unexplained"], 2)

    def test_change_count_and_unique_positions_use_different_keys(self):
        later = FIRST.replace("at=20", "at=21")
        second = self.root/"other"
        second.write_text(journal(FIRST, later), encoding="utf8")
        result = floors.review([self.book, second], ground="map")
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["summary"]["unexplained"], 2)
        self.assertEqual(result["uniquePositions"], 2)
        self.assertEqual(sorted(p["samples"] for p in result["positions"]), [1, 2])

    def test_no_foot_reading_does_not_become_a_marker_position(self):
        self.book.write_text(journal(FIRST.replace("x=4,y=0,z=12,", "")), encoding="utf8")
        result = floors.review([self.book], ground="map")
        self.assertEqual(result["positions"], [])
        self.assertEqual(result["withoutFeet"], 1)

    def test_no_implicit_sight_and_no_object_fallback_for_unknown_zone(self):
        with patch.object(sight_map, "catalog", side_effect=AssertionError("unexpected sight read")), \
                patch.object(arrivals, "_layers", return_value={}):
            result = floors.review([self.book], ground="map", faces=self.archive())
        self.assertEqual({p["status"] for p in result["positions"]}, {"zone_unavailable"})
        self.assertFalse(any(p["candidates"] for p in result["positions"]))

    def test_only_shallow_triangle_hits_at_foot_height_are_candidates(self):
        boundary = Surface("building", triangle(-.12))
        faces = [Surface("tree", triangle(-.04)), Surface("mesh", triangle(-.14)),
                 Surface("mesh", triangle(.04)), Surface.box("bound", (2., -.1, 9.), (8., .1, 13.)),
                 Surface("mesh", ((2., -2., 10.), (6., 2., 10.), (2., -2., 16.))),
                 Surface("mesh", ((10., 0., 10.), (14., 0., 10.), (10., 0., 14.)))]
        self.assertEqual(floors.nearby(faces, (4., 0., 12.)), [])
        item, = floors.nearby(faces + [boundary, boundary], (4., 0., 12.))
        self.assertEqual(item["label"], "building")
        self.assertAlmostEqual(item["offset"], .12)

    def test_only_needed_pinned_legacy_tiles_are_loaded_once(self):
        raw = mini_tile(-.08)
        info = dict(tile=[0, 0], zones=[fingerprint(Z)], bytes=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest())
        self.book.write_text(journal(PRE, FIRST, FIRST.replace("x=4", "x=5").replace("at=20", "at=25")),
                             encoding="utf8")
        with patch.object(sight_map, "catalog", return_value={"tiles": [info]}), \
                patch.object(sight_map, "_tile", return_value=raw) as load:
            report = floors.review([self.book], ground="map", sight=self.root)
        load.assert_called_once_with(self.root, info)
        self.assertEqual(report["summary"]["withCandidate"], 2)
        self.assertEqual({h["basis"] for p in report["positions"] for h in p["candidates"]}, {"legacy"})

    def test_reject_tamper_wrong_metadata_and_nonliteral_journal(self):
        p = self.archive(executionEligible=True)
        with self.assertRaises(ValueError):
            floors.review([self.book], ground="map", faces=p)
        p.write_bytes(b"arbitrary")
        with self.assertRaises(ValueError):
            floors.review([self.book], ground="map", faces=p)
        self.book.write_text("return attack()", encoding="utf8")
        with self.assertRaises(ValueError):
            floors.review([self.book], ground="map")

    def test_missing_cell_never_substitutes_a_close_object_for_terrain(self):
        hole = Scene(lambda x, z: None, lambda x, z: ())
        with patch.object(arrivals, "_layers", return_value={HOME: flat(0), Z: hole}):
            result = floors.review([self.book], ground="map", faces=self.archive())
        other, = (row for row in result["positions"] if row["zone"] == Z)
        self.assertEqual(other["status"], "missing_ground")
        self.assertIsNone(other["terrainOffset"])
        self.assertEqual(other["candidates"], [])
        self.assertEqual(result["summary"]["unexplained"], 1)

    def test_legacy_zone_tag_collision_withholds_both_regions(self):
        info = dict(tile=[0, 0], zones=[123])
        with patch.object(floors, "fingerprint", return_value=123), \
                patch.object(sight_map, "catalog", return_value={"tiles": [info]}), \
                patch.object(sight_map, "_tile", side_effect=AssertionError("tag collision")):
            result = floors.review([self.book], ground="map", sight=self.root)
        self.assertEqual(result["summary"]["withCandidate"], 0)

    def test_multiple_sources_can_match_without_double_counting_or_authority(self):
        raw = mini_tile(-.04)
        info = dict(tile=[0, 0], zones=[fingerprint(Z)])
        with patch.object(sight_map, "catalog", return_value={"tiles": [info]}), \
                patch.object(sight_map, "_tile", return_value=raw):
            result = floors.review([self.book], ground="map", sight=self.root, faces=self.archive())
        self.assertEqual(result["summary"], dict(terrainMatched=1, withCandidate=1, unexplained=0))
        hits, = (p["candidates"] for p in result["positions"] if p["candidates"])
        self.assertEqual({h["basis"] for h in hits}, {"candidate", "legacy"})
        self.assertFalse(result["executionEligible"])
