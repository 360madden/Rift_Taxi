"""Replay the fixed 202-tile offline sample without any route guides.

Run python -B -m scripts.replay_tree_crossings on the private survey.
Each leg starts with just the original endpoints. No reselection of easier
examples, browser, game or user route files. A refusal makes the run fail.
"""
from collections import Counter
import json
import math

from rift_taxi.route_surface import RouteSurface
from scripts import check_zone_trees as checks, tree_examples


def replay(data, surface, examples):
    counts = Counter()
    failures = []
    worst = 0.
    for tile, cases in examples.items():
        case, = cases
        a,b = case["endpoints"]
        contacts = checks._contacts(surface, [a,b], case["bodyId"])
        checks.require(contacts >= 3 and contacts == case["contactSteps"], "tree contact changed")
        for name, path in (("forward",[a,b]), ("reverse",[b,a])):
            was_blocked = case["direct"][name] == "blocked"
            result = checks._run(case["zone"], path, data, surface)
            checks._travel(result, surface, dry=True)
            counts["directions"] += 1
            if result["status"] != "arrived":
                failures.append((tile, name, result["reason"]))
                continue
            samples = result["samples"]
            checks.require(samples and math.dist(samples[0]["xyz"],path[0]) <= .001,
                           "changed start")
            miss = math.dist(samples[-1]["xyz"][::2],path[-1][::2])
            checks.require(miss <= .300001 and result["requiredStops"] == result["settledStops"] == [1]
                           and result["lastObservedRelease"] and not result["simulatedActions"]
                           and any(r["reroute"] for r in result["rejoins"]), "unconfirmed detour")
            worst = max(worst,miss)
            counts["recovered" if was_blocked else "preserved"] += 1
            counts["steps"] += len(samples)-1
    return dict(counts, worstMissXZ=round(worst,6), failures=failures)


def main():
    data = checks._map(checks.LAYERS,region=(0,0,16384,16384))
    name, digest = tree_examples._TILES
    report = tree_examples._read(checks.LAYERS / "qa" / name,digest,512 << 10,data)
    checks.require(report["directDirections"] == {"automatic bypass":342,"blocked":34}
                   and len(report["examples"]) == 188 and not report["missing"], "unexpected baseline")
    result = replay(data,RouteSurface(data),report["examples"])
    print(json.dumps(result,allow_nan=False))
    return int(bool(result["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
