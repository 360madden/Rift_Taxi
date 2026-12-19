"""Build a locally searchable directed graph from pinned RiftWorld path exports.

This is the first real source-geometry adapter for Taxi's local A* planner.
Read only existing, explicitly pinned catalog packages. Preserve source XYZ
(including height) and point order; never flatten the map, manufacture a
connector, reverse an edge, or import a sibling application. Exact shared
endpoints within one world/frame/patch/navigation-build scope can join the
candidate network for offline review. A route is not a collision certificate
or a live movement authorization. Python 3.11+, standard library only.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path

from .contracts import TraceError, _number, _read_bounded, _strict_json
from .local_taxi import Graph, Node, Edge, MAX_EDGES, coordinates, plan_route
from .world_candidate_review import content_id, require, xyz
from .world_route_catalog import _catalog, open_catalog_package, scoped_packages

CLASSIFICATION = "OFFLINE_REVIEW_ONLY"
MAX_SAVED_PLAN_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class WorldGraph:
    """A graph plus exact source identities and alias-to-node mapping.

    Route IDs are convenient destination keys; labels retain the catalog's
    destination ID. Multiple variants of a goal with different snaps remain
    separately selectable, rather than inventing a shared connector.
    """
    graph: Graph
    scope: dict
    aliases: dict
    routes: dict
    edge_sources: dict


def load_world_graph(catalog, *, catalog_sha256, anchor_route):
    """Build the connected review graph for one explicit catalog route scope.

    Anchor selection avoids asking a user to manually retype frame/build
    hashes. All matching packages are verified before use. A different
    navigation build is excluded, even if its XYZ values look similar.
    Only ordinary START/interior/END sequences are supported in this slice;
    unknown/off-mesh flags are refused rather than silently followed.
    """
    root, rows = _catalog(catalog, catalog_sha256)
    anchor = next((row for row in rows if row["routeId"] == anchor_route), None)
    require(anchor is not None, "unknown anchor route")
    first = open_catalog_package(root, anchor)
    scope = {k: anchor[k] for k in ("sourceWorld", "frameSHA256", "patchId")}
    scope["buildId"] = first["buildId"]
    # Same source-world name is insufficient: retain and compare the full
    # source world metadata before joining any independently exported paths.
    scope["worldMetadataSHA256"] = content_id(first["world"])
    scope["coordinates"] = first["coordinates"]
    scope["catalogSHA256"] = catalog_sha256
    nodes, edges, destinations, aliases, routes, sources = {}, {}, {}, {}, {}, {}
    # Endpoint sharing is exact-coordinate only and within this same scope.
    # Interior vertices stay route-local, even at coincident coordinates:
    # intersecting lines are not independently established transitions.
    endpoints = {}
    admitted, _, identity = scoped_packages(
        root, rows, source_world=scope["sourceWorld"], frame_sha256=scope["frameSHA256"],
        patch_id=scope["patchId"], build_id=scope["buildId"])
    require(identity == scope["worldMetadataSHA256"], "anchor world metadata mismatch")
    for row, review in admitted:
        points = review["points"]
        route = row["routeId"]
        require(len(edges) + len(points) - 1 <= MAX_EDGES, "review graph edge bound exceeded")
        chain = []
        for index, point in enumerate(points):
            last = index == len(points) - 1
            # Detour straight-path START/END flags are retained; other
            # flags may require separate traversal handling. No guesswork.
            require(point["flags"] == (1 if index == 0 else 2 if last else 0),
                    "unsupported path flags in " + route)
            position = xyz(point["xyz"])
            alias = f"{route}:{index}"
            if index == 0 or last:
                node_id = endpoints.setdefault(position, alias)
            else:
                node_id = alias
            if node_id not in nodes:
                nodes[node_id] = Node(node_id, position, "guide", None)
            aliases[alias] = node_id
            chain.append(node_id)
            if index == 0:
                continue
            previous = chain[index - 1]
            length = math.dist(nodes[previous].xyz, position)
            require(previous != node_id and length > 0., "zero-length candidate segment")
            edge_id = f"{route}:edge:{index-1}"
            edges[edge_id] = Edge(edge_id, previous, node_id, length)
            sources[edge_id] = {
                "routeId": route, "packageId": row["packageId"],
                "candidateId": review["candidateId"],
                "fromPointId": points[index-1]["id"], "toPointId": point["id"],
                "fromFlags": points[index-1]["flags"], "toFlags": point["flags"],
            }
        destinations[route] = (row["destinationId"], chain[-1])
        routes[route] = {
            "destinationId": row["destinationId"], "startNode": f"{route}:0",
            "goalNode": f"{route}:{len(points)-1}", "pointCount": len(points),
            "packageId": row["packageId"], "candidateId": review["candidateId"],
            "source": review["source"], "query": review["query"],
            "endpointOffsets": review["endpointOffsets"], "sourceEvidence": review["sourceEvidence"],
        }
    # Stable semantic ID covers the catalog, chosen build, exact admitted
    # source packages and the construction rule. No raw asset is copied.
    graph_sha = content_id({"schema": "taxi.world-review-graph/1", "scope": scope,
                            "packageIds": [routes[key]["packageId"] for key in sorted(routes)],
                            "joinRule": "exact-shared-endpoints-only"})
    graph = Graph("world-review-" + graph_sha[:16], graph_sha, nodes, edges,
                  destinations, CLASSIFICATION)
    return WorldGraph(graph, scope, aliases, routes, sources)


def describe_world_graph(world):
    """Expose selectable source-coordinate points and destination labels."""
    return {"schema": "taxi.world-review-graph/1", "classification": CLASSIFICATION,
            "graphSHA256": world.graph.sha256, "scope": world.scope,
            "destinations": [{"routeId": key, **row} for key, row in sorted(world.routes.items())],
            "startNodes": [{"id": alias, "xyz": list(world.graph.nodes[node].xyz)}
                           for alias, node in sorted(world.aliases.items())],
            "physicalQualification": False, "productionInputAuthorized": False,
            "gameInputSent": False}


def _resolve_start(world, start, start_xyz):
    """Share the exact source-selection boundary between preview and inventory."""
    require(world.graph.classification == CLASSIFICATION, "review graph required")
    require((start is None) != (start_xyz is None), "choose one start node or exact XYZ")
    if start is not None:
        require(isinstance(start, str) and start in world.aliases, "unknown start alias")
        return world.aliases[start]
    position = coordinates(start_xyz)
    matches = [key for key, row in world.graph.nodes.items() if row.xyz == position]
    require(len(matches) == 1, "start XYZ absent or ambiguous; select an explicit node")
    return matches[0]


def destination_availability(world, *, start=None, start_xyz=None, blocked_edges=()):
    """Inventory reachable *snapped* goals from one explicit review source.

    A single directed connectivity walk is O(V+E); unlike repeated A* calls
    it need not compute paths or costs for every destination in the picker.
    Only existing edges contribute. Blocked links, disconnected components,
    and coincident but distinct nodes retain their existing topology. Actual
    route selection remains the shared A* planner's responsibility.
    """
    node = _resolve_start(world, start, start_xyz)
    graph = world.graph
    require(isinstance(blocked_edges, (list, tuple)) and len(blocked_edges) <= MAX_EDGES
            and all(isinstance(e, str) and e in graph.edges for e in blocked_edges),
            "unknown or invalid blocked edge")
    blocked = set(blocked_edges)
    neighbors = {key: [] for key in graph.nodes}
    for edge in graph.edges.values():
        if edge.id not in blocked:
            neighbors[edge.source].append(edge.target)
    # Mark on discovery so cycles and parallel directed edges cannot
    # repeatedly enqueue the same vertex.
    reached = {node}
    pending = [node]
    while pending:
        for target in neighbors[pending.pop()]:
            if target not in reached:
                reached.add(target)
                pending.append(target)
    rows = []
    for route, (label, goal) in sorted(graph.destinations.items()):
        status = ("already-at-destination" if goal == node else
                  "reachable" if goal in reached else "no-route")
        rows.append({"routeId": route, "destinationId": label,
                     "destinationNode": goal, "status": status})
    return {"schema": "taxi.world-destination-availability/1",
            "classification": CLASSIFICATION, "graphSHA256": graph.sha256,
            "scope": world.scope, "startNode": node, "requestedStartAlias": start,
            "blockedEdges": sorted(blocked), "destinations": rows,
            "reachableCount": sum(row["status"] != "no-route" for row in rows),
            "endpointConnectorsVerified": False, "transformQualified": False,
            "corridorClearanceVerified": False, "physicalQualification": False,
            "productionInputAuthorized": False, "gameInputSent": False}


def plan_world_route(world, *, destination, start=None, start_xyz=None, blocked_edges=()):
    """Find a route from an explicit graph point, not a guessed start snap.

    An exact XYZ match is useful for a source-coordinate selection, but
    multiple distinct same-XYZ nodes are ambiguous. The caller must select
    the intended node. Return exact requested/snapped goal differences and
    source edge bindings along with the local A* result.
    """
    node = _resolve_start(world, start, start_xyz)
    result = plan_route(world.graph, node, destination, blocked_edges=blocked_edges)
    return {**result, "scope": world.scope, "requestedStartAlias": start,
            "destinationSource": world.routes[destination],
            "edgeSources": [world.edge_sources[key] for key in result["edges"]],
            "endpointConnectorsVerified": False, "transformQualified": False,
            "corridorClearanceVerified": False}


def review_detours(world, *, destination, start=None, start_xyz=None,
                   blocked_edges=(), max_checks=32, limit=5):
    """Compare bounded single-edge exclusion alternatives on the primary path.

    Reuse the existing A* planner with exactly one extra excluded edge per
    trial. Distinct directed edge sequences are ranked by full 3D distance,
    then edge IDs, with all tested exclusions that produced that sequence.
    This is not an exhaustive k-shortest-path algorithm or a claim that
    alternate geometry is physically traversable. The deterministic prefix
    of primary edges inspected is explicit, including failed trials.
    """
    require(type(max_checks) is int and 1 <= max_checks <= 64,
            "detour checks must be 1..64")
    require(type(limit) is int and 1 <= limit <= 10, "detour limit must be 1..10")
    primary = plan_world_route(world, destination=destination, start=start,
                               start_xyz=start_xyz, blocked_edges=blocked_edges)
    checked = []
    unique = {}
    # Use the canonical primary exclusions; a trial never drops a caller's
    # existing exclusion. A primary-path edge cannot already be blocked.
    base = primary["blockedEdges"]
    for edge in primary["edges"][:max_checks]:
        plan = plan_world_route(world, destination=destination, start=start,
                                start_xyz=start_xyz, blocked_edges=base+[edge])
        checked.append({"excludedEdge": edge, "status": plan["status"]})
        if plan["status"] != "route-found":
            continue
        signature = tuple(plan["edges"])
        if signature not in unique:
            unique[signature] = {"excludeEdge": edge, "equivalentExclusions": [],
                                 "distanceIncrease": plan["distance"]-primary["distance"],
                                 "plan": plan}
        unique[signature]["equivalentExclusions"].append(edge)
    alternatives = sorted(unique.values(), key=lambda row:
                          (row["plan"]["distance"], tuple(row["plan"]["edges"])))
    return {"schema": "taxi.world-detour-review/1", "classification": CLASSIFICATION,
            "graphSHA256": world.graph.sha256, "primary": primary,
            "checked": checked, "checkedCount": len(checked),
            "primaryEdgeCount": len(primary["edges"]),
            "allPrimaryEdgesChecked": len(checked) == len(primary["edges"]),
            "alternativeCount": len(alternatives), "alternatives": alternatives[:limit],
            "maxChecks": max_checks, "limit": limit,
            "status": ("detours-found" if alternatives else
                       "no-detour-in-checked-edges" if primary["status"] == "route-found"
                       else primary["status"]),
            "physicalQualification": False, "productionInputAuthorized": False,
            "gameInputSent": False}


def review_exclusions(world, *, destination, start=None, start_xyz=None,
                      blocked_edges=(), max_checks=32, limit=5):
    """Explain a failed offline route without relaxing exclusions automatically.

    First distinguish disconnected topology from a route made unavailable by
    the caller's exclusions. When a route exists in the unfiltered graph,
    test removal of ONE existing exclusion at a time. The deterministic
    sorted prefix is bounded; a negative result is not proof that multiple
    removals cannot restore a route. Keep only the best requested number of
    candidate plans in memory. All distances are source-space 3D lengths.
    Neither this diagnostic nor its candidate plans authorize movement.
    """
    require(type(max_checks) is int and 1 <= max_checks <= 64,
            "exclusion checks must be 1..64")
    require(type(limit) is int and 1 <= limit <= 10,
            "exclusion review limit must be 1..10")
    # Delegate all source, destination and exclusion validation to the same
    # planner used by the desktop and CLI. Its exclusions are canonical.
    current = plan_world_route(world, destination=destination, start=start,
                               start_xyz=start_xyz, blocked_edges=blocked_edges)
    base = current["blockedEdges"]
    checked, alternatives = [], []
    restored_count = 0
    unfiltered_status = None
    if current["status"] != "no-route":
        status = "route-already-available"
    else:
        unfiltered = (plan_world_route(world, destination=destination, start=start,
                                       start_xyz=start_xyz, blocked_edges=[])
                      if base else current)
        unfiltered_status = unfiltered["status"]
        if unfiltered_status == "no-route":
            # Removing restrictions cannot connect disconnected components.
            status = "topology-disconnected"
        else:
            for removed in base[:max_checks]:
                # Preserve every other restriction, even if removing several
                # would produce a shorter route. Never edit the caller's list.
                remaining = [edge for edge in base if edge != removed]
                plan = plan_world_route(world, destination=destination, start=start,
                                        start_xyz=start_xyz, blocked_edges=remaining)
                checked.append({"removedExclusion": removed, "status": plan["status"]})
                if plan["status"] != "route-found":
                    continue
                restored_count += 1
                alternatives.append({"removeExclusion": removed, "plan": plan})
                alternatives.sort(key=lambda row: (row["plan"]["distance"],
                                                   row["removeExclusion"]))
                del alternatives[limit:]
            status = ("single-removal-restores-route" if restored_count else
                      "no-single-removal-in-checked-edges")
    return {"schema": "taxi.world-exclusion-review/1", "classification": CLASSIFICATION,
            "graphSHA256": world.graph.sha256, "current": current,
            "unfilteredStatus": unfiltered_status, "status": status,
            "checked": checked, "checkedCount": len(checked),
            "exclusionCount": len(base), "allExclusionsChecked": len(checked) == len(base),
            "restoringRemovalCount": restored_count, "alternatives": alternatives,
            "maxChecks": max_checks, "limit": limit,
            "exclusionsChanged": False, "physicalQualification": False,
            "productionInputAuthorized": False, "gameInputSent": False}


def _canonical_plan(report):
    """Compare JSON semantics while distinguishing booleans and numbers."""
    return json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save_review_plan(world, path, *, start, destination, blocked_edges=()):
    """Recompute a selection and exclusively save a review-only plan.

    Serialize before opening the file. Keep the same schema as the CLI;
    the original pinned catalog and packages remain external prerequisites.
    """
    plan = plan_world_route(world, start=start, destination=destination,
                            blocked_edges=blocked_edges)
    raw = (json.dumps(plan, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= MAX_SAVED_PLAN_BYTES, "saved plan exceeds size bound")
    with Path(path).open("xb") as stream:
        stream.write(raw)
    return plan


def load_review_plan(world, path):
    """Recompute a bounded saved plan against the admitted graph.

    Only the source/destination/exclusions are used as query inputs. Every
    saved field, including provenance and authority flags, must agree with
    the recomputation. Return the newly computed report, not the saved
    object. This verifies consistency, not physical clearance or authenticity.
    """
    saved = _strict_json(_read_bounded(Path(path), MAX_SAVED_PLAN_BYTES,
                                     "saved review plan"), "saved review plan")
    require(isinstance(saved, dict) and saved.get("schema") == "taxi.local-route-plan/1"
            and saved.get("classification") == CLASSIFICATION
            and saved.get("graphSHA256") == world.graph.sha256,
            "saved plan schema, classification or graph identity mismatch")
    node = saved.get("startNode")
    require(isinstance(node, str) and node in world.graph.nodes, "unknown saved source node")
    require("requestedStartAlias" in saved and "blockedEdges" in saved, "missing saved selection")
    alias = saved["requestedStartAlias"]
    # Exact XYZ CLI plans have no alias. Re-resolve the canonical node's
    # coordinates via the original exact-match/ambiguity gate.
    selection = {"start": alias} if alias is not None else {
        "start_xyz": list(world.graph.nodes[node].xyz)}
    fresh = plan_world_route(world, destination=saved.get("destinationId"),
                             blocked_edges=saved["blockedEdges"], **selection)
    require(_canonical_plan(saved) == _canonical_plan(fresh),
            "saved plan differs from current local recomputation")
    return fresh


def review_position(world, *, position, max_xz, max_y, limit=12):
    """Inspect nearby vertices and directed segments in source coordinates.

    This is a geometric review of a caller-supplied XYZ, not localization,
    collision clearance, an execution start, or a connector. Each edge uses
    the clamped closest point in full 3D; horizontal/vertical thresholds are
    applied to that particular projection, not a swept corridor. Distinct
    overlapping edges and vertices remain separate candidates.
    """
    require(world.graph.classification == CLASSIFICATION, "review graph required")
    query = coordinates(position)
    h, v = _number(max_xz, "max XZ"), _number(max_y, "max Y")
    require(0 <= h <= 100 and 0 <= v <= 100, "position review limits must be 0..100")
    require(type(limit) is int and 1 <= limit <= 64, "candidate limit must be 1..64")

    def distances(point):
        dxz = math.hypot(query[0]-point[0], query[2]-point[2])
        dy = abs(query[1]-point[1])
        return dxz, dy, math.hypot(dxz, dy)

    vertices, segments = [], []
    aliases = {}
    for alias, node_id in sorted(world.aliases.items()):
        aliases.setdefault(node_id, []).append(alias)
    exact = []
    for node in world.graph.nodes.values():
        dxz, dy, d = distances(node.xyz)
        if query == node.xyz:
            exact.append(node.id)
        if dxz <= h and dy <= v:
            vertices.append({"nodeId": node.id, "aliases": aliases[node.id],
                             "xyz": list(node.xyz), "distanceXZ": dxz,
                             "distanceY": dy, "distance3D": d})
    for edge in world.graph.edges.values():
        a, b = world.graph.nodes[edge.source].xyz, world.graph.nodes[edge.target].xyz
        delta = tuple(y-x for x,y in zip(a,b))
        # Use the already validated nonzero edge length for a stable unit
        # direction. Retain exact endpoints when the projection clamps.
        unit = tuple(x/edge.length for x in delta)
        along = math.fsum((q-x)*u for q,x,u in zip(query,a,unit))
        t = max(0., min(1., along/edge.length))
        projection = a if t == 0 else b if t == 1 else tuple(
            x+t*d for x,d in zip(a,delta))
        dxz, dy, d = distances(projection)
        if dxz <= h and dy <= v:
            segments.append({"edgeId":edge.id, "fromNode":edge.source,
                             "toNode":edge.target, "fraction":t,
                             "projectedXYZ":list(projection), "distanceXZ":dxz,
                             "distanceY":dy,"distance3D":d,
                             "edgeSource":world.edge_sources[edge.id]})
    vertices.sort(key=lambda row:(row["distance3D"],row["nodeId"]))
    segments.sort(key=lambda row:(row["distance3D"],row["edgeId"]))
    return {"schema":"taxi.world-position-review/1", "classification":CLASSIFICATION,
            "graphSHA256":world.graph.sha256, "scope":world.scope,
            "queryXYZ":list(query), "limits":{"xz":h,"y":v,"perKind":limit},
            "exactNodeIds":sorted(exact), "vertexCount":len(vertices),
            "segmentCount":len(segments), "vertices":vertices[:limit],
            "segments":segments[:limit], "status":"review-candidates" if vertices or segments else "no-candidates",
            "automaticStartBinding":False, "transformQualified":False,
            "endpointConnectorsVerified":False,"physicalQualification":False,
            "productionInputAuthorized":False,"gameInputSent":False}


def main(argv=None):
    """List a local imported map or plan a route, without connecting to RIFT."""
    p = argparse.ArgumentParser(prog="rift-taxi-world", description=__doc__)
    p.add_argument("catalog", type=Path)
    p.add_argument("--catalog-sha256", required=True)
    p.add_argument("--anchor-route", required=True, help="catalog route selecting one map/build scope")
    sub = p.add_subparsers(dest="operation", required=True)
    sub.add_parser("destinations")
    verify = sub.add_parser("verify-plan", help="recompute a saved review plan against this catalog")
    verify.add_argument("plan_file", type=Path)
    available = sub.add_parser("reachable", help="list graph-reachable review destinations")
    available_start = available.add_mutually_exclusive_group(required=True)
    available_start.add_argument("--start", help="exact source point alias")
    available_start.add_argument("--start-xyz", nargs=3, type=float)
    available.add_argument("--blocked-edge", action="append", default=[])
    available.add_argument("--out", type=Path)
    locate = sub.add_parser("locate", help="review nearby source geometry without snapping")
    locate.add_argument("--xyz", nargs=3, type=float, required=True)
    locate.add_argument("--max-xz", type=float, required=True)
    locate.add_argument("--max-y", type=float, required=True)
    locate.add_argument("--limit", type=int, default=12)
    locate.add_argument("--out", type=Path)
    detour = sub.add_parser("detours", help="review single-edge exclusion alternatives")
    detour.add_argument("--destination", required=True)
    ds = detour.add_mutually_exclusive_group(required=True)
    ds.add_argument("--start")
    ds.add_argument("--start-xyz", nargs=3, type=float)
    detour.add_argument("--blocked-edge", action="append", default=[])
    detour.add_argument("--max-checks", type=int, default=32)
    detour.add_argument("--limit", type=int, default=5)
    detour.add_argument("--out", type=Path)
    exclusions = sub.add_parser("review-exclusions", help="diagnose a blocked review route")
    exclusions.add_argument("--destination", required=True)
    es = exclusions.add_mutually_exclusive_group(required=True)
    es.add_argument("--start")
    es.add_argument("--start-xyz", nargs=3, type=float)
    exclusions.add_argument("--blocked-edge", action="append", default=[])
    exclusions.add_argument("--max-checks", type=int, default=32)
    exclusions.add_argument("--limit", type=int, default=5)
    exclusions.add_argument("--out", type=Path)
    route = sub.add_parser("plan")
    route.add_argument("--destination", required=True, help="route ID from destinations")
    source = route.add_mutually_exclusive_group(required=True)
    source.add_argument("--start", help="exact point alias, e.g. accepted:0")
    source.add_argument("--start-xyz", nargs=3, type=float)
    route.add_argument("--blocked-edge", action="append", default=[])
    route.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    try:
        world = load_world_graph(args.catalog, catalog_sha256=args.catalog_sha256,
                                 anchor_route=args.anchor_route)
        if args.operation == "destinations":
            result = describe_world_graph(world)
        elif args.operation == "verify-plan":
            result = load_review_plan(world, args.plan_file)
        elif args.operation == "reachable":
            result = destination_availability(world, start=args.start, start_xyz=args.start_xyz,
                                              blocked_edges=args.blocked_edge)
        elif args.operation == "detours":
            result = review_detours(world, destination=args.destination, start=args.start,
                                    start_xyz=args.start_xyz, blocked_edges=args.blocked_edge,
                                    max_checks=args.max_checks, limit=args.limit)
        elif args.operation == "review-exclusions":
            result = review_exclusions(world, destination=args.destination, start=args.start,
                                       start_xyz=args.start_xyz, blocked_edges=args.blocked_edge,
                                       max_checks=args.max_checks, limit=args.limit)
        elif args.operation == "locate":
            result = review_position(world, position=args.xyz, max_xz=args.max_xz,
                                     max_y=args.max_y, limit=args.limit)
        else:
            result = plan_world_route(world, destination=args.destination, start=args.start,
                                      start_xyz=args.start_xyz, blocked_edges=args.blocked_edge)
        if getattr(args, "out", None) is not None:
            with args.out.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(result, stream, indent=2, allow_nan=False)
                stream.write("\n")
        print(json.dumps(result, indent=2, allow_nan=False))
        return 1 if result.get("status") in (
            "no-route", "no-candidates", "no-detour-in-checked-edges",
            "topology-disconnected", "no-single-removal-in-checked-edges") else 0
    except (TraceError, OSError, ValueError, OverflowError, RecursionError) as exc:
        p.exit(2, f"World Taxi planning refused: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
