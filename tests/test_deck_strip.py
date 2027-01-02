"""Synthetic tests of the extra bridge. No private map, asset or input.

Run python -B -m unittest discover -s tests -p test_deck_strip.py.
"""
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.deck_strip import DeckStrip, face_height
from rift_taxi.route_surface import RouteSurface
from scripts import pack_obsidian_deck as pack


def scene():
    verts = [[0,4,0],[0,4,4],[4,4,4],[4,4,0]]
    polygon = [p[::2] for p in verts]
    return dict(
        adventureSha256="map", obsidianSha256="strip", waterReviewY=1,
        terrain=[dict(xMin=0,zMin=0,step=2,rows=3,cols=3,heights=[0]*9)],
        features=[dict(id="arch",name="Bridge",kind="bridge",polygon=polygon,outlineOnly=True),
                  dict(id="slab",name="Slab",kind="bound",ymin=0,ymax=8,polygon=polygon)],
        obsidian=dict(z=0,step=.25,rows=[[1,3] for _ in range(16)],proxies=["arch","slab"],
                      triangles=[verts[:3],[verts[0],verts[2],verts[3]]],walls=[]))


class DeckTests(unittest.TestCase):
    def test_height_is_bound_to_local_support_and_prepared_geometry(self):
        data = scene()
        s = RouteSurface(data)
        self.assertEqual(s.height_at(2,2),4)
        self.assertIsNone(s.height_at(1.38,2))  # actor margin leaves surveyed strip
        s.validate_motion((2,4,1),(2,4,1.7))
        with self.assertRaisesRegex(TraceError,"bridge-near"):
            s.validate_footprint((2,4,1),(2,4,1.7))
        with self.assertRaisesRegex(TraceError,"unsupported"):
            s.validate_motion((2,0,1),(2,0,1.7))
        data["obsidianSha256"] = "revised"
        self.assertFalse(s.matches(data))
        del data["obsidian"]
        self.assertIsNone(RouteSurface(data).height_at(2,2))

    def test_walls_trees_and_other_footprints_still_block(self):
        a,b = (2,4,1),(2,4,1.6)
        face = [[2.39,4.1,1],[2.39,5,1],[2.39,5,2]]
        data = scene()
        data["obsidian"]["walls"].append(face)
        with self.assertRaisesRegex(TraceError,"bridge obstruction"):
            RouteSurface(data).validate_motion(a,b)
        data = scene()
        data["features"].append(dict(data["features"][1],id="additional"))
        with self.assertRaisesRegex(TraceError,"mapped obstacle Slab"):
            RouteSurface(data).validate_motion(a,b)
        data = scene()
        data["features"].append(dict(data["features"][0],id="other"))
        self.assertIsNone(RouteSurface(data).height_at(2,1))
        data = scene()
        data["treeMesh"] = dict(bodies=[dict(id="tree",vertices=[[2,4,1],[2,6,1],[2,6,2]],faces=[[0,1,2]])])
        with self.assertRaisesRegex(TraceError,"mapped obstacle tree"):
            RouteSurface(data).validate_motion(a,b)

    def test_diagonal_cannot_cut_an_interior_row_even_when_the_endpoints_fit(self):
        d = scene()["obsidian"]
        d["rows"][8]=[1.5,3]
        strip = DeckStrip(d)
        self.assertTrue(strip.covers(1.6,1.4))
        self.assertTrue(strip.covers(2.2,2.1))
        with self.assertRaisesRegex(TraceError,"outside measured"):
            strip.sweep((1.6,4,1.4),(2.2,4,2.1))

    def test_ramp_and_higher_bank_switch_at_the_exact_intersection(self):
        d = scene()
        for f in d["obsidian"]["triangles"]:
            for p in f:
                p[1] = 4+p[2]*.25
        d["terrain"][0]["heights"] = [4.32]*9
        s = RouteSurface(d)
        profile = s.profile([(2,4.32,1),(2,4.75,3)])
        self.assertTrue(any(abs(q[2]-1.28)<1e-7 for q in profile))
        self.assertAlmostEqual(s.height_at(2,1),4.32)
        self.assertAlmostEqual(s.height_at(2,3),4.75)
        d["terrain"][0]["invalidCells"] = [0]
        self.assertIsNone(RouteSurface(d).height_at(1.7,1.5))

    def test_only_edge_connected_upward_faces_survive(self):
        faces = [tuple(map(tuple,t)) for t in scene()["obsidian"]["triangles"]]
        other = ((4,4,4),(4,4,5),(5,4,5))
        self.assertEqual(pack._largest([*faces,other,other[::-1]]),set(faces))
        self.assertEqual(len(pack._boundary(faces)),4)
        self.assertIsNone(face_height(faces[0],4,1))
        with self.assertRaisesRegex(ValueError,"overlap"):
            pack._boundary([*faces,tuple((x,y+1,z) for x,y,z in faces[0])])
        self.assertFalse(pack._walkable(((0,0,0),(0,1,1),(1,1,1))))

    def test_cell_cannot_bridge_a_wet_gap_exposed_lip_or_steep_bank(self):
        faces = [tuple((x,y+820,z) for x,y,z in t) for t in scene()["obsidian"]["triangles"]]
        edges = pack._boundary(faces)
        wet = lambda x,z: 817
        self.assertEqual(pack._cell(2,2,wet,faces,edges),824)
        self.assertIsNone(pack._cell(.125,2,wet,faces,edges))
        self.assertIsNone(pack._cell(2,2,wet,[],[]))
        self.assertIsNone(pack._cell(2,2,lambda x,z: None,faces,edges))
        self.assertIsNone(pack._cell(2,2,lambda x,z: 830+x,faces,edges))
        self.assertEqual(pack._cell(.125,2,lambda x,z: 825,faces,edges),825)
