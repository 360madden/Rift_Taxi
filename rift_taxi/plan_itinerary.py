"""Inspect an exported offline route with python -m rift_taxi.plan_itinerary PLAN.json.

Read one local plan through the editor contract. Print a JSON itinerary of
straight guide chords in source coordinates. No terrain, live pose, input,
combat or qualification is involved. Missing elevations stay unknown.
"""
import argparse
import json
import math
from pathlib import Path

from .contracts import TraceError
from .corridor_follow import bearing
from .route_plan import load_plan


def itinerary(path: str | Path) -> dict:
    """Report one-based legs. Each action and stop applies at the arriving point."""
    plan = load_plan(path)
    points = plan["points"]
    legs, stops = [], []
    distance = 0.
    for number, (a, b) in enumerate(zip(points, points[1:]), 1):
        # XZ chainage is defined even when the author has no height source.
        # Use Taxi's corridor heading, which differs from synthetic graph yaw.
        start, end = a["xyz"], b["xyz"]
        length = math.hypot(end[0] - start[0], end[2] - start[2])
        distance += length
        required = b["kind"] in ("hard_stop", "destination")
        if required:
            stops.append(number)
        legs.append(dict(number=number, fromName=a["name"], fromXYZ=start,
                         toName=b["name"], toXYZ=end, kind=b["kind"], action=b["action"],
                         radius=b["radius"], stopRequired=required, distanceXZ=length,
                         cumulativeXZ=distance, headingDegrees=bearing(start, end)))
    return dict(schema="taxi.plan-itinerary/1", classification="OFFLINE_PLAN_ONLY",
                name=plan["name"], zone=plan["zone"], mapId=plan["mapId"], mapSha256=plan["mapSha256"],
                intent=plan["intent"], axisOrder=plan["axisOrder"], upAxis=plan["upAxis"],
                headingConvention="Degrees from +Z toward -X in [-180, 180]",
                distanceUnits="Horizontal source units", walkingXZ=distance,
                missingHeight=sum(p["xyz"][1] is None for p in points),
                requiredStopLegs=stops, legs=legs, worldCollisionVerified=False,
                navigationQualified=False, requiresFreshQualification=True, executionEligible=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect an offline Taxi route without executing it.")
    parser.add_argument("plan", type=Path, help="exported taxi.route-plan/1 JSON file")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(itinerary(args.plan), indent=2, allow_nan=False))
    except TraceError as exc:
        parser.exit(2, f"Cannot inspect the plan. {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
