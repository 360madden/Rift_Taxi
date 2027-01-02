"""Build an offline HTML comparison of two runs of Taxi's synthetic course.

From the root: python -B -m scripts.motion_preview.build
Requires the developer tools installed in this directory (see README).
Only the local Python model produces observations. The optional build step
bundles the viewer with Three.js. Neither step opens a game or a browser.
The generated page is not part of the runtime or the Python distribution.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from rift_taxi.ia.motion_lab import MotionLab, _guide
from rift_taxi.ia.navigation import Navigator


class ShortSteps(Navigator):
    """Control case. Retain probes and settling, decline continuous extensions."""

    def begin_run(self, frame, move, now):
        return None


def intervals(edges):
    """Pair nested DOWN/UP events by key. Fail if any key ends unresolved."""
    held, paired = {}, []
    for time, key, down in edges:
        if key not in ("W", "A", "D") or down == (key in held):
            raise ValueError("unbalanced key sequence")
        if down:
            held[key] = time
        else:
            paired.append((held.pop(key), time, key))
    if held:
        raise ValueError("missing release")
    return sorted(paired)


def track(samples, edges, origin, goal):
    """Make a compact, relative track without game or character identifiers.

    Input is time, XYZ in game units, and travel angle (+X toward +Z).
    Align the origin-to-goal axis with negative viewer Z. Keep sample
    timing, including stationary stretches, relative to the first DOWN.
    This is a display transform only. It does not feed navigation.
    """
    edges = list(edges)
    first, last = min(t for t, _, _ in edges), max(t for _, t, _ in edges)
    axis = math.atan2(goal[2]-origin[2], goal[0]-origin[0])
    co, si = math.cos(axis), math.sin(axis)
    rows = []
    for t, (x, y, z), angle in samples:
        if not first-.25 <= t <= last+.5:
            continue
        x, y, z = x-origin[0], y-origin[1], z-origin[2]
        row = [round(v, 5) for v in (t-first, z*co-x*si, y, -x*co-z*si, angle-axis)]
        if rows and row[0] <= rows[-1][0]:
            raise ValueError("non-monotonic display samples")
        rows.append(row)
    if not rows or rows[0][0] > .001 or rows[-1][0] < last-first-.001:
        raise ValueError("missing approach samples")
    keys = [[round(a-first, 5), round(b-first, 5), k] for a, b, k in edges]
    if not all(a < b for a, b, _ in keys):
        raise ValueError("invalid key times")
    return {"rows": rows, "keys": keys, "span": round(last-first, 5)}


def practice(speed=6.4, rate=math.pi):
    """Return a reproducible A/B pair on identical guide speed and turn bindings."""
    goal = _guide(83.)
    tracks = []
    for baseline in (True, False):
        model = MotionLab(speed=speed, rate=rate)
        if baseline:
            model.driver.pilot.nav = ShortSteps()
        result = model.run()
        if not result["modelCompleted"] or not result["released"]:
            raise ValueError("incomplete rehearsal")
        samples = [(t, pos, angle) for t, pos, angle, _ in model.trace]
        edges = intervals((t, k, down) for t, k, down, _ in model.keys)
        tracks.append(track(samples, edges, samples[0][1], goal))
    return dict(recorded=False, range=round(math.hypot(goal[0], goal[2]), 3), tracks=tracks)


def build(scenes, output, *, modules=HERE/"node_modules"):
    """Bundle local code and data in a single file using only local dev tools."""
    page = subprocess.run(["node", str(HERE/"bundle.cjs"), str(modules.resolve())],
                          check=True, stdout=subprocess.PIPE, cwd=HERE).stdout.decode("utf8")
    if page.count("__MOTION_DATA__") != 1:
        raise ValueError("missing data container")
    data = json.dumps(scenes, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page.replace("__MOTION_DATA__", data), encoding="utf8")
    print(f"Offline movement comparison saved to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT/"artifacts"/"taxi-motion.html")
    args = parser.parse_args()
    build([practice(), practice(7.8, 4.5), practice(4.9, -2.5)], args.output)
