"""Offline synthetic coverage for grid, deck and swept-motion checks.

Run python -B -m unittest discover -s tests -p test_route_surface.py.
All geometry is in memory. No installed map or game session is needed.
"""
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
    def test_unknown_bridge_cannot_inherit_the_watch_bank_exceptions(self):
        # Same centerline much further east, directly over measured land.
        # Catch even a narrow slice across a bucket edge on a short step.
        data = scene()
        data["terrain"].append(dict(xMin=31,zMin=1,step=1,cols=3,rows=3,heights=[0]*9))
        data["features"].append(dict(kind="bridge", outlineOnly=True,
            polygon=[[32.02,1],[32.04,1],[32.04,3],[32.02,3]]))
        s = RouteSurface(data)
        self.assertIsNone(s.height_at(32.03,2))
        self.assertEqual(s.height_at(2,2),4)
        self.assertEqual(s.height_at(32.2,2),0)
        with self.assertRaisesRegex(TraceError, "unsupported"):
            s.validate_sweep((31.5,0,2),(32.2,0,2))

    def test_local_lake_cutoff_does_not_flood_the_adjacent_grid(self):
        # The same low ground may be dry in the neighboring region. Be
        # conservative at the exact divide regardless of source order.
        grids = [dict(xMin=x,zMin=0,step=2,rows=2,cols=2,heights=[850.]*4) for x in (254,256,258)]
        grids[1]["waterReviewY"] = 880.
        for order in (grids, list(reversed(grids))):
            s = RouteSurface(dict(terrain=order,waterReviewY=820.))
            self.assertEqual(s.height_at(255.9,0.),850.)
            self.assertEqual(s.height_at(258.1,0.),850.)
            for x in (256.,257.5,258.):
                self.assertTrue(s.possible_water(x,1.))
                self.assertIsNone(s.height_at(x,1.))
            with self.assertRaisesRegex(TraceError, "possible-water"):
                s.profile([(255.,850.,1.),(259.,850.,1.)])

    def test_bed_is_not_walking_support_but_deck_above_it_is(self):
        data = scene()
        data["waterReviewY"] = 1
        surface = RouteSurface(data)
        self.assertEqual(surface.terrain(2, 2), 0)
        self.assertEqual(surface.height_at(2, 2), 4)
        self.assertFalse(surface.possible_water(2, 2))
        surface.validate_sweep((1,4,2), (2,4,2))
        # A low-lying deck would not be sufficient either.
        data["waterReviewY"] = 4
        self.assertIsNone(RouteSurface(data).height_at(2, 2))

    def test_short_submerged_dip_between_dry_waypoints(self):
        # Both dry ends and the intermediate probes stay inside the
        # support tolerance. Only the exact center reaches water level.
        grid = dict(xMin=0,zMin=0,step=1,rows=2,cols=3,heights=[1.1,1,1.1]*2)
        s = RouteSurface(dict(terrain=[grid],waterReviewY=1))
        self.assertEqual(s.terrain(1, .5), 1)
        self.assertEqual(s.height_at(0, .5), 1.1)
        self.assertTrue(s.possible_water(1, .5))
        self.assertFalse(s.possible_water(3, .5))
        with self.assertRaisesRegex(TraceError, "possible-water"):
            s.profile([(0,1.1,.5),(2,1.1,.5)])
        with self.assertRaisesRegex(TraceError, "possible-water"):
            s.validate_sweep((.5,1.05,.5),(1.5,1.05,.5))
        self.assertEqual(RouteSurface(dict(terrain=[grid])).height_at(1, .5),1)

    def test_local_grids_share_a_boundary_and_preserve_their_holes(self):
        # Coordinates on an edge can legitimately come from the previous
        # tile if the adjacent cell is missing. A gap must stay unknown.
        tiles = [dict(xMin=x,zMin=254,step=2,rows=3,cols=2,heights=[h]*6)
                 for x,h in ((254,1.),(256,2.),(1024,3.),(-2,4.))]
        tiles[1]["invalidCells"] = [0]
        s = RouteSurface({"terrain":tiles})
        self.assertEqual(s.terrain(256,255),1.)
        self.assertEqual(s.terrain(256,256),1.)
        self.assertEqual(s.terrain(257,256),2.)
        self.assertIsNone(s.terrain(257,255))
        self.assertEqual(s.terrain(0,258),4.)
        self.assertEqual(s.terrain(1025,257),3.)
        self.assertIsNone(s.terrain(960,255))
        self.assertEqual(s._cuts((254,1,254),(258,2,258)),[0.,.25,.5,.75,1.])

    def test_sweeping_empty_ground_does_not_grow_the_object_index(self):
        grid = dict(xMin=0,zMin=0,step=2,rows=2,cols=257,heights=[10.]*514)
        s = RouteSurface({"terrain":[grid]})
        for x in range(511):
            s.validate_sweep((x,10.,0.), (x+.2,10.,0.))
        self.assertFalse(s.objects or s.structures)

    def test_tree_finds_a_low_limb_between_steps_but_clears_the_crown(self):
        # Two disconnected triangles have a large combined outline. Only
        # the independently measured low face can impede ground movement.
        canopy = [[0,4,0], [4,4,0], [2,6,4]]
        branch = [[2,1,0],[2,1,1],[2,2,.5]]
        body = dict(id="sapling", vertices=canopy+branch, faces=[[0,1,2],[3,4,5]])
        data = dict(terrain=scene()["terrain"], treeMesh=dict(bodies=[body]))
        surface = RouteSurface(data)
        a,b = (1.55,0,.5),(2.45,0,.5)
        surface.validate_sweep(a,a)
        surface.validate_sweep(b,b)
        surface.validate_sweep((1.55,0,1.6),(2.45,0,1.6))
        for start,end in ((a,b),(b,a)):
            with self.assertRaisesRegex(TraceError, "mapped obstacle tree sapling"):
                surface.validate_sweep(start,end)
        self.assertEqual(len(surface.tree_faces),1)

    def test_raised_roots_respect_head_height_and_cross_tile_edges(self):
        # The midpoint and tree lie on opposite sides of an 8-unit index
        # boundary. The ground query must still find the touching triangle.
        grid = dict(xMin=6,zMin=0,rows=5,cols=5,step=1,heights=[0]*25)
        def tree(y):
            body = dict(id="root", vertices=[[8.1,y,1],[8.1,y,3],[8.1,y+1,2]], faces=[[0,1,2]])
            return RouteSurface(dict(terrain=[grid],treeMesh=dict(bodies=[body])))
        a,b = (7.3,0,2),(8.2,0,2)
        tree(2.01).validate_sweep(a,b)
        with self.assertRaisesRegex(TraceError, "mapped obstacle tree root"):
            tree(2.).validate_sweep(a,b)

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

    def test_grade_checked_between_cuts_not_averaged_over_the_step(self):
        # A face climbs at 100% for z < x < 1, between a diagonal and a
        # grid edge. Even the complete step rises less than the 0.10-unit
        # support allowance. Descents and very short clips count too.
        grid = scene()["terrain"][0]
        grid["heights"] = [0,1,1,1,1]+[0]*20
        s = RouteSurface({"terrain":[grid]})
        for z in (.95, 1.-2e-7):
            a,b = (.72,0.,z),(1.24,1.-z,z)
            for first,last in ((a,b),(b,a)):
                with self.subTest(z=z, first=first), self.assertRaisesRegex(TraceError, "excessive-sweep-grade"):
                    s.validate_sweep(first,last)

    def test_grade_uses_actual_ground_even_with_measured_height_offset(self):
        # The 50% boundary is allowed. A rounded starting height within
        # support tolerance must not manufacture or conceal a steep grade.
        grid = scene()["terrain"][0]
        grid["heights"] = [870.+x*.5 for x in range(5)]*5
        s = RouteSurface({"terrain":[grid]})
        a,b = (.91,870.455-.08,.99999999),(1.17,870.585,.99999999)
        s.validate_sweep(a,b)
        s.validate_sweep(b,a)
        s.validate_sweep(a,a)
        grid["heights"] = [870.+x*.50001 for x in range(5)]*5
        with self.assertRaisesRegex(TraceError, "excessive-sweep-grade"):
            s.validate_sweep((.91,870.455+.08,.99999999),b)

    def test_sweep_measures_the_deck_and_ignores_a_steep_floor_below_it(self):
        data = scene()
        data["terrain"][0]["heights"] = [0,2,0,2,0]*5
        RouteSurface(data).validate_sweep((.8,4,2),(1.2,4,2))
        # These shared deck/mesh vertices now describe y=4+x.
        for vertex in data["bridgeMesh"]["bodies"][0]["vertices"]:
            vertex[1] += vertex[0]
        with self.assertRaisesRegex(TraceError, "excessive-sweep-grade"):
            RouteSurface(data).validate_sweep((.8,4.8,2),(1.2,5.2,2))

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

    def test_bound_elevation_relative_to_the_walkable_floor(self):
        # Overlapping XZ is insufficient. The actor crosses this box on
        # the deck, clear of objects in the river or far above their head.
        data = scene()
        prop = dict(name="Seam box", kind="bound", ymin=1, ymax=2,
                    polygon=[[2,0],[2,4],[2.1,4],[2.1,0]])
        data["features"].append(prop)
        a, b = (1.3,4,2), (1.7,4,2)
        RouteSurface(data).validate_sweep(a, b)
        prop.update(ymin=6.01, ymax=8)
        RouteSurface(data).validate_sweep(a, b)
        prop["ymin"] = 6
        with self.assertRaisesRegex(TraceError, "mapped obstacle Seam box"):
            RouteSurface(data).validate_sweep(a, b)
