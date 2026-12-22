"""Rehearse the optional Obsidian Bridge example inside the desktop build.

plans() accepts only the local map and its prepared surface. The two
landings are independent of quest hub approaches. No file or client I/O.
"""
from itertools import pairwise
import math

from rift_taxi import adventure_layers, route_plan
from rift_taxi.contracts import TraceError
from scripts import adventure_links


def plans(data, surface):
    if not data.get("obsidian"):
        return []
    if (not surface.matches(data) or data.get("obsidianSha256") != adventure_layers.DECK_SHA256
            or not surface.strip or not data.get("alternatingTriangles")):
        raise TraceError("mismatched obsidian crossing")
    xyz = [[x,surface.height_at(x,z),z] for x,z in data["obsidian"]["guide"]]
    if any(y is None for _,y,_ in xyz) or any(
            surface.terrain(x,z) != y for x,y,z in (xyz[0],xyz[-1])):
        raise TraceError("missing bridge landing")
    # Validate both the author's chords and the follower's actual turns.
    # Ground-only checks deliberately reject an elevated structure.
    for a,b in pairwise(surface.profile(xyz)):
        n = max(1, math.ceil(math.dist(a[::2], b[::2])/.25))
        previous = a
        for i in range(1,n+1):
            current = tuple(x+(y-x)*i/n for x,y in zip(a,b))
            if not surface.strip.sweep(previous,current):
                raise TraceError("missing measured deck")
            surface.validate_motion(previous,current)
            previous = current
    result = []
    labels = ["North bank", *(f"Deck {i}" for i in range(1,len(xyz)-1)), "South bank"]
    for direction, name in ((1,"North to south"),(-1,"South to north")):
        points = [dict(name=label, kind="guide", action="travel", radius=None, xyz=p)
                  for label,p in zip(labels[::direction],xyz[::direction])]
        points[-1]["kind"] = "destination"
        doc = route_plan.validate_plan(dict(schema=route_plan.SCHEMA, name="Obsidian Bridge · "+name,
            zone="Ember Isle", mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel",
            points=points, axisOrder=["x","y","z"], upAxis="y",
            requiresFreshQualification=True, executionEligible=False))
        if not adventure_links._passed(data,surface,doc):
            raise TraceError("obsidian rehearsal failed")
        result.append(doc)
    return result
