"""Reversible offline tree detours for the optional planner library.

Run python -B -m scripts.tree_examples to pack the reviewed local reports
or add --verify for an exact read-only replay. The editor needs only the
small private pack. Neither reports nor stored outcomes authorize a trip.
"""
import argparse
from hashlib import sha256
import json
import math

from rift_taxi import route_plan
from rift_taxi.contracts import TraceError, _read_bounded, _strict_json
from rift_taxi.route_editor import _map
from rift_taxi.route_surface import RouteSurface
from scripts import adventure_links, adventure_trails, check_zone_trees


SOURCE = check_zone_trees.LAYERS / "tree-examples-islands.json"
SHA256 = "834fbb0958ca27c317eb3522ae95f49b687ed2840f2f5249a60b43238efab2fb"
_MAIN = ("zone-trees-1182-08-main.json", "05af05206f5d02a2ac26167961bff111403481ee14ef434b18a65baf5cbfc0a1")
_TILES = ("zone-trees-1182-04-tiles.json", "ec9ac444d35c726c7a866ec0b72aeb2585360ee581ddbcfea6fcd6b1e1f58b23")
_SCHEMA = "taxi.tree-examples/1"
_LIMIT = 64 << 10
_OFFLINE = dict(gameInputSent=False, executionEligible=False, worldCollisionVerified=False)
# The source reports are immutable snapshots of these specific layers.
# Additional surveys are checked at replay by _pair on the current surface.
_MAPS = ("mapSha256", "treeSha256", "boundsSha256", "adventureSha256",
         "regionSha256", "linkSha256", "hubSha256", "passageSha256",
         "landmarkSha256", "islandSha256", "outlineSha256", "linkOutlineSha256",
         "hubOutlineSha256", "passageOutlineSha256", "landmarkOutlineSha256",
         "islandOutlineSha256", "seamTrunksSha256", "landmarkSeamTrunksSha256",
         "islandSeamTrunksSha256", "obsidianSha256")


def _read(path, pin, size, data):
    if path.is_symlink() or path.resolve() != path.absolute():
        raise TraceError("redirected tree examples")
    raw = _read_bounded(path, size, "tree examples")
    if sha256(raw).hexdigest() != pin:
        raise TraceError("changed tree examples")
    doc = _strict_json(raw, "tree examples")
    if (type(doc) is not dict or type(doc.get("maps")) is not dict
            or any(doc.get(k) is not v for k, v in _OFFLINE.items())
            or any(not data.get(k) or doc["maps"].get(k) != data[k] for k in _MAPS)):
        raise TraceError("tree examples require the matching map")
    return doc


def _plan(data, zone, title, path):
    last = len(path)-1
    labels = ["Approach", *(f"Tree guide {i}" for i in range(1, last)), "Clear of tree"]
    points = [dict(name=labels[i], kind="destination" if i == last else "guide", xyz=xyz,
                   action="travel", radius=None) for i, xyz in enumerate(path)]
    return route_plan.validate_plan(dict(schema=route_plan.SCHEMA, name=title, zone=zone,
        mapId=data["mapId"], mapSha256=data["mapSha256"], intent="travel", points=points,
        axisOrder=["x","y","z"], upAxis="y", requiresFreshQualification=True, executionEligible=False))


def _pair(data, surface, row):
    """Verify the original direct veto, then run both guided directions."""
    path, title = row["path"], row["name"]
    if type(path) is not list or not 3 <= len(path) <= 24:
        raise TraceError("invalid tree guide count")
    docs = (_plan(data, row["zone"], title, path),
            _plan(data, row["zone"], title+" (reverse)", path[::-1]))
    if math.dist(path[0][::2], path[-1][::2]) > 16:
        raise TraceError("tree crossing exceeds local extent")
    hits = check_zone_trees._contacts(surface, [path[0], path[-1]], row["bodyId"])
    if hits < 3 or hits != row["contactSteps"]:
        raise TraceError("tree contact changed")
    # The shared rehearsal checks all stops, source and plan digests,
    # dry guide chords, swept movement, release and zero extra recoveries.
    if not all(adventure_links._passed(data, surface, doc, footprints=True) for doc in docs):
        raise TraceError("tree detour did not pass both directions")
    return docs


