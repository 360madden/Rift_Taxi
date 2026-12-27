"""Synthetic discovery comparisons, Python 3.11+ and trusted Lupa 2.9 Lua 5.1.

From the checkout run python -B -m scripts.ia_field.bench_discovery --help.
The harness loads the actual scanner and observer against fake public APIs.
It uses one disposable SQLite catalog per workload, no game or network. Only
the requested new JSON file survives. Time is monotonic host elapsed time.
Never infer engine costs, live FPS or actual spawn coverage from this test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics
import sys
import tempfile
from time import perf_counter_ns

from rift_taxi.ia.catalog import Catalog, Note, Origin
from rift_taxi.ia.discovery import Stage

CASES = ("sparse", "crowd", "burst", "churn", "missed", "loading", "combat",
         "none", "far", "hunt", "overload")
MODES = {"stock": 0, "survey8": 8, "survey16": 16, "survey24": 24, "map8": 8, "test96": 8}
ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT/"rift_taxi"/"addon"/"RiftTaxi"


def summary(values):
    """Nearest-rank percentiles. Empty is different from zero cost."""
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return {"n": 0}
    return dict(n=n, maximum=round(ordered[-1], 4),
                **{f"p{p}": round(ordered[math.ceil(n*p/100)-1], 4) for p in (50, 95, 99)})


def delays(results, field="first"):
    """Include every permutation, even those with no successful match."""
    times = [round(r[field]-r["arrival"], 4) if field in r else None for r in results]
    return dict(attempts=len(times), matched=sum(t is not None for t in times), seconds=times)


def reference(db, case):
    """Seed a synthetic map with stale, vertical, wrong-role and plausible sites.

    There are no ephemeral IDs in the catalog. Even an absent objective has
    a convincing but stale mapped location. A warm stage cannot reveal an ID
    that the fresh public observations have yet to expose.
    """
    label = "Kill Gale Wardens" if case == "hunt" else "Disable Storm Legion Automata"
    stage = Stage("z0000000000000001", "q0000000000000002", 1, label+" 0/5", 5)
    area = (70, 10, 0, 50)
    origin = Origin("map", "simulation", "c"*64, "synthetic study")
    x = 180 if case == "far" else 25
    points = [(x, 10, 0), (25, 40, 0), (10, None, 2), (15, 10, 0)]
    for i in range(12):
        points.append((60+6*i, 10, i))
    for i, point in enumerate(points):
        role = "attacker" if i == 3 else "objective"
        db.sighting(Note(stage, origin, role, point, label, area, template="t0000000000000001"))
    def lookup(*, cold=False):
        if cold:
            db.forget_stage()
        return db.rank(stage, (0, 10, 0), build=origin.build, area=area)
    return lookup


def agrees(hints, row):
    """Offline corroboration of a fresh study row, never action eligibility.

    Two units here is a synthetic fixture tolerance. A place without height,
    an unmatched type or a rejected name cannot turn into a valid sighting.
    """
    if row is None or row["reason"] not in ("candidate", "distant") or not row["template"]:
        return False
    point = (row["x"], row["y"], row["z"])
    return any(h.limit == "unchecked" and h.note.template == row["template"]
               and math.dist(point, h.note.point) <= 2 for h in hints)


def _trial(lua, factory, case, mode, quantile, seconds, lookup):
    """Measure work slices, all frames and queue ages on independent clocks.

    Only the scheduler, API doubles and result inspection are inside each
    timed call. A map comparison includes an actual indexed query on entry
    and on simulated reload, then checks places against fresh observations.
    It cannot shortcut the identical observer queue. Engine calls are mocks.
    """
    rate = 96 if mode == "test96" else 48
    setup, tick, results = factory(case, MODES[mode], quantile, rate)
    gc = lua.eval("collectgarbage")
    gc("collect")
    start = peak = gc("count")
    sample = dict(work_us=[], api_us=[], bulk_us=[], frames_us=[], age_s=[],
                  map_us=[], prepared_us=[])
    hints = []
    agreements = 0
    mapped = mode == "map8"
    # Verify the cap on any rolling 60 modeled frames, including transitions.
    window, rolling, high = [0]*60, 0, 0
    for frame in range(seconds*60):
        setup(frame)
        refresh = mapped and (frame == 0 or case == "loading" and frame == 7*60)
        begin = perf_counter_ns()
        if refresh:
            hints = lookup(cold=True)
            looked = perf_counter_ns()
        active, api, n, age, row, bulk = tick()
        if mapped and row is not None:
            agreements += agrees(hints, row)
        elapsed = (perf_counter_ns()-begin)/1000
        sample["frames_us"].append(elapsed)
        if refresh:
            sample["map_us"].append((looked-begin)/1000)
            # Charge cold preparation to the mapped workflow. Separately
            # measure a repeat lookup on those rows, never as a substitute
            # for the first lookup during admission or after loading.
            before = perf_counter_ns()
            repeated = lookup()
            sample["prepared_us"].append((perf_counter_ns()-before)/1000)
            if repeated != hints:
                raise AssertionError("prepared sites changed without an observation")
        if active or refresh:
            sample["work_us"].append(elapsed)
        if api:
            sample["api_us"].append(elapsed)
        if bulk:
            sample["bulk_us"].append(elapsed)
        if age is not None:
            sample["age_s"].append(age)
        index = frame % 60
        rolling += n-window[index]
        window[index] = n
        high = max(high, rolling)
        if frame % 6 == 0:
            peak = max(peak, gc("count"))
    r = dict(results())
    gc("collect")
    r.update(slot_fraction=quantile, retained_kib=round(gc("count")-start, 3),
             work_ms_per_second=round(sum(sample["work_us"])/seconds/1000, 4),
             total_ms_per_second=round(sum(sample["frames_us"])/seconds/1000, 4),
             peak_kib=round(peak-start, 3), rolling_rows=high, agreements=agreements,
             hints=len(hints))
    # Workload accounting must hold even when optional timing is slow.
    if r["falseMatches"] or r["unsafeReads"] or r["errors"]:
        raise AssertionError((case, mode, "invalid candidate, suspended read or API error", r))
    if mode != "stock" and (r["peakBatch"] > MODES[mode] or high > rate or r["peakQueue"] > 384):
        raise AssertionError((case, mode, "queue or rolling budget exceeded", r))
    if case in {"none", "far"} and "first" in r:
        raise AssertionError("a stale or distant site was counted as a nearby match")
    if mapped and case == "none" and (not hints or agreements):
        raise AssertionError("a map shortcut identified an absent unit")
    return r, sample


def _report(cases):
    """Combine identical trial permutations. Persist counters per trial."""
    results = [r for r, _ in cases]
    metrics = {name: summary(v for _, samples in cases for v in samples[name])
               for name in cases[0][1]}
    active = metrics["bulk_us"]
    return dict(first=delays(results), distant=delays(results, "distant"), metrics=metrics,
                bulk_target=active["p95"] <= 250 and active["p99"] <= 500,
                median={k: statistics.median(r[k] for r in results)
                        for k in ("lists", "listed", "lookups", "assist", "batches", "rows",
                                  "rechecks", "observed", "oldest", "peakQueue", "overflows",
                                  "retained_kib", "peak_kib", "rolling_rows", "pairs",
                                  "urgentRows", "normalRows", "urgentWait", "cancelled",
                                  "work_ms_per_second", "total_ms_per_second")},
                trials=results)


def measure(lua, factory, case, directory, repeats=3, seconds=60, pooled=None):
    """Rotate order to reduce warm-up bias. Never rank by favorable ID order."""
    runs = {mode: [] for mode in MODES}
    with Catalog(directory/(case+".sqlite")) as db:
        lookup = reference(db, case)
        for i in range(repeats):
            offset = i % len(MODES)
            order = list(MODES)
            for mode in order[offset:]+order[:offset]:
                # Use the same three ID locations for every method.
                fraction = (.1, .5, .9)[i % 3]
                runs[mode].append(_trial(lua, factory, case, mode, fraction, seconds, lookup))
    values = {mode: _report(rows) for mode, rows in runs.items()}
    if pooled is not None:
        for mode, rows in runs.items():
            for _, sample in rows:
                for key, values_for_key in sample.items():
                    if key != "frames_us":
                        pooled[mode].setdefault(key, []).extend(values_for_key)
    for a, b in zip(values["survey8"]["trials"], values["map8"]["trials"], strict=True):
        # A historical lookup alone cannot change fresh detection time,
        # observed IDs or public calls. Fail instead of claiming a speedup.
        for key in ("first", "distant", "rows", "batches", "lookups", "lists", "observed"):
            if a.get(key) != b.get(key):
                raise AssertionError((case, key, "unexpected map influence on discovery"))
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lupa", type=Path, required=True, help="trusted directory containing lupa")
    parser.add_argument("--out", type=Path, required=True, help="fresh private JSON report")
    parser.add_argument("--repeat", type=int, choices=(3, 6, 9), default=3)
    parser.add_argument("--seconds", type=int, choices=(60, 120, 360), default=60)
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    if Path.cwd().resolve() != ROOT or args.out.exists():
        parser.error("run at the checkout root with a new report path")
    sys.path.insert(0, str(args.lupa.resolve(strict=True)))
    import lupa
    from lupa.lua51 import LuaRuntime
    if lupa.__version__ != "2.9":
        parser.error("the comparison is pinned to Lupa 2.9")
    lua = LuaRuntime(register_eval=False, register_builtins=False)
    driver = Path(__file__).with_suffix(".lua")
    factory = lua.execute(driver.read_text(encoding="utf-8"))
    sources = [Path(__file__), driver, ROOT/"rift_taxi"/"ia"/"catalog.py", *sorted(ADDON.glob("*.lua"))]
    report = dict(schema="taxi.discovery-study/1", python=platform.python_version(),
                  os=platform.system(), lupa=lupa.__version__, lua=lua.eval("_VERSION"),
                  seconds=args.seconds, repeat=args.repeat, fps=60, synthetic=True,
                  hashes={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                  cases={})
    pooled = {mode: {} for mode in MODES}
    with tempfile.TemporaryDirectory() as scratch:
        for case in dict.fromkeys(args.case or CASES):
            report["cases"][case] = measure(lua, factory, case, Path(scratch), args.repeat,
                                            args.seconds, pooled)
            print(case, "complete", flush=True)
    report["pooled"] = {mode: {k: summary(v) for k, v in values.items()}
                        for mode, values in pooled.items()}
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
