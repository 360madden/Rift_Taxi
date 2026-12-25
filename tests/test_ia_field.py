"""Offline IA field checks with small, invented shapes in source-style XYZ.

Run python -B -m unittest discover -s tests -p test_ia_field.py from Taxi.
The fixtures have known analytical answers. No game files, UI, sibling code
or third-party modules are needed to exercise geometry and motion failures.
"""
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.ia_field.geometry import Field, Surface, Terrain
from scripts.ia_field.watch import body_faces, check_binding


def floor(size=32):
    """Both legitimate diagonals on a flat two-unit mesh, centered on zero."""
    heights = {(x, z): 8. for x in range(-size, size+1, 2) for z in range(-size, size+1, 2)}
    cells = {(x, z): ({(0, 0), (2, 2)} if (x+z) % 4 else {(2, 0), (0, 2)})
             for x, z in heights if x < size and z < size}
    return Terrain(heights, cells)


def wall(x, z0, z1, name="wall", low=8., high=12.):
    """Two vertical zero-thickness faces. A point-only walk tunnels through these."""
    a, b, c, d = (x, low, z0), (x, low, z1), (x, high, z1), (x, high, z0)
    return [Surface(name, (a, b, c)), Surface(name, (a, c, d))]


class SourceTests(unittest.TestCase):
    def test_rejects_changed_body_or_unrelated_terrain_even_if_ids_differ(self):
        # The restored archive and the map-bound review have different
        # index IDs. Require identical inventories AND a terrain hash.
        import copy
        index = dict(schema="riftworld.source-body-index/1", frame="rift-source-xyz",
                     STOP=True, navigationQualified=False, worldCollisionVerified=False,
                     indexId="one", bodies=[{"ordinal": 1}], placements=[],
                     provenance=dict(sourceCensusSha256="123", fullReplaySha256="456"))
        bound = copy.deepcopy(index)
        bound["indexId"] = "two"
        bound["provenance"]["terrainPatches"] = [dict(region="six", geometrySha256="ABC")]
        check_binding(index, bound, "abc")
        for key, value in (("frame", "native"), ("bodies", []), ("placements", [{}]),
                           ("navigationQualified", True), ("worldCollisionVerified", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_binding(dict(index, **{key: value}), bound, "abc")
        with self.assertRaises(ValueError):
            check_binding(index, bound, "def")
        bound["provenance"]["sourceCensusSha256"] = "789"
        with self.assertRaises(ValueError):
            check_binding(index, bound, "abc")

    def test_reads_only_the_pinned_triangle_in_its_declared_space(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "a.obj"
            data = b"v 1 2 3\nv 1 3 3\nv 1 2 7\nf 1 2 3\n"
            path.write_bytes(data)
            mesh = dict(path="a.obj", vertices=3, triangles=1,
                        sha256=hashlib.sha256(data).hexdigest())
            body = dict(kind="strict-shape", mesh=mesh, boundsXYZ=[[1, 2, 3], [1, 3, 7]])
            face, = body_faces(Path(root), body, "a")
            self.assertEqual(face.points, ((1., 2., 3.), (1., 3., 3.), (1., 2., 7.)))
            for change in (dict(triangles=2), dict(vertices=2), dict(path="../a.obj")):
                with self.assertRaises(ValueError):
                    body_faces(Path(root), dict(body, mesh=dict(mesh, **change)), "a")
            with self.assertRaises(ValueError):
                body_faces(Path(root), dict(body, boundsXYZ=[[2, 2, 3], [1, 3, 7]]), "a")
            path.write_bytes(data.replace(b"1 2 3", b"1 2 8"))
            with self.assertRaises(ValueError):
                body_faces(Path(root), body, "a")


class FieldTests(unittest.TestCase):
    def test_uses_both_actual_diagonals_instead_of_bilinear_heights(self):
        # Only the top-right vertex is high. One diagonal crosses it,
        # the opposite split has a flat triangle across the origin.
        h = {(0, 0): 0., (0, 2): 0., (2, 0): 0., (2, 2): 2.}
        main = Terrain(h, {(0, 0): {(2, 0), (0, 2)}})
        other = Terrain(h, {(0, 0): {(0, 0), (2, 2)}})
        for x, z in ((1.5, .25), (.25, 1.5), (1., 1.), (1.75, 1.25)):
            self.assertAlmostEqual(main.height((x, z)), min(x, z))
            self.assertAlmostEqual(other.height((x, z)), max(0., x+z-2.))

    def test_missing_half_or_edge_never_licenses_crossing(self):
        t = floor()
        t.cells[0, 0] = {(0, 0)}
        f = Field(t, [])
        self.assertIsNone(t.height((.2, .3)))
        self.assertEqual(f.blocked((-2., 1.), (4., 1.)), "unknown ground")
        # The centerline misses the incomplete cell. A boot can still overlap it.
        self.assertEqual(f.blocked((-.1, -2.), (-.1, 2.)), "unknown ground")
        self.assertEqual(f.blocked((0., 4.), (40., 4.)), "unknown ground")
        self.assertIsNone(f.blocked((-3., 1.), (-1., 2.)))

    def test_ridge_between_level_endpoints_is_not_a_clear_run(self):
        t = floor()
        for z in range(-32, 33, 2):
            t.heights[0, z] = 11.
        f = Field(t, [])
        self.assertEqual(f.blocked((-5., 1.), (5., 1.)), "grade")
        self.assertIsNone(f.blocked((-1., -4.), (-1., 6.)))

    def test_sweep_catches_a_thin_wall_and_the_round_end_caps(self):
        f = Field(floor(), wall(0., -1., 1.))
        self.assertEqual(f.blocked((-4., .3), (5., .3)), "wall")
        self.assertEqual(f.blocked((-4., 1.25), (4., 1.25)), "wall")
        self.assertIsNone(f.blocked((-4., 1.251), (4., 1.251)))
        self.assertEqual(f.blocked((.12, 1.12), (.12, 1.12)), "wall")
        self.assertIsNone(f.blocked((.19, 1.19), (.19, 1.19)))
        self.assertIsNone(f.blocked((-4., .3), (-.26, .3)))
        self.assertEqual(f.blocked((-.26, .3), (-.24, .3)), "wall")

    def test_walk_and_projectile_have_separate_vertical_clearance(self):
        f = Field(floor(), wall(0., -3., 3., "ledge", high=8.55)
                  + wall(1., -3., 3., "arch", low=10.4))
        a, b = (-2., 0.), (2., 0.)
        self.assertEqual(f.blocked(a, b), "ledge")
        self.assertIsNone(f.blocked((.5, 0.), b))
        self.assertIsNone(f.sight(a, b))
        self.assertEqual(Field(floor(), wall(0., -3., 3.)).sight(a, b), "wall")
        # A high corner does not extend a sloping face all the way to ground.
        slant = Surface("ramp", ((0., 8., 0.), (0., 15., 0.), (0., 15., 7.)))
        self.assertIsNone(Field(floor(), [slant]).blocked((-1., 4.), (1., 4.)))

    def test_footprints_include_surface_interiors_and_box_proxies(self):
        roof = Surface("roof", ((-4., 10., -4.), (4., 10., -4.), (0., 10., 4.)))
        box = Surface.box("core bounds", (5., 7., -1.), (6., 10., 1.))
        f = Field(floor(), [roof, box])
        self.assertEqual(f.blocked((.1, .2), (.1, .2)), "roof")
        self.assertEqual(f.blocked((5.5, 0.), (5.5, .2)), "core bounds")
        self.assertEqual(f.blocked((4., 0.), (5., 0.)), "core bounds")
        self.assertIsNone(f.blocked((6.3, 0.), (8., 0.)))
