"""Read one offline plan or blocked trial on stdin and emit its rehearsal JSON."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from rift_taxi.blocked_trial import MAX_BYTES, loads_trial
from rift_taxi.contracts import TraceError
from rift_taxi.plan_rehearsal import rehearse_bytes
from rift_taxi.route_editor import _map
from rift_taxi.route_plan import dumps_plan, loads_plan
from rift_taxi.route_surface import RouteSurface


def run(raw, data=None):
    """Use only validated settings and the editor's pinned local terrain."""
    if type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise TraceError("expected at most 2 MiB of UTF-8 JSON")
    try:
        plan = loads_plan(raw)
    except TraceError:
        plan, settings = loads_trial(raw)
        raw = dumps_plan(plan).encode("utf-8")
    else:
        settings = dict(scenario="recovered")

    if data is None:
        data = _map(ROOT / "artifacts" / "route-planner")
    if (data.get("alternatingTriangles") is not True or not data.get("terrain")
            or plan["mapId"] != data.get("mapId") or not plan["mapSha256"]
            or plan["mapSha256"] != data.get("mapSha256")):
        raise TraceError("route does not match the pinned terrain")

    surface = RouteSurface(data)
    settings.update(surface_profile=surface.profile, height_at=surface.height_at,
                    validate_sweep=surface.validate_sweep, bridge_bounds=surface.bridge_bounds)
    repeated = settings.pop("repeated", False)
    counts = settings.pop("late_counts", ())
    result = {"model": rehearse_bytes(raw, repeated=repeated, late_counts=counts, **settings)}
    if repeated and len(settings["late_delays"]) > 1 and settings["late_hostiles"] == 2:
        result["singlePairModel"] = rehearse_bytes(raw, repeated=False, **settings)
    for model in result.values():
        model["surfaceModel"] = True
    return result


def main():
    try:
        if len(sys.argv) != 1:
            raise TraceError("expected stdin only")
        result = run(sys.stdin.buffer.read(MAX_BYTES + 1))
        output = json.dumps(result, separators=(",", ":"), allow_nan=False)
    except (OSError, ValueError, TypeError, LookupError, ArithmeticError, RecursionError):
        # Parser errors can contain arbitrary input keys or private paths.
        print("Cannot rehearse this plan or trial on the pinned local map.", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(output.encode("ascii") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
