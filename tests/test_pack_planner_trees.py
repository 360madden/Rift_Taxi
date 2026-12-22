"""Offline tree geometry checks with synthetic positions and temporary OBJ.

Run python -B -m unittest discover -s tests -p test_pack_planner_trees.py.
No access to game files or private maps is needed.
"""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rift_taxi.route_surface import RouteSurface
from scripts.pack_planner_trees import bands, clip, footprints, mesh_body


def surface(*, heights=None, invalid=()):
    return RouteSurface(dict(terrain=[dict(xMin=0, zMin=0, step=2, rows=5, cols=5,
                                           heights=heights or [10.]*25, invalidCells=invalid)]))


def stems():
    """Two thin posts meeting only above walking height.

    The base of each post is buried and its top is above head level.
    Simply filtering mesh vertices would lose both trunks entirely.
    """
    vertices, faces = [], []
    for x in (1,5):
        start = len(vertices)
        for y in (7,16):
            vertices.extend([(x,y,2),(x+1,y,2),(x+1,y,3),(x,y,3)])
        for i in range(4):
            a, b = start+i, start+(i+1)%4
            faces.extend([[a,b,a+4],[b,b+4,a+4]])
    faces.extend([[5,12,13],[5,13,6]])
    return dict(id="sample@1", name="Test tree", vertices=vertices, faces=faces)


class TreePackingTests(unittest.TestCase):
    def test_separate_roots_and_no_canopy_bridge(self):
        sample = stems()
        a, b = footprints(sample, bands(surface()))
        self.assertEqual(a["bodyId"], sample["id"])
        self.assertNotEqual(a["id"], b["id"])
        for part, x in ((a,1),(b,5)):
            self.assertEqual(part["name"], "Test tree")
            self.assertEqual(part["kind"], "trunk")
            self.assertEqual(part["polygon"], [(x,2),(x+1,2),(x+1,3),(x,3)])
            self.assertAlmostEqual(part["ymin"], 10.05)
            self.assertAlmostEqual(part["ymax"], 12.)
        self.assertEqual(sample, stems())

    def test_slope_uses_terrain_extrema_instead_of_a_single_base_height(self):
        # Terrain rises one unit per horizontal unit on X. The high post's
        # standing envelope therefore differs from the low post's.
        ground = surface(heights=[10,12,14,16,18]*5)
        band = bands(ground)
        self.assertEqual(band(4,2), (14.05,17.))
        self.assertIsNone(band(-1,2))
        a, b = footprints(stems(), band)
        self.assertLess(a["ymin"], b["ymin"])
        self.assertGreater(b["ymax"], a["ymax"])

    def test_masked_ground_and_elevated_faces_supply_no_footprints(self):
        missing = bands(surface(invalid=(0,)))
        self.assertIsNone(missing(0,0))
        sample = dict(id="edge", name="Tree", faces=[[0,1,2]],
                      vertices=[(.5,11,.5),(1,11,.5),(1,11,1)])
        self.assertEqual(list(footprints(sample, missing)), [])
        self.assertEqual(len(list(footprints(sample, bands(surface())))), 1)
        sample["vertices"] = [(x,13,z) for x,_,z in sample["vertices"]]
        self.assertEqual(list(footprints(sample, bands(surface()))), [])

    def test_clipping_preserves_closed_face_contact_and_source_geometry(self):
        face = [(0,2,0),(2,2,0),(0,2,2)]
        self.assertTrue(clip(face, [(0,2),(1,2),(0,2)]))
        self.assertEqual(clip(face, [(0,2),(1,1.99),(0,2)]), [])
        self.assertEqual(clip(face, [(1.1,2),(1,2),(1.1,2)]), [])

    def test_mesh_is_pinned_matched_to_its_name_and_keeps_source_winding(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        raw = b"v 1 10 1\nv 2 11 1\nv 1 12 2\nf 1 3 2\n"
        path = root / "triangle.obj"
        path.write_bytes(raw)
        mesh = dict(path=path.name, sha256=hashlib.sha256(raw).hexdigest(), vertices=3, triangles=1)
        item = dict(bodyOffset=9, mesh=mesh, boundsXYZ=[[1,10,1],[2,12,2]])
        placement = dict(placementKey="sample", entityName="A_B_Tree_Ash")
        row = dict(id="sample@9", name="Tree Ash", kind="tree",
                   polygon=[[1,1],[2,1],[1,2]], ymin=10, ymax=12)
        loaded = mesh_body(root, placement, item, row)
        self.assertEqual(loaded["vertices"], [(1,10,1),(2,11,1),(1,12,2)])
        self.assertEqual(loaded["faces"], [[0,2,1]])
        with self.assertRaisesRegex(ValueError, "disagrees"):
            mesh_body(root, placement, item, dict(row,name="Another tree"))
        with self.assertRaisesRegex(ValueError, "escapes"):
            mesh_body(root, placement, dict(item,mesh=dict(mesh,path="../other.obj")), row)
        path.write_bytes(raw.replace(b"1 3 2",b"1 4 2"))
        with self.assertRaisesRegex(ValueError, "changed"):
            mesh_body(root, placement, item, row)
        mesh["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "topology"):
            mesh_body(root, placement, item, row)
