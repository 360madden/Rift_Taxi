"""Retrospective terrain checks for a private shortlist at IA admission.

Run python -B -m scripts.ia_field.site_review DATABASE FIELD JOURNAL [...].
Use only retained field frames, inert journals, an existing catalog and the
existing private pinned sight layer. No game access, live target synthesis,
map install or action decisions. Reusing a run's own later observations is
a geometry study, never a prospective prediction of where an NPC spawned.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path

from rift_taxi.ability_facing import IA_FACING_BUILD
from rift_taxi.ia import cover, navigation, runs, sight_map
from rift_taxi.ia.catalog import Catalog, Hint
from rift_taxi.ia.discovery import Stage
from rift_taxi.ia.geometry import interpolate
from rift_taxi.ia.link import Kind, Point, Source, fingerprint
from rift_taxi.ia.sight import Scene
from scripts.ia_field.history import _bytes
from scripts.ia_field.variants import field_frames, join


@dataclass(frozen=True)
class Check:
    """One model outcome. Travel is a hypothetical straight distance only."""
    state: str
    travel: float | None = None


def examine(scene: Scene, here: Point, hint: Hint, reach: int) -> Check:
    """Screen an observed site, never walk to a marker or a hostile's feet.

    Preserve the caller's independent area, elevation and reach information.
    In reach, require a firing window from the actual feet. Otherwise use
    the same 80 percent standoff as cover._obstructed and test the swept body
    to that stance. False and unknown clearance remain distinct outcomes.
    """
    note = hint.note
    if note.role != "objective":
        return Check("nonobjective")
    if getattr(scene, "zone", None) != fingerprint(note.stage.zone):
        return Check("other_zone")
    if type(reach) is not int or not 1 <= reach <= 96:
        return Check("unknown_reach")
    target, area = note.point, note.area
    if not target or target[1] is None:
        return Check("unknown_height")
    if not area or area[1] is None or not 0 < area[3] < 255:
        return Check("unknown_indicator")
    if math.hypot(area[0]-target[0], area[2]-target[2]) > area[3]:
        return Check("outside_indicator")
    start, goal = here[::2], target[::2]
    gap = math.dist(start, goal)
    if gap > navigation._RADIUS:
        return Check("radius")
    if abs(here[1]-target[1]) > navigation._HEIGHT:
        return Check("height")
    if not scene.floor(start) or not scene.floor(goal):
        return Check("missing_ground")
    if not scene.matches(here) or not scene.matches(target):
        return Check("floor")
    if .8 < math.dist(here, target) <= reach-.5:
        if scene.predict(here, target).window and cover._stance(scene, start, target, reach):
            return Check("in_reach", 0.)
        return Check("no_window")
    distance = gap-.8*reach
    if not 0 < distance <= min(cover._APPROACH, navigation._PATH):
        return Check("approach_limit")
    end = interpolate(start, goal, distance/gap)
    band = here[1]-navigation._SEARCH_HEIGHT, here[1]+navigation._SEARCH_HEIGHT
    clear = scene.clearance(start, end, .45, height_band=band)
    if clear is not True:
        return Check("contact" if clear is False else "uncertain_lane")
    if not cover._stance(scene, end, target, reach):
        return Check("no_window")
    return Check("straight", round(distance, 3))


def review(db: Catalog, field: Path, originals):
    """Check the opening stage at admission. Never borrow an attacker's reach."""
    proof = runs.record(field/"admission.json")
    if proof["desktop"].get("executable_sha256") != IA_FACING_BUILD:
        raise ValueError("unrecognized field build")
    frames = field_frames(field)
    report, _ = join(frames, originals)
    if report["status"] != "journal":
        return dict(status=report["status"], sites=0)
    stage = Stage(*(report[k] for k in ("zone", "quest", "slot", "label", "total")))
    marker = [f for f in frames if stage.fits(f) and f.source == Source.MARKER]
    area = (*marker[0].destination, marker[0].radius)
    # A 35-unit DEFEND selection can temporarily obscure a 3-unit OPERATE
    # objective. Require consistent task-specific published marker frames.
    ranges = {f.reach if f.kind == Kind.KILL or f.named_interaction else None for f in marker}
    reach = next(iter(ranges)) if len(ranges) == 1 else None
    first = frames[0]
    sites = db.rank(stage, first.position, build="1185", area=area, limit=32)
    result = dict(status="journal", sites=len(sites), public_id=stage.public_id,
                  reach=reach, map_build=sight_map.BUILD, map_pin=sight_map.PIN)
    try:
        scene = sight_map.load(first.zone, first.position)
    except (ValueError, OSError):
        return dict(result, coverage="unavailable")
    if not scene.floor(first.position[::2]):
        return dict(result, coverage="missing_landing")
    if not scene.matches(first.position):
        return dict(result, coverage="unmatched_landing")
    checks = [examine(scene, first.position, h, reach) for h in sites]
    trips = sorted(v.travel for v in checks if v.travel is not None)
    return dict(result, coverage="matched_landing", checks=dict(Counter(v.state for v in checks)),
                shortest=trips[0] if trips else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("field", type=Path)
    parser.add_argument("journals", type=Path, nargs="+")
    args = parser.parse_args()
    if not args.database.is_file() or len(args.journals) > 16:
        parser.error("use an existing private catalog and 1 to 16 local journals")
    originals = [_bytes(p) for p in args.journals]
    with Catalog(args.database) as db:
        print(json.dumps(review(db, args.field, originals), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
