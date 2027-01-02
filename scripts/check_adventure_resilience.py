"""Replay synthetic two-quest adventures under changing observation quality.

Run python -B -m scripts.check_adventure_resilience from the Taxi checkout.
Only the simulated world's patrol clock, journal availability and sightings
vary. All decisions, paths, cooldowns, damage and credit use the normal CPU.
Workers use isolated in-memory surveys. No private map, game or network.
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise, product
import math
from unittest.mock import patch

from rift_taxi import adventure_pursuit as pursuit
from rift_taxi.pursuit_sites import Site
from rift_taxi.route_surface import RouteSurface


def _trail(bends):
    """Use a straight valley or travel the other way through broad bends."""
    if bends:
        return [[170-i*.25, 900., 64+7*math.sin(i/52)] for i in range(601)]
    return [[20+i*.30, 900., 64] for i in range(501)]


def _verify(model, route, cooldown, grouped):
    """Check individual observations and terminal receipts, independently of status."""
    events = model["events"]
    final = events[-1]
    if model["status"] != "complete":
        raise ValueError(f"stopped at {final['task']} with {final['reason']}")
    if (not model["releasedAtEnd"] or not model["questComplete"] or final["combat"]
            or final["selected"] is not None or model["path"][-1] != route[-1]
            or final["index"] != len(model["path"])-1 or final["routeIndex"] != len(route)-1):
        raise ValueError("incomplete final release or route")
    completed = [(e["questId"],e["counts"]) for e in events if e["state"] == "complete"]
    if completed != [("practice-patrol",[2,1,1]), ("signal",[2,1])]:
        raise ValueError("missing or repeated quest confirmation")
    objects = [e["objectId"] for e in events if e["action"] == "interact"]
    if objects != (["cache-1","beacon"] if grouped else ["cache-1","cache-2","beacon"]):
        raise ValueError("wrong or repeated interaction")
    hits = [e for e in events if e["action"] == "attack"]
    if any(b["time"]-a["time"] < cooldown*.5 for a,b in pairwise(hits)):
        raise ValueError("strike cooldown violated")
    for e in hits:
        pos = model["path"][e["index"]]
        target = e["target"]
        if (not e["released"] or e["selected"] != target or target not in e["visible"]
                or target not in ("first","second","boss")
                or math.dist(pos,e["positions"][target]) > 4):
            raise ValueError("unconfirmed strike")
    returns = 0
    for a,b in pairwise(events):
        if b["time"] <= a["time"] or (a["action"]=="move") != (b["index"]>a["index"]):
            raise ValueError("unexpected motion or observation time")
        if a["phase"] != "trail" and a["routeIndex"] != b["routeIndex"]:
            raise ValueError("route advanced off trail")
        if a["phase"] == "rejoin" and b["phase"] == "trail":
            if model["path"][b["index"]] != route[b["routeIndex"]]:
                raise ValueError("wrong return point")
            returns += 1
    if returns != 3:
        raise ValueError("incomplete departures")


def _run(case):
    """Return a reproducible failure label, or None. One tick is 0.5 s."""
    setting, phase, speed, cooldown, mode = case
    bends = setting == "bends"
    route = _trail(bends)
    tile = dict(xMin=0,zMin=0,rows=65,cols=97,step=2,heights=[900.]*(65*97))
    surface = RouteSurface(dict(alternatingTriangles=True, terrain=[tile]))
    position, visible, journal = Site.position, pursuit._visible, pursuit._frame

    def patrol(site, tick):
        return position(site, tick*speed//2 + phase)

    def sight(zone, areas, tick, *args):
        if setting != "clear" and (tick+phase) % (13 if bends else 17) == 0:
            return []
        return visible(zone, areas, tick, *args)

    def observe(zone, path, at, tick, *args):
        frame = journal(zone, path, at, tick, *args)
        if setting != "clear" and (tick+phase) % (37 if bends else 29) < (2 if bends else 1):
            frame["quest"] = None
        return frame

    with (patch.object(Site, "position", patrol), patch.object(pursuit, "_visible", sight),
          patch.object(pursuit, "_frame", observe)):
        model = pursuit.pursue(route, "west", mode, surface, cooldown=cooldown)
    try:
        _verify(model, route, cooldown, mode=="chain-group")
    except ValueError as error:
        return str(error)
    return None


def main():
    """Sweep phases, patrol speeds, strike intervals and both group modes."""
    cases = list(product(("clear","gaps","bends"),range(12),(1,2,3),(2,3,4),("chain","chain-group")))
    passed = Counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for case, problem in zip(cases, pool.map(_run, cases), strict=True):
            if problem:
                print("FAIL", case, problem, flush=True)
            else:
                passed[case[0]] += 1
    print(f"{passed.total()} / {len(cases)} passed", dict(passed))
    return int(passed.total() != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
