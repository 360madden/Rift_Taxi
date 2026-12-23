"""Dry approaches to a surveyed deck in the offline terrain worker.

The dry mask bounds the whole swept body. A second mask proves a route
to open sky for the centerline (including an arch). Neither supplies a
height. Test the full expanded box against all source faces on every
step instead of inflating its corners to the next quarter unit.
"""
from collections import defaultdict
import math


class Approach:
    PAD = .401  # actor .35 plus rounded-up .05 source mesh margin

    def __init__(self, data):
        self.rows = defaultdict(list)
        for j, left, stop in data["rows"]:
            self.rows[j].append((left, stop))
        self.dry = defaultdict(list)
        for j, left, stop in data["dry"]:
            self.dry[j].append((left, stop))
        self.min_z = min(self.rows)/4
        self.max_z = (max(self.rows)+1)/4
        self.proxies = frozenset(data["proxies"])
        self.walls = defaultdict(list)
        for face in data["walls"]:
            heights = [p[2] for p in face]
            for j in range(math.floor(min(heights)-1),math.floor(max(heights)+1)+1):
                self.walls[j].append(face)

    @staticmethod
    def _contains(mask, x, z, dx, dz):
        left, stop = math.floor((x-dx)*4), math.floor((x+dx)*4)+1
        for j in range(math.floor((z-dz)*4), math.floor((z+dz)*4)+1):
            if not any(lo <= left and stop <= hi for lo, hi in mask.get(j, ())):
                return False
        return True

    def covers(self, x, z, dx=0., dz=0.):
        return (self.min_z <= z <= self.max_z
                and self._contains(self.rows,x,z,dx,dz)
                and self._contains(self.dry,x,z,dx+self.PAD,dz+self.PAD))
