import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface


def scene():
    vertices = [[0, 4, 0], [4, 4, 0], [4, 4, 4], [0, 4, 4]]
    return dict(
        terrain=[dict(xMin=0, zMin=0, cols=5, rows=5, step=1, heights=[0]*25)],
        features=[dict(kind="bridge", polygon=[v[::2] for v in vertices])],
        deck=dict(center=[[0, 4, 2], [4, 4, 2]],
                  triangles=[vertices[:3], [vertices[i] for i in (0, 2, 3)]]),
        bridgeMesh=dict(bodies=[dict(offset=31472, vertices=vertices,
                                     faces=[[0, 1, 2], [0, 2, 3]])]))


class SurfaceTests(unittest.TestCase):
    def test_support_requires_matching_structure(self):
        data = scene()
        s = RouteSurface(data)
        self.assertEqual(s.terrain(2, 2), 0)
        self.assertEqual(s.height_at(2, 2), 4)
        self.assertIsNone(s.height_at(2, 2.25))
        with self.assertRaisesRegex(TraceError, "wrong-surface"):
            s.profile([(0, 0, 2), (4, 4, 2)])
        data["bridgeMesh"]["bodies"][0]["faces"].pop()
        with self.assertRaisesRegex(TraceError, "mesh"):
            RouteSurface(data)
        del data["bridgeMesh"]
        self.assertIsNone(RouteSurface(data).height_at(2, 2))

    def test_protrusion_between_samples_and_vertical_separation(self):
        data = scene()
        bodies = data["bridgeMesh"]["bodies"]
        for y in (1, 6.1):
            bodies.append(dict(offset=3, vertices=[[2,y,0],[2,y,4],[2,y+1,2]], faces=[[0,1,2]]))
        a,b = (1.55,4,2),(2.45,4,2)
        RouteSurface(data).validate_sweep(a,b)
        bodies.append(dict(offset=12, vertices=[[2,3,0],[2,3,4],[2,7,2]], faces=[[0,1,2]]))
        with self.assertRaisesRegex(TraceError, "bridge obstruction 12/0"):
            RouteSurface(data).validate_sweep(a,b)

    def test_disjoint_triangle_with_overlapping_bounds(self):
        data = scene()
        data["bridgeMesh"]["bodies"].append(
            dict(offset=5, vertices=[[2,4,0],[2,8,2],[2,8,0]], faces=[[0,1,2]]))
        RouteSurface(data).validate_sweep((1.9,4,2),(2.1,4,2))

    def test_grid_hole_inside_short_sweep(self):
        data = scene()
        data["features"] = []
        data["terrain"][0]["invalidCells"] = [5]
        s = RouteSurface(data)
        a,b = (0.8,0,1.2),(1.3,0,0.9)
        with self.assertRaisesRegex(TraceError, "unsupported"):
            s.validate_sweep(a,b)
        with self.assertRaisesRegex(TraceError, "unsupported"):
            s.profile([a,b])

    def test_intersection_with_bank_and_alternating_diagonals(self):
        data = scene()
        data["terrain"][0]["heights"] = [5,3,0,0,0]*5
        profile = RouteSurface(data).profile([(0,5,2),(4,4,2)])
        self.assertIn((.5,4,2), profile)
        data["terrain"][0]["heights"] = [0]*6+[4]+[0]*18
        s = RouteSurface(data)
        self.assertEqual(s.terrain(.25,.25),1)
        self.assertEqual(s.terrain(1.75,.25),1)

    def test_mapped_fence(self):
        data = scene()
        data["features"].append(dict(name="Fence",kind="object",ymin=4,ymax=6,
                                     polygon=[[2,0],[2,4],[2.1,4],[2.1,0]]))
        with self.assertRaisesRegex(TraceError, "mapped obstacle"):
            RouteSurface(data).validate_sweep((1.3,4,2),(1.7,4,2))
