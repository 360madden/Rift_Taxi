"""Synthetic banks and incomplete cells for the extra ground trail check.

Run python -B -m unittest discover -s tests -p test_ground_margin.py.
Checked ground trails and user routes on the survey get an extra screen. Centerline support,
slope, mesh collision and deliberate bridge crossings have separate tests.
"""
from itertools import product
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.route_surface import RouteSurface


def grid(x, y, **kwargs):
    return dict(xMin=x,zMin=0,step=2,cols=2,rows=2,heights=[y]*4,**kwargs)


class GroundMarginTests(unittest.TestCase):
    def test_editor_motion_uses_dry_width_only_on_a_bound_survey(self):
        # The path center is clear, but the right edge hangs off the map.
        a, b = (1.1, 5., 1.), (1.7, 5., 1.)
        data = dict(terrain=[grid(0, 5.)])
        RouteSurface(data).validate_motion(a, b)
        s = RouteSurface(dict(data, adventureSha256="c"*64))
        s.validate_motion(a, a)
        s.validate_sweep(a, b)
        with self.assertRaisesRegex(TraceError, "unsupported terrain edge"):
            s.validate_motion(a, b)

    def test_a_known_bridge_exception_never_applies_to_a_second_outline(self):
        known = dict(kind="bridge", polygon=[[1.3,.5], [1.7,.5], [1.7,1.5], [1.3,1.5]])
        p = (1., 5., 1.)
        for bridges in [[known], [known,dict(known,outlineOnly=True)]]:
            s = RouteSurface(dict(terrain=[grid(0,5.)], features=bridges, adventureSha256="c"*64))
            # Only the margin touches the bank. Simulate the measured deck
            # being present without replacing any centerline floor queries.
            with self.assertRaisesRegex(TraceError, "bridge-near"):
                s.validate_motion(p,p)
            s.faces = [object()]
            if len(bridges) == 1:
                s.validate_motion(p,p)
            else:
                with self.assertRaisesRegex(TraceError, "bridge-near"):
                    s.validate_motion(p,p)
            with self.assertRaisesRegex(TraceError, "bridge-near"):
                s.validate_footprint(p,p)

    def test_shared_lake_review_applies_only_where_the_footprint_touches(self):
        # The first grid supplies a dry center. A slightly higher second
        # grid must not hide the lake cutoff on the first grid's last edge.
        a = grid(254,850.)
        b = grid(256,890.,waterReviewY=880.)
        for order in ([a,b],[b,a]):
            s = RouteSurface(dict(terrain=order, waterReviewY=820.))
            dry, wet = (255.64,850.,1.), (255.75,850.,1.)
            s.validate_sweep(dry,wet)
            s.validate_footprint(dry,dry)
            with self.assertRaisesRegex(TraceError,"possible-water"):
                s.validate_footprint(dry,wet)
            with self.assertRaisesRegex(TraceError,"possible-water"):
                s.validate_footprint(wet,dry)
        # A second threshold can also fully overlap an existing cell.
        s = RouteSurface(dict(terrain=[a,dict(b,xMin=254)],waterReviewY=820.))
        with self.assertRaisesRegex(TraceError,"possible-water"):
            s.validate_footprint(dry,dry)

    def test_diagonal_dip_inside_the_rectangle_even_with_four_dry_corners(self):
        # Cell zero has its minimum along u=v. Cell one has its minimum
        # along u+v=1. Neither the center nor any corner is on the minimum.
        g = dict(xMin=0,zMin=0,step=2,cols=3,rows=2,heights=[0,10,0,10,0,10])
        s = RouteSurface(dict(terrain=[g],waterReviewY=0))
        for x,z in ((1.25,1.),(3.25,1.)):
            p = (x,s.height_at(x,z),z)
            s.validate_sweep(p,p)
            for dx,dz in product((-.35,.35),repeat=2):
                self.assertGreater(s.height_at(x+dx,z+dz),0.)
            with self.assertRaisesRegex(TraceError,"possible-water"):
                s.validate_footprint(p,p)
        # A dry portion of the same cell must not be discarded wholesale.
        s.validate_footprint((1.6,6.,.4),(1.6,6.,.4))

    def test_masked_neighbor_and_outside_map_fail_even_when_centerline_is_clear(self):
        for neighbor in ([],[grid(2,5.,invalidCells=[0])]):
            s = RouteSurface(dict(terrain=[grid(0,5.),*neighbor]))
            a,b = (1.1,5.,1.), (1.7,5.,1.)
            s.validate_sweep(a,b)
            s.validate_footprint(a,a)
            with self.assertRaisesRegex(TraceError,"unsupported terrain"):
                s.validate_footprint(a,b)
            with self.assertRaisesRegex(TraceError,"oversize"):
                s.validate_footprint(a,(2.2,5.,1.))
        s = RouteSurface(dict(terrain=[grid(0,5.),grid(2,5.)]))
        s.validate_footprint(a,b)

    def test_bridge_outline_rejects_a_ground_trail_without_granting_a_deck(self):
        bridge = dict(kind="bridge",outlineOnly=True,polygon=[[1.3,.5],[1.7,.5],[1.7,1.5],[1.3,1.5]])
        s = RouteSurface(dict(terrain=[grid(0,5.)], features=[bridge]))
        p = (1.,5.,1.)
        self.assertEqual(s.height_at(1.,1.),5.)
        self.assertIsNone(s.height_at(1.5,1.))
        with self.assertRaisesRegex(TraceError,"bridge-near"):
            s.validate_footprint(p,p)
