"""Measure staged add-ons on identical simulated IA frames, always offline.

Supply two trusted add-on source directories and Lupa 2.9. Only the test
fixture, manifests and add-on modules run. Staged profile size contributes
to VM memory. The fixture supplies a common synthetic quest and roster.
No RIFT, game input, network or user journal is needed.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
import sys
from time import perf_counter_ns

from scripts.ia_field.bench_discovery import CASES, summary


def trial(runtime, fixture, folder, case, mode, position, options, seconds, timing):
    """Time the same scanner, model, raw marker selection and API doubles."""
    lua = runtime(register_eval=False, register_builtins=False, unpack_returned_tuples=True)
    factory = lua.execute(fixture)
    setup, tick, results = factory(case, mode, position, 48, lua.table_from(dict(options, root=folder.as_posix())))
    gc = lua.eval("collectgarbage")
    gc("collect")
    start = peak = gc("count")
    window = [0]*60
    rolling = most = 0
    for frame in range(60*seconds):
        setup(frame)
        begin = perf_counter_ns()
        active, api, rows, _, _, bulk = tick()
        elapsed = (perf_counter_ns()-begin)/1000
        timing["frames"].append(elapsed)
        update = frame % (6 if mode==0 else 12) == 0
        if active or update:
            timing["work"].append(elapsed)
        if update and not api:
            timing["model"].append(elapsed)
        if bulk:
            timing["bulk"].append(elapsed)
        rolling += rows-window[frame%60]
        window[frame%60] = rows
        most = max(most, rolling)
        if frame%60 == 59:
            peak = max(peak, gc("count"))
    gc("collect")
    report = dict(results())
    report["rolling"] = most
    if report["falseMatches"] or report["unsafeReads"] or report["errors"]:
        raise ValueError("Unexpected match, unsafe observation or scanner error.")
    if mode in (8, 16, 24) and (most > 48 or report["peakBatch"] > mode):
        raise ValueError("Exceeded the passive detail budget.")
    return report, dict(start=start, peak=peak, retained=gc("count")-start)


def compare(runtime, baseline, candidate, *, repeats=3, seconds=60, cases=CASES):
    """Alternate order and vary the target's position in each paired roster."""
    fixture = Path(__file__).with_name("bench_discovery.lua").read_text(encoding="utf8")
    folders = {"baseline":baseline, "candidate":candidate}
    details = []
    comparisons = {}
    # The visible panel uses the existing hunt scan. The last two cases
    # vary only the synthetic survey batch size, never the real add-on.
    for name, mode, count, sites, moving in (
        ("linked", 0, 2, 8, True), ("panel", "panel", 2, 8, True),
        ("still", 8, 2, 8, False), ("moving", 8, 2, 8, True),
        ("eight", 8, 8, 8, True), ("batch16", 16, 2, 8, True), ("batch24", 24, 2, 8, True),
    ):
        options = dict(areas=count, sites=sites, moving=moving)
        timing = {key:defaultdict(list) for key in folders}
        for case in cases:
            for i in range(repeats):
                row = dict(case=case, workload=name, run=i, memory={})
                controls = []
                for key in list(folders)[::1 if i%2==0 else -1]:
                    report, memory = trial(runtime, fixture, folders[key], case, mode,
                                            (.25,.5,.95)[i%3], options, seconds, timing[key])
                    row["memory"][key] = memory
                    expected = report["modelSamples"] if key=="candidate" and mode else 0
                    if report.pop("mapSamples") != expected or report.pop("historySamples") != expected:
                        raise ValueError(f"Wrong map exercise count for {name}, {case}, {key}.")
                    if mode == "panel":
                        hints = report.pop("hints")
                        if bool(hints) != bool(expected and case == "far"):
                            raise ValueError("Incorrect distant map sighting.")
                        if key == "candidate":
                            row["hints"] = hints
                    controls.append(report)
                if controls[0] != controls[1]:
                    diff = {k:[r.get(k) for r in controls] for k in set().union(*controls)
                            if controls[0].get(k) != controls[1].get(k)}
                    raise ValueError(f"Behavior changed for {name}, {case}, {i}, {diff}")
                details.append(dict(row, counters=controls[0]))
        comparisons[name] = {k:{kind:summary(data) for kind, data in metrics.items()}
                             for k, metrics in timing.items()}
    return dict(seconds=seconds, repeats=repeats, lua="5.1", timingUnit="microseconds",
                memoryUnit="KiB", python=platform.python_version(), paired=len(details),
                timings=comparisons, details=details)


def compare_clocked(runtime, baseline, candidate, *, repeats=3, seconds=60, cases=CASES):
    """Compare two map-capable surveys under a coarse 60 Hz panel clock.

    A split can move a detail request to another frame. Retain both
    sets of counters and compare the detected objectives independently.
    """
    fixture = Path(__file__).with_name("bench_discovery.lua").read_text(encoding="utf8")
    folders = {"baseline": baseline, "candidate": candidate}
    options = dict(areas=2, sites=8, moving=True, clocked=True)
    pooled = {key: defaultdict(list) for key in folders}
    details, per_case = [], {}
    for case in cases:
        timing = {key: defaultdict(list) for key in folders}
        for i in range(repeats):
            position = (.25, .5, .95)[i % 3]
            row = dict(case=case, run=i, position=position, memory={})
            for key in list(folders)[::1 if i % 2 == 0 else -1]:
                r, mem = trial(runtime, fixture, folders[key], case, 8, position, options, seconds, timing[key])
                if (not r.get("modelSamples") or r.get("mapSamples") != r["modelSamples"]
                        or r.get("historySamples") != r["modelSamples"] or "deferred" not in r):
                    raise ValueError(f"Incomplete map or clock exercise for {case}, {key}.")
                row[key], row["memory"][key] = r, mem
            a, b = row["baseline"], row["candidate"]
            if (a.get("pairs") != b.get("pairs") or
                    any((k in a) != (k in b) for k in ("first", "distant"))):
                raise ValueError(f"Objective detection changed for {case}, pair {i}.")
            details.append(row)
        per_case[case] = {}
        for key, metrics in timing.items():
            per_case[case][key] = {name: summary(items) for name, items in metrics.items()}
            for name, items in metrics.items():
                pooled[key][name].extend(items)
    timings = {k: {n: summary(v) for n, v in data.items()} for k, data in pooled.items()}
    return dict(seconds=seconds, repeats=repeats, lua="5.1", timingUnit="microseconds",
                memoryUnit="KiB", python=platform.python_version(), paired=len(details),
                clocked=True, fps=60, batch=8, timings=timings, perCase=per_case, details=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("lupa", "baseline", "candidate", "out"):
        parser.add_argument("--"+arg, type=Path, required=True)
    parser.add_argument("--clocked", action="store_true",
                        help="compare two map-capable hidden surveys with a 60 Hz panel clock")
    parser.add_argument("--repeat", type=int, choices=(3, 6, 9, 18, 36), default=3)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new report path")
    sys.path.insert(0, str(args.lupa.resolve()))
    from lupa.lua51 import LuaRuntime
    run = compare_clocked if args.clocked else compare
    data = run(LuaRuntime, args.baseline.resolve(), args.candidate.resolve(), repeats=args.repeat)
    with args.out.open("x", encoding="utf8") as f:
        json.dump(data, f, allow_nan=False, sort_keys=True)
    print(json.dumps(dict(paired=data["paired"], timings=data["timings"])))


if __name__ == "__main__":
    main()
