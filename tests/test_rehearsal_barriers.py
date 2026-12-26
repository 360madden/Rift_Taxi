"""Offline disk index regression checks against the full segment calculation.

Run python -B -m unittest discover -s tests -p test_rehearsal_barriers.py.
All coordinates are synthetic. No device, game or private map is used.
"""
import math
import random
import unittest

from rift_taxi.contracts import TraceError
from rift_taxi.plan_rehearsal import _blocked_sweep


def intersects(a, b, disks):
    """Closest point on a closed XZ segment using the original unindexed scan."""
    dx, dz = b[0]-a[0], b[2]-a[2]
    for x,z,radius in disks:
        t = ((x-a[0])*dx+(z-a[2])*dz)/(dx*dx+dz*dz or 1.)
        t = min(1., max(0.,t))
        if math.hypot(a[0]+t*dx-x, a[2]+t*dz-z) <= radius:
            return True
    return False


class BarrierChecks(unittest.TestCase):
    def test_index_matches_full_scan_on_short_steps_and_long_chords(self):
        rng = random.Random(42)
        disks = [(rng.uniform(-60,60), rng.uniform(-60,60), rng.uniform(.01,1.5))
                 for _ in range(512)]
        check = _blocked_sweep(lambda a,b: True, disks)
        for i in range(1200):
            a = (rng.uniform(-65,65), 10., rng.uniform(-65,65))
            scale = (0., .30, 3., 8., 100.)[i%5]
            b = (a[0]+rng.uniform(-scale,scale), 11., a[2]+rng.uniform(-scale,scale))
            if intersects(a,b,disks):
                with self.assertRaisesRegex(TraceError, "mapped obstacle"):
                    check(a,b)
            else:
                self.assertIs(check(a,b), True)

    def test_extreme_coordinates_closed_tangency_and_large_disks(self):
        disks = [(1000., 500., .5)]*17 + [(-24., -4., 20.), (999999., 8., 1.)]
        check = _blocked_sweep(lambda a,b: None, disks)
        for a,b in (((-4,0,-4),(-4,0,-4)), ((-4,0,-8),(-4,0,1)),
                    ((1000000,0,8),(1000000,0,10)), ((1e6,0,8),(-1e6,0,8))):
            with self.assertRaisesRegex(TraceError, "mapped obstacle"):
                check(a,b)
        self.assertIsNone(check((-3.999,0,-8),(-3.999,0,0)))

    def test_underlying_terrain_refusal_precedes_synthetic_obstacles(self):
        disks = [(0,0,.6)]*512
        def missing(a,b):
            raise TraceError("missing-ground")
        with self.assertRaisesRegex(TraceError, "missing-ground"):
            _blocked_sweep(missing, disks)((0,0,0),(0,0,0))
        self.assertIs(_blocked_sweep(lambda a,b: False, disks)((0,0,0),(0,0,0)), False)
