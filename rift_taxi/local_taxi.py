"""Standalone destination-first Taxi prototype, using local graph pathfinding.

A versioned, authored synthetic graph declares traversable directed edges.
A* selects a route at query time; a blocked edge can be excluded without
changing the map. The existing constrained controller follows the selected
geometry in the ideal synthetic plant. No game input, sibling imports,
network, AI, guessed links, or physical clearance claim. Python 3.11+.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import heapq
import json
import math
from pathlib import Path
import re

from .contracts import (MovementTrace, Point, PoseSample, TraceError,
                        _read_bounded, _strict_json, _number)
from .steering import _angle_delta
from .synthetic_constrained_journey import run_constrained_journey

SCHEMA = "taxi.local-route-graph/1"
MAX_GRAPH_BYTES = 512 * 1024
MAX_NODES, MAX_EDGES = 256, 2048
IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
FRAME = {"frameId": "synthetic-local-xyz", "axisOrder": ["x", "y", "z"],
         "upAxis": "y", "units": "synthetic-units"}


def require(ok, message):
    if not ok:
        raise TraceError("local taxi: " + message)


def identifier(value, label):
    require(isinstance(value, str) and IDENT.fullmatch(value), "invalid " + label)
    return value


def coordinates(value):
    require(isinstance(value, list) and len(value) == 3, "XYZ must contain three numbers")
    result = tuple(_number(v, "XYZ") for v in value)
    require(all(abs(v) <= 1e6 for v in result), "XYZ exceeds model bounds")
    return result


@dataclass(frozen=True)
class Node:
    id: str
    xyz: tuple[float, float, float]
    kind: str
    region: tuple | None


@dataclass(frozen=True)
class Edge:
    id: str
    source: str
    target: str
    length: float


@dataclass(frozen=True)
class Graph:
    map_id: str
    sha256: str
    nodes: dict[str, Node]
    edges: dict[str, Edge]
    destinations: dict[str, tuple[str, str]]  # destination ID -> (label, node ID)
    classification: str = "SYNTHETIC_MODEL_ONLY"


def decode_graph(raw: bytes) -> Graph:
    """Validate explicit graph connectivity and finite flat model coordinates.

    Each edge is a declared directed straight segment. Missing links are
    never filled in by proximity; the caller owns the authored geometry.
    This first execution adapter supports only synthetic, single-plane maps.
    """
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_GRAPH_BYTES,
            "invalid graph byte count")
    doc = _strict_json(raw, "local route graph")
    require(isinstance(doc, dict) and set(doc) == {
        "schema", "classification", "mapId", "nodes", "edges", "destinations"
    } and doc["schema"] == SCHEMA and doc["classification"] == "SYNTHETIC_MODEL_ONLY",
        "unsupported graph schema or classification")
    map_id = identifier(doc["mapId"], "map ID")
    nodes, edges, destinations = {}, {}, {}
    rows = doc["nodes"]
    require(isinstance(rows, list) and 2 <= len(rows) <= MAX_NODES, "node inventory outside bound")
    plane = None
    seen_xyz = set()
    for row in rows:
        require(isinstance(row, dict) and set(row) in (
            {"id", "xyz", "kind"}, {"id", "xyz", "kind", "region"}), "invalid node fields")
        node_id = identifier(row["id"], "node ID")
        xyz = coordinates(row["xyz"])
        kind = row["kind"]
        require(isinstance(kind, str) and kind in ("guide", "mandatory_passage", "hard_stop"),
                "invalid node kind")
        require(node_id not in nodes and xyz not in seen_xyz, "duplicate node ID or XYZ")
        if plane is None:
            plane = xyz[1]
        require(xyz[1] == plane, "prototype requires one Y plane")
        region = None
        require(("region" in row) == (kind == "mandatory_passage"), "passage region required only for mandatory node")
        if kind == "mandatory_passage":
            bounds = row["region"]
            require(isinstance(bounds, dict) and set(bounds) == {"minXYZ", "maxXYZ"}, "invalid region fields")
            lo, hi = coordinates(bounds["minXYZ"]), coordinates(bounds["maxXYZ"])
            require(all(a < b and a <= v <= b for a, v, b in zip(lo, xyz, hi)),
                    "invalid passage region")
            region = (lo, hi)
        nodes[node_id] = Node(node_id, xyz, kind, region)
        seen_xyz.add(xyz)
    rows = doc["edges"]
    require(isinstance(rows, list) and 1 <= len(rows) <= MAX_EDGES, "edge inventory outside bound")
    pairs = set()
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"id", "from", "to"}, "invalid edge fields")
        edge_id = identifier(row["id"], "edge ID")
        source, target = identifier(row["from"], "edge source"), identifier(row["to"], "edge target")
        require(source in nodes and target in nodes and source != target, "edge endpoint invalid")
        require(edge_id not in edges and (source, target) not in pairs, "duplicate edge ID or directed connection")
        distance = math.dist(nodes[source].xyz, nodes[target].xyz)
        require(distance > 1e-9, "degenerate edge")
        edges[edge_id] = Edge(edge_id, source, target, distance)
        pairs.add((source, target))
    rows = doc["destinations"]
    require(isinstance(rows, list) and 1 <= len(rows) <= MAX_NODES, "destination inventory outside bound")
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"id", "label", "node"}, "invalid destination fields")
        dest = identifier(row["id"], "destination ID")
        node = identifier(row["node"], "destination node")
        label = row["label"]
        require(isinstance(label, str) and 0 < len(label) <= 128 and label == label.strip()
                and label.isprintable(), "invalid destination label")
        require(dest not in destinations and node in nodes, "duplicate or unknown destination")
        destinations[dest] = (label, node)
    return Graph(map_id, hashlib.sha256(raw).hexdigest(), nodes, edges, destinations)


def demo_graph() -> Graph:
    """Small bundled route network with a main corridor and a longer detour.

    The omitted direct entrance-to-bank connection represents an obstacle.
    Both routes are authored synthetic segments, not extracted RIFT geometry.
    The junction before the bank is an explicit required model stop.
    """
    rows = [
        ("entrance", [0, 0, 0], "guide"),
        ("main-west", [4, 0, 0], "guide"),
        ("main-east", [8, 0, 0], "guide"),
        ("north-west", [0, 0, 4], "guide"),
        ("north-east", [8, 0, 4], "guide"),
        ("junction", [12, 0, 0], "hard_stop"),
        ("bank", [16, 0, 0], "guide"),
        ("inn", [12, 0, 4], "guide"),
    ]
    links = [
        ("entrance", "main-west"), ("main-west", "main-east"), ("main-east", "junction"),
        ("entrance", "north-west"), ("north-west", "north-east"), ("north-east", "junction"),
        ("junction", "bank"), ("junction", "inn"),
    ]
    # Reverse connections are explicitly authored here; A* never invents them.
    links += [(b, a) for a, b in links]
    doc = {"schema": SCHEMA, "classification": "SYNTHETIC_MODEL_ONLY",
           "mapId": "taxi-demo", "nodes": [{"id": i, "xyz": xyz, "kind": kind} for i, xyz, kind in rows],
           "edges": [{"id": a + "-to-" + b, "from": a, "to": b} for a, b in links],
           "destinations": [{"id": "bank", "label": "Demo bank", "node": "bank"},
                            {"id": "inn", "label": "Demo inn", "node": "inn"},
                            {"id": "entrance", "label": "Demo entrance", "node": "entrance"}]}
    return decode_graph(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())


def locate_start(graph: Graph, position, *, limit=5):
    """Rank authored start nodes for an explicitly supplied synthetic XYZ.

    Exact XYZ equality is the only admitted start binding. A nearby node is
    merely a review suggestion, never a snapped position or new connector.
    Distances are in graph units; separate vertical and horizontal offsets
    make wrong-floor candidates visible. The stable ID breaks distance ties.
    No game sensor, coordinate transform or physical authority is implied.
    """
    # Imported review graphs can contain coincident source vertices. This
    # synthetic locator assumes unique authored nodes and cannot admit them.
    require(graph.classification == "SYNTHETIC_MODEL_ONLY", "locator requires a synthetic graph")
    query = coordinates(position)
    require(type(limit) is int and 1 <= limit <= 20, "candidate limit must be 1..20")
    candidates = []
    for node in graph.nodes.values():
        dxz = math.hypot(query[0] - node.xyz[0], query[2] - node.xyz[2])
        dy = abs(query[1] - node.xyz[1])
        candidates.append({"node": node.id, "xyz": list(node.xyz),
                           "distanceXZ": dxz, "distanceY": dy,
                           "distance3D": math.hypot(dxz, dy),
                           "exactMatch": query == node.xyz})
    candidates.sort(key=lambda row: (row["distance3D"], row["node"]))
    # Unique XYZ is enforced by decode_graph; no approximate match can pass.
    exact = next((row["node"] for row in candidates if row["exactMatch"]), None)
    return {"schema": "taxi.local-start-location/1",
            "classification": "SYNTHETIC_MODEL_ONLY", "mapId": graph.map_id,
            "graphSHA256": graph.sha256, "queryXYZ": list(query),
            "status": "exact-node" if exact is not None else "no-exact-node",
            "startNode": exact, "candidates": candidates[:limit],
            "connectorVerified": False, "physicalQualification": False,
            "productionInputAuthorized": False, "gameInputSent": False}


def bind_edge_start(graph: Graph, edge_id: str, fraction, *, blocked_edges=()):
    """Derive a query-local synthetic start on one explicitly directed edge.

    Fraction is distance along the authored straight segment, in (0, 1).
    Only its forward suffix becomes accessible from the virtual start. No
    reverse, nearby crossing, or arbitrary XYZ connector is inferred. The
    original graph stays unchanged, including its full directed edge, so a
    later traversal from the original source remains possible. The temporary
    graph identity binds the original byte pin and exact selection. This is
    model geometry, not source-to-live position or traversal evidence.
    """
    # Never turn a review-only source graph into a synthetic execution graph.
    require(graph.classification == "SYNTHETIC_MODEL_ONLY", "edge start requires a synthetic graph")
    require(isinstance(edge_id, str) and edge_id in graph.edges, "unknown start edge")
    require(isinstance(blocked_edges, (list, tuple)) and len(blocked_edges) <= MAX_EDGES
            and all(isinstance(e, str) and e in graph.edges for e in blocked_edges),
            "unknown or invalid blocked edge")
    require(edge_id not in blocked_edges, "selected start edge is blocked")
    t = _number(fraction, "edge fraction")
    require(0. < t < 1., "edge fraction must be strictly between 0 and 1")
    edge = graph.edges[edge_id]
    a, b = graph.nodes[edge.source].xyz, graph.nodes[edge.target].xyz
    pos = tuple(x + (y-x)*t for x, y in zip(a, b))
    # Refuse numerically degenerate starts or coincidence with an authored
    # node: such positions require explicit node selection, not a new alias.
    prefix, suffix = math.dist(a, pos), math.dist(pos, b)
    require(prefix > 1e-9 and suffix > 1e-9, "edge start too close to endpoint")
    require(all(pos != node.xyz for node in graph.nodes.values()),
            "edge start coincides with an authored node")
    selection = {"schema": "taxi.local-edge-start/1",
                 "classification": "SYNTHETIC_MODEL_ONLY",
                 "sourceGraphSHA256": graph.sha256, "edgeId": edge_id,
                 "fraction": t, "startXYZ": list(pos), "sourceNode": edge.source,
                 "targetNode": edge.target, "remainingDistance": suffix,
                 "physicalQualification": False, "productionInputAuthorized": False,
                 "gameInputSent": False}
    digest = hashlib.sha256(json.dumps(selection, sort_keys=True, separators=(",", ":"),
                                       allow_nan=False).encode()).hexdigest()
    # Allocate bounded deterministic identifiers without shadowing user IDs.
    def unused(prefix, existing):
        i = 0
        while f"{prefix}-{i}" in existing:
            i += 1
        return f"{prefix}-{i}"
    node_id = unused("query-start", graph.nodes)
    suffix_id = unused("query-suffix", graph.edges)
    nodes = dict(graph.nodes)
    edges = dict(graph.edges)
    nodes[node_id] = Node(node_id, pos, "guide", None)
    edges[suffix_id] = Edge(suffix_id, node_id, edge.target, suffix)
    derived = Graph(graph.map_id, digest, nodes, edges, dict(graph.destinations),
                    graph.classification)
    return derived, node_id, {**selection, "derivedGraphSHA256": digest,
                              "startNode": node_id, "suffixEdgeId": suffix_id}


def _bearing(a, b):
    """Synthetic plant heading in the XZ plane, with zero facing +X."""
    return math.degrees(math.atan2(b[2]-a[2], b[0]-a[0]))


def _smooth_shortest_tie(graph, neighbors, cost, nodes, edges):
    """Prefer lower angular travel on the shortest prefixes discovered by A*.

    Never relax distance, infer links, or alter the original required stops.
    Each positive-length edge increases prefix cost, so process the available
    shortest paths once in distance order. Keep one best prefix per incoming
    edge: two arrivals at a junction can favor different outgoing headings.
    """
    if len(nodes) < 3 or graph.classification != "SYNTHETIC_MODEL_ONLY":
        return nodes, edges
    start, goal = nodes[0], nodes[-1]
    barriers = [node for node in nodes[1:-1] if graph.nodes[node].kind != "guide"]
    barriers.append(goal)
    # State is (total turn, edge sequence, arrival bearing). The initial
    # direction is free because plan_route has no measured starting yaw.
    states = {start: [(0., (), None)]}
    for source in sorted(cost, key=lambda n: (cost[n], n)):
        if source not in states or cost[source] >= cost[goal]:
            continue
        boundary = next(node for node in barriers if cost[node] > cost[source])
        for edge in neighbors[source]:
            target = edge.target
            end = cost[source] + edge.length
            if cost.get(target) != end or end <= cost[source]:
                continue
            # The next binding vertex must be reached at its original arc.
            # Reject jumps across it and detours adding a different obligation.
            if target != boundary and (
                    end >= cost[boundary] or graph.nodes[target].kind != "guide"):
                continue
            bearing = _bearing(graph.nodes[source].xyz, graph.nodes[target].xyz)
            turn, prefix = min(
                (total + (0. if previous is None else abs(_angle_delta(bearing, previous))), path)
                for total, path, previous in states[source])
            states.setdefault(target, []).append((turn, prefix + (edge.id,), bearing))
    if goal not in states:
        return nodes, edges
    turn, best, _ = min(states[goal])
    headings = [_bearing(graph.nodes[a].xyz, graph.nodes[b].xyz) for a, b in zip(nodes, nodes[1:])]
    original = sum(abs(_angle_delta(b, a)) for a, b in zip(headings, headings[1:]))
    if turn >= original - 1e-9:
        return nodes, edges
    return [start] + [graph.edges[e].target for e in best], list(best)


def plan_route(graph: Graph, start: str, destination: str, *, blocked_edges=()):
    """Compute shortest available directed path by A* with a Euclidean heuristic.

    Edge cost is its explicit length, so straight-line distance is a
    consistent lower bound. Stable neighbor/heap ordering breaks equal-cost
    ties reproducibly; no unknown edge, reversal or snap is allowed.
    """
    require(isinstance(start, str) and start in graph.nodes, "unknown start node")
    require(isinstance(destination, str) and destination in graph.destinations, "unknown destination")
    require(isinstance(blocked_edges, (list, tuple)) and len(blocked_edges) <= MAX_EDGES
            and all(isinstance(e, str) and e in graph.edges for e in blocked_edges),
            "unknown or invalid blocked edge")
    blocked = set(blocked_edges)
    label, goal = graph.destinations[destination]
    base = {"schema": "taxi.local-route-plan/1", "classification": graph.classification,
            "mapId": graph.map_id, "graphSHA256": graph.sha256, "startNode": start,
            "destinationId": destination, "destinationLabel": label, "destinationNode": goal,
            "blockedEdges": sorted(blocked), "physicalQualification": False,
            "productionInputAuthorized": False, "gameInputSent": False}
    neighbors = {node: [] for node in graph.nodes}
    for edge in sorted(graph.edges.values(), key=lambda e: e.id):
        if edge.id not in blocked:
            neighbors[edge.source].append(edge)
    cost = {start: 0.}
    parent = {}
    def heuristic(node):
        return math.dist(graph.nodes[node].xyz, graph.nodes[goal].xyz)
    queue = [(heuristic(start), 0., start)]
    while queue:
        _, g, node = heapq.heappop(queue)
        if g != cost[node]:
            continue  # stale entry after discovering a shorter prefix
        if node == goal:
            path_nodes, path_edges = [node], []
            while node != start:
                prev, edge = parent[node]
                path_edges.append(edge)
                path_nodes.append(prev)
                node = prev
            path_nodes.reverse()
            path_edges.reverse()
            path_nodes, path_edges = _smooth_shortest_tie(
                graph, neighbors, cost, path_nodes, path_edges)
            points = []
            for index, node in enumerate(path_nodes):
                record = graph.nodes[node]
                kind = ("destination" if index == len(path_nodes)-1 else
                        "guide" if index == 0 else record.kind)
                points.append({"name": node, "kind": kind, "xyz": list(record.xyz)})
            return {**base, "status": "already-at-destination" if start == goal else "route-found",
                    "nodes": path_nodes, "edges": path_edges, "points": points, "distance": g}
        for edge in neighbors[node]:
            new = g + edge.length
            if new < cost.get(edge.target, math.inf):
                cost[edge.target] = new
                parent[edge.target] = (node, edge.id)
                heapq.heappush(queue, (new + heuristic(edge.target), new, edge.target))
    return {**base, "status": "no-route", "nodes": [], "edges": [], "points": [], "distance": None}


def _steering_metrics(journey):
    """Measure the applied trajectory, including delayed turns and final corrections."""
    turn = peak = stationary = 0.
    reversals = 0
    for leg in journey["legs"]:
        report = leg["journey"]
        approach = report["approach"]
        # Count actual time spent stopped during approach, including
        # in-place turning. Do not count mandatory dwell or final drain.
        stationary += approach["metrics"]["elapsedSeconds"] - approach["metrics"]["forwardSeconds"]
        peak = max(peak, approach["metrics"]["maxCrossTrackErrorXZ"])
        # Phase boundaries repeat the same pose. Zero changes are harmless.
        # Each model step turns less than 180 degrees, so wrap is unambiguous.
        previous = leg["initialYawDegrees"]
        direction = 0
        for phase in (approach["frames"], report["passiveDrain"].get("observations", ()),
                      (report["terminalCorrection"] or {}).get("frames", ())):
            for frame in phase:
                yaw = frame["yawDegrees"]
                change = _angle_delta(yaw, previous)
                previous = yaw
                turn += abs(change)
                # Ignore sub-degree-per-second jitter when counting switches,
                # but retain every increment in total angular travel.
                if abs(change) > .1:
                    sign = 1 if change > 0 else -1
                    if direction and sign != direction:
                        reversals += 1
                    direction = sign
    return {"lookahead": journey["model"]["lookahead"], "speed": journey["model"]["speed"],
            "settledWithObligations": journey["allObligationsObserved"],
            "stationaryApproachSeconds": stationary,
            "cornering": journey["model"].get("cornering", False),
            "steadyHeading": journey["model"].get("steadyHeading", False),
            "seconds": journey["totalElapsedSeconds"], "turnDegrees": turn,
            "turnReversals": reversals, "maxApproachErrorXZ": peak}


def _follow_guides(trace, policy, delay_steps):
    """Select a verified synthetic replay without deleting route geometry.

    The model projects actual displacement onto the ordered path. Changing
    the steering horizon can look beyond several guides, but never changes
    that progress calculation, graph connectivity or required witnesses.
    """
    chosen = run_constrained_journey(trace, policy, delay_steps=delay_steps)
    baseline = selected = _steering_metrics(chosen)
    # Short or perfectly straight trips cannot improve on zero turning.
    if (any(point.kind == "guide" for point in trace.points[1:-1])
            and (not baseline["settledWithObligations"] or baseline["turnDegrees"] > 1e-9)):
        # Shorter horizons are recovery options only. A slower model can
        # handle tightly spaced reversals where a broad lookahead stalls.
        # Bound the search to these fixed profiles, all with the same budgets.
        profiles = [(2.25, 3.), (3., 3.), (4., 3.)]
        if not baseline["settledWithObligations"]:
            profiles.extend(((.5, 3.), (.75, 1.5), (.5, 1.5)))
        for horizon, speed in profiles:
            trial = run_constrained_journey(trace, policy, delay_steps=delay_steps,
                                            lookahead=horizon, speed=speed)
            if not trial["allObligationsObserved"]:
                continue
            metrics = _steering_metrics(trial)
            # Do not trade a wide corner cut for a smoother score. This is
            # a synthetic tracking limit, never evidence of free terrain.
            if metrics["maxApproachErrorXZ"] > trace.arrival_tolerance_xz:
                continue
            if baseline["settledWithObligations"] and (
                    metrics["seconds"] > baseline["seconds"] + 1e-9
                    or metrics["turnReversals"] > baseline["turnReversals"]):
                continue
            if (not selected["settledWithObligations"]
                    or metrics["turnDegrees"] < selected["turnDegrees"] - 1e-9):
                chosen, selected = trial, metrics
    # A successful trip with zero turn needs no smoothing. A failed
    # trip with zero turn may simply have run past its first corner
    # before any requested turn took effect. Always try recovery there.
    if not selected["settledWithObligations"] or selected["turnDegrees"] > 1e-9:
        # Hold the reference fixed so candidate order cannot make a
        # low-angle but wobbly trial disqualify a steadier one.
        def rank(row):
            return row["turnReversals"], row["turnDegrees"], row["seconds"]

        def evaluate(horizons, reference, *, cornering=False):
            """Compare each profile against the same verified incumbent."""
            nonlocal chosen, selected
            for horizon in dict.fromkeys(horizons):
                trial = run_constrained_journey(trace, policy, delay_steps=delay_steps,
                                                lookahead=horizon, speed=reference["speed"],
                                                steady_heading=True, cornering=cornering)
                if not trial["allObligationsObserved"]:
                    continue
                metrics = _steering_metrics(trial)
                if metrics["maxApproachErrorXZ"] > trace.arrival_tolerance_xz:
                    continue
                if reference["settledWithObligations"] and (
                        metrics["seconds"] > reference["seconds"] + 1e-9
                        or metrics["turnDegrees"] > reference["turnDegrees"] + 1e-9):
                    continue
                if (cornering and reference["settledWithObligations"]
                        and metrics["stationaryApproachSeconds"] > reference["stationaryApproachSeconds"] + 1e-9):
                    continue
                if not selected["settledWithObligations"] or rank(metrics) < rank(selected):
                    chosen, selected = trial, metrics
                    if selected["turnDegrees"] <= 1e-9:
                        break

        evaluate((selected["lookahead"], 4., 3., 1.5), selected)
        # Give tighter steering a chance only after the ordinary profiles.
        # These short horizons are 4.5 and 3.5 nominal 0.3-unit strides.
        # Keep the best prior trip if a corner trial sacrifices progress,
        # comfort or the original audit in exchange for fewer reversals.
        if len(trace.points) > 2 and (
                not selected["settledWithObligations"] or selected["turnDegrees"] > 1e-9):
            evaluate((1.35, 1.05), selected, cornering=True)
    return chosen, {"baseline": baseline, "selected": selected}


def run_local_journey(graph: Graph, start: str, destination: str, *, blocked_edges=(),
                      initial_yaw=None, delay_steps=0):
    """Plan then run the existing constrained ideal-model journey to settlement.

    A route's internal hard stops and mandatory regions are preserved. The
    start is an exact named graph node (no unverified position connector).
    A failed controller leg is retained, never relabeled as arrival.
    """
    # Source-world candidate routes must not enter the ideal synthetic plant.
    require(graph.classification == "SYNTHETIC_MODEL_ONLY", "only synthetic graphs can execute the model")
    plan = plan_route(graph, start, destination, blocked_edges=blocked_edges)
    result = {"schema": "taxi.local-journey/1", "classification": "SYNTHETIC_MODEL_ONLY",
              "plan": plan, "status": plan["status"], "journey": None,
              "physicalQualification": False, "productionInputAuthorized": False,
              "gameInputSent": False}
    if plan["status"] != "route-found":
        return result
    points = tuple(Point(p["name"], p["kind"], tuple(p["xyz"])) for p in plan["points"])
    require(sum(p.kind in ("hard_stop", "destination") for p in points) <= 8,
            "selected route exceeds current controller stop budget")
    # The ideal plant moves along (cos(yaw), sin(yaw)) in XZ. Match
    # that convention only for default synthetic starts.
    if initial_yaw is None:
        a, b = points[0].xyz, points[1].xyz
        initial_yaw = _bearing(a, b)
    yaw = _number(initial_yaw, "initial yaw")
    require(abs(yaw) <= 1e6, "initial yaw exceeds model bounds")
    trace_hash = hashlib.sha256(json.dumps(
        {"graphSHA256": graph.sha256, "nodes": plan["nodes"], "edges": plan["edges"],
         "initialYaw": yaw}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    trace = MovementTrace("synthetic", {"generator": "taxi-local-graph/1"}, FRAME.copy(),
                          graph.map_id + ":" + start + ":" + destination,
                          points, .3, 0., 1.,
                          (PoseSample(0., points[0].xyz, yaw),), (), trace_hash, None)
    regions = []
    for index, p in enumerate(points):
        if p.kind == "mandatory_passage":
            lo, hi = graph.nodes[p.name].region
            regions.append({"pointIndex": index, "minXYZ": list(lo), "maxXYZ": list(hi)})
    policy = {"schema": "taxi.synthetic-route-constraints/1", "traceSHA256": trace_hash,
              "maxSampleGapSeconds": .2, "stopDwellSeconds": .3, "stopYTolerance": .1,
              "passageRegions": regions}
    journey, steering = _follow_guides(trace, policy, delay_steps)
    return {**result, "status": "model-arrived" if journey["allObligationsObserved"] else "model-blocked",
            "journey": journey, "steering": steering}


def main(argv=None):
    """Local-only CLI. Exit 0 success, 1 no route/model blocked, 2 invalid input."""
    parser = argparse.ArgumentParser(prog="rift-taxi-local", description=__doc__)
    parser.add_argument("--map", type=Path, help="local graph JSON; omit for the bundled synthetic demo")
    parser.add_argument("--map-sha256", help="optional exact external graph byte pin")
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("destinations", help="list local destinations and valid start nodes")
    locate = sub.add_parser("locate", help="review authored nodes near an XYZ; no snapping")
    locate.add_argument("--xyz", nargs=3, type=float, required=True)
    locate.add_argument("--limit", type=int, default=5)
    for action in ("plan", "journey"):
        command = sub.add_parser(action, help="compute route" if action == "plan" else "plan and run synthetic model")
        start = command.add_mutually_exclusive_group(required=True)
        start.add_argument("--start", help="exact authored node ID")
        start.add_argument("--start-xyz", nargs=3, type=float,
                           help="exact authored XYZ; use locate for nearby candidates")
        start.add_argument("--start-edge", help="explicit directed synthetic edge ID")
        command.add_argument("--edge-fraction", type=float,
                             help="strict interior fraction along --start-edge (0 to 1)")
        command.add_argument("--destination", required=True)
        command.add_argument("--blocked-edge", action="append", default=[])
        if action == "journey":
            command.add_argument("--initial-yaw", type=float)
            command.add_argument("--delay-steps", type=int, default=0)
        command.add_argument("--out", type=Path, help="exclusive new full JSON report")
    args = parser.parse_args(argv)
    try:
        if args.map is None:
            require(args.map_sha256 is None, "map pin requires an explicit file")
            graph = demo_graph()
        else:
            raw = _read_bounded(args.map, MAX_GRAPH_BYTES, "local graph")
            if args.map_sha256 is not None:
                require(re.fullmatch(r"[0-9a-fA-F]{64}", args.map_sha256)
                        and hashlib.sha256(raw).hexdigest() == args.map_sha256.lower(), "map SHA mismatch")
            graph = decode_graph(raw)
        if args.operation == "destinations":
            print(json.dumps({"mapId": graph.map_id, "classification": "SYNTHETIC_MODEL_ONLY",
                              "destinations": [{"id": i, "label": label, "node": node}
                                               for i, (label, node) in sorted(graph.destinations.items())],
                              "startNodes": sorted(graph.nodes)}, indent=2))
            return 0
        if args.operation == "locate":
            location = locate_start(graph, args.xyz, limit=args.limit)
            print(json.dumps(location, indent=2, allow_nan=False))
            return 0 if location["startNode"] is not None else 1
        selection = None
        require((args.start_edge is None) == (args.edge_fraction is None),
                "--start-edge and --edge-fraction must be supplied together")
        if args.start_edge is not None:
            graph, args.start, selection = bind_edge_start(
                graph, args.start_edge, args.edge_fraction, blocked_edges=args.blocked_edge)
        if args.start_xyz is not None:
            selection = locate_start(graph, args.start_xyz)
            require(selection["startNode"] is not None,
                    "position is not an exact authored node; use locate to review candidates")
            args.start = selection["startNode"]
        if args.out is not None:
            require(not args.out.exists() and not args.out.is_symlink(), "output already exists")
        if args.operation == "plan":
            result = plan_route(graph, args.start, args.destination, blocked_edges=args.blocked_edge)
        else:
            result = run_local_journey(graph, args.start, args.destination, blocked_edges=args.blocked_edge,
                                       initial_yaw=args.initial_yaw, delay_steps=args.delay_steps)
        if selection is not None:
            # Preserve the original node/edge query and its source binding.
            # A virtual start is confined to its selected directed suffix.
            result["startSelection"] = selection
        if args.out is not None:
            with args.out.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(result, stream, indent=2, allow_nan=False)
                stream.write("\n")
        # Show a compact operational result; detailed frame evidence is optional.
        plan = result.get("plan", result)
        print(json.dumps({"status": result["status"], "mapId": graph.map_id,
                          "destination": plan["destinationLabel"], "nodes": plan["nodes"],
                          "edges": plan["edges"], "distance": plan["distance"],
                          "classification": "SYNTHETIC_MODEL_ONLY",
                          **({"steering": result["steering"]} if "steering" in result else {}),
                          **({"startSelection": selection} if selection is not None else {})},
                         indent=2, allow_nan=False))
        return 1 if result["status"] in ("no-route", "model-blocked") else 0
    except (TraceError, OSError, ValueError, OverflowError, RecursionError) as exc:
        parser.exit(2, f"Local Taxi refused: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