def examples(data, surface):
    """Return checked forward/reverse pairs. A missing or stale pack supplies none."""
    if not SOURCE.is_file() or not isinstance(surface, RouteSurface) or not surface.matches(data):
        return []
    try:
        doc = _read(SOURCE, SHA256, _LIMIT, data)
        if doc.get("schema") != _SCHEMA or not 1 <= len(doc["rows"]) <= 32:
            return []
        return [_pair(data, surface, row) for row in doc["rows"]]
    except (TraceError, KeyError, TypeError, IndexError, OverflowError):
        return []


def _select(data, surface, zone, title, choices):
    """Prefer an instructive blocked direction, then proximity to a source pin."""
    for case in sorted(choices, key=lambda c: ("blocked" not in c["direct"].values(), c["nearestPinXZ"])):
        a, b = case["endpoints"]
        row = dict(zone=zone, name=title, bodyId=case["bodyId"], contactSteps=case["contactSteps"],
                   path=[a, *case["guides"], b])
        try:
            _pair(data, surface, row)
        except TraceError:
            continue
        return row
    raise TraceError(f"no checked tree detour for {zone}")


def _pine(data, surface, report):
    """Verify an exposed-side pine by name and hub, without inferring a zone by tile."""
    pin, = (p for p in data["places"] if p["kind"] == "questhub" and not p.get("approximate")
            and p["name"] == "Seersage Camp" and p["zone"] == "Moonshade Highlands")
    tile = "Tile %d %d" % tuple(int(pin[k]//256)*256 for k in ("x","z"))
    case, = report["examples"][tile]
    body, = (b for b in data["treeMesh"]["bodies"] if b["id"] == case["bodyId"])
    if (not case.get("exposedSide") or "pine" not in body["name"].lower()
            or any(math.hypot(p[0]-pin["x"], p[2]-pin["z"]) > 24 for p in case["endpoints"])):
        raise TraceError("unconfirmed pine near Seersage Camp")
    return _select(data, surface, pin["zone"], "Tree detour near "+pin["name"], [case])


def pack(data, surface):
    """Only the authoring step reads the two pinned private QA reports."""
    main, tiles = (_read(SOURCE.parent / "qa" / name, pin, 512 << 10, data)
                   for name, pin in (_MAIN, _TILES))
    zones = adventure_trails._targets(data)
    if (main["sample"] != "main surveys" or set(main["examples"]) != set(zones)
            or tiles["sample"] != "all trunk tiles" or tiles["dryFootprint"] is not True):
        raise TraceError("incorrect tree sample selection")
    rows = [_select(data, surface, zone, zone+" tree detour",
                    [c for c in main["examples"][zone] if c["zone"] == zone]) for zone in zones]
    rows.append(_pine(data, surface, tiles))
    if len({r["bodyId"] for r in rows}) != len(rows):
        raise TraceError("duplicate tree example")
    return json.dumps(dict(schema=_SCHEMA, maps=main["maps"], rows=rows, **_OFFLINE),
                      allow_nan=False, separators=(",", ":")).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare the installed private examples")
    args = parser.parse_args()
    data = _map(SOURCE.parent, region=(0, 0, 16384, 16384))
    raw = pack(data, RouteSurface(data))
    if (len(raw) > _LIMIT or sha256(raw).hexdigest() != SHA256
            or SOURCE.is_symlink() or SOURCE.resolve() != SOURCE.absolute()):
        parser.error("unexpected tree examples or destination")
    if args.verify:
        if _read_bounded(SOURCE, _LIMIT, "tree examples") != raw:
            parser.error("installed tree examples changed")
    else:
        with SOURCE.open("xb") as stream:
            stream.write(raw)
    print(SOURCE, len(raw), SHA256)


if __name__ == "__main__":
    main()
