"""Place synthetic moving patrols beside an offline trail on surveyed ground.

sites() returns scenario inputs, never movement instructions. Only the
practice world knows each patrol's path. The CPU receives the search
marker and observations of nearby units, without the future positions.
No file, game or input access.
"""
from bisect import bisect_left
from dataclasses import dataclass
from itertools import accumulate, pairwise
import math

from .contracts import TraceError
from .pursuit_path import Ground


@dataclass
class Site:
    anchor: int
    marker: list
    patrol: list

    def position(self, tick):
        # Walk back and forth at most four checked 0.25-unit substeps
        # per half second. Reverse direction without a teleport.
        last = len(self.patrol)-1
        offset = (4*tick) % (2*last)
        return self.patrol[min(offset, 2*last-offset)]


def _away(point, route, margin):
    """Keep the training boulder clear of the whole original journey.

    Original samples are at most .30 apart. The margin includes room
    between samples as well as the player radius.
    """
    x,_,z = point
    return all(abs(p[0]-x) > margin or math.hypot(p[0]-x,p[2]-z) > margin for p in route)


def _find(surface, route, stations, fraction, occupied, blockers):
    ground = Ground(surface, blockers)
    # Probe both sides of a number of trail tangents. Search only in
    # this leg of the route, never change a route point to fit the mob.
    for shift in (0,.03,-.03,.065,-.065,.10,-.10):
        station = (fraction+shift)*stations[-1]
        index = bisect_left(stations, station)
        anchor = route[index]
        if not ground.line(anchor,anchor):
            continue
        a = route[bisect_left(stations, max(0.,station-3))]
        b = route[bisect_left(stations, min(stations[-1],station+3))]
        angle = math.atan2(b[2]-a[2], b[0]-a[0])
        for degrees in (90,-90,65,-65,115,-115,40,-40,140,-140):
            theta = angle+math.radians(degrees)
            u,v = math.cos(theta), math.sin(theta)

            def spot(distance):
                return ground.point(anchor[0]+u*distance,anchor[2]+v*distance)

            start, end = spot(23), spot(29)
            if (not start or not end or not _away(start, route, 10)
                    or not _away(end, route, 10) or not _away(start, occupied, 14)):
                continue
            marker, center = spot(11), spot(16)
            if not marker or not center or not _away(center,route,3):
                continue
            radius = 1.75
            disk = (center[0],center[2],radius)
            if not _away(center, occupied, 5):
                continue
            patrol = ground.line(start, end)
            if len(patrol)<2 or not ground.line(anchor,marker):
                continue
            # Include one explicit synthetic obstacle on each outbound
            # line. Verify room to walk around it before offering the site.
            practice = Ground(surface, [*blockers, disk])
            if not practice.path(marker,start,marker=marker):
                continue
            blockers.append(disk)
            occupied.extend([marker,center,*patrol])
            return Site(index,marker,patrol)
    raise TraceError("no supported off-route practice area")


def sites(surface, route):
    """Choose three distinct departures and bounded, reversible patrols."""
    stations = list(accumulate((math.dist(a,b) for a,b in pairwise(route)), initial=0.))
    if not 2 <= len(route) <= 8000 or stations[-1] < 48:
        raise TraceError("expected a surveyed adventure trail")
    occupied, blockers = [], []
    areas = [_find(surface,route,stations,f,occupied,blockers) for f in (.2,.5,.8)]
    return areas, blockers
