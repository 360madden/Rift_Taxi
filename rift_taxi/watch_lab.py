"""Seeded offline Watch comparison and policy selection on one real course.

Workers open pinned local bytes once. No sibling paths, live input or shared
random state. Keep per-case outcomes, failure IDs and policy inputs so a
headline score can always be traced to individual runs.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, fields
import json
import math
import random
from pathlib import Path
from statistics import mean
import sys

from .contracts import _read_bounded, _strict_json
from .watch_cases import (
    COAST_START, FAULTS, MAX_COAST, MAX_SERIES, PROFILES, RANGES, SERIES_STEP, TRIPS,
    cases, coast_cases, passed,
)
from .watch_drive import Course, Policy, Scenario, run, percentile
from .watch_driver import REFERENCE, TUNED
from .watch_dynamics import Response, Timing, bounded
from .watch_reports import highlight, record_batch, record_traffic, replay, scorecard, write_json
from .watch_surface import Blocked
from .watch_traffic import SCENARIOS
from .watch_verify import identifier, verify

_worker_course = None


def _initialize(path):
    global _worker_course
    _worker_course = Course.open(path)


def _execute(task):
    policy, case, recovery = task
    return run(_worker_course, case, policy, recovery=recovery, detail=False)


class Runner:
    """Explicitly bounded local CPU parallelism. Output order is input order."""
    def __init__(self, path, workers):
        if type(workers) is not int or not 1 <= workers <= 8:
            raise ValueError("workers must be between 1 and 8")
        self.path = path
        self.workers = workers
        self.pool = None

    def __enter__(self):
        self.course = Course.open(self.path)
        if self.workers > 1:
            self.pool = ProcessPoolExecutor(max_workers=self.workers, initializer=_initialize,
                                            initargs=(self.path,))
        return self

    def __exit__(self, *_):
        if self.pool:
            self.pool.shutdown(cancel_futures=True)

    def measure(self, policies, batch, *, recovery=True):
        if not self.pool:
            return [[run(self.course, case, p, recovery=recovery, detail=False)
                     for case in batch] for p in policies]
        tasks = ((p, case, recovery) for p in policies for case in batch)
        rows = iter(self.pool.map(_execute, tasks, chunksize=2))
        return [[next(rows) for _ in batch] for _ in policies]


def summarize(rows):
    """Aggregate only comparable successes for continuous quality metrics."""
    if not rows:
        raise ValueError("empty batch")
    reasons = Counter()
    for r in rows:
        if not passed(r):
            reasons[r["reason"] or ("contact" if r["contacts"] else "missing-recovery")] += 1
    arrivals = [r["metrics"] for r in rows if passed(r) and r["status"] == "model-arrived"]
    clearances = [m["minTrafficClearance"] for m in arrivals
                  if m["bypasses"] and m["minTrafficClearance"] is not None]

    def avg(key):
        return mean(m[key] for m in arrivals) if arrivals else None

    return dict(count=len(rows), passed=len(rows)-sum(reasons.values()), failures=dict(reasons),
                cleanArrivals=len(arrivals), contacts=sum(bool(r["contacts"]) for r in rows),
                meanTurns=avg("turnPresses"), meanReversals=avg("reversals"),
                meanSeconds=avg("seconds"), meanDuty=avg("forwardDuty"),
                meanCorrections=avg("corrections"), meanTurnDegrees=avg("turnDegrees"),
                p05BypassClearance=percentile(clearances, .05),
                p95FinalXZ=percentile([m["finalXZ"] for m in arrivals], .95),
                p95PeakError=percentile([m["maxTrackError"] for m in arrivals], .95))


def rank(row):
    """Safety and clean arrivals first, then smoothness and precision.

    No amount of shaving time can buy a collision or a failed trip. Lower
    quality cost is better, in equivalent seconds. Penalize late corrective
    maneuvers, turn reversals, excessive yaw and large tail errors.
    """
    key = row["contacts"], row["count"]-row["passed"]
    if not row["cleanArrivals"]:
        return (*key, 1.e6)
    # Make the tradeoff explicit. Prefer clearance on close passes before
    # taking tiny gains from cutting tight corners on the same course.
    clearance = row["p05BypassClearance"]
    near_cost = 3*max(0., .8-clearance) if clearance is not None else 0.
    quality = (near_cost + row["meanSeconds"] + 2*row["meanCorrections"]
               + .025*row["meanTurns"] + .06*row["meanReversals"]
               + .005*row["meanTurnDegrees"] + 2*row["p95FinalXZ"]
               + .5*row["p95PeakError"])
    return (*key, quality)


def proposals(base, count):
    """Stratified deterministic candidates. Never search the environment."""
    if type(count) is not int or not 4 <= count <= 96:
        raise ValueError("candidate count outside 4–96")
    rng = random.Random(321717)
    values = dict(near=(1.9, 3.1), far=(4., 9.), threshold=(6., 13.),
                  lag=(1, 5), buffer=(.80, 1.35), brake_lead=(.05, .215),
                  trim_bias=(.04, .18))
    feedback = dict(trim_guard=base.trim_guard, check_bypass=base.check_bypass)
    candidates = [base, Policy(**feedback)]
    # Latin hypercube: cover the whole interval of each variable without
    # paying for a full Cartesian grid. The incumbent is always retained.
    for key, (low, high) in values.items():
        column = [low+(high-low)*(i+rng.random())/count for i in range(count)]
        rng.shuffle(column)
        values[key] = [round(v) if key == "lag" else round(v, 3) for v in column]
    for i in range(count):
        candidates.append(Policy(**feedback, **{key: col[i] for key, col in values.items()}))
    return list(dict.fromkeys(candidates))


def optimize(runner, base, count=16, repeats=12, progress=None, *, series=0):
    """Successive halving with common timing fields and no duplicate jobs.

    All candidates start with the same four blocks. Surviving policies get
    additional blocks of cases, so decisions are always on a matched set.
    Train only. No access to validation runs or automatic policy changes.
    """
    if type(repeats) is not int or not 8 <= repeats <= 128:
        raise ValueError("training repeats must be 8–128")
    batch = list(cases("train", repeats, series))
    pool = proposals(base, count)
    outcomes = {p: [] for p in pool}
    stages = []
    start = 0
    for end in sorted({4*len(TRIPS), len(TRIPS)*max(6, repeats//2), len(batch)}):
        if progress:
            progress(f"Training on {end} cases with {len(pool)} policies")
        for p, new in zip(pool, runner.measure(pool, batch[start:end])):
            outcomes[p].extend(new)
        start = end
        scores = {p: summarize(outcomes[p]) for p in pool}
        pool.sort(key=lambda p: rank(scores[p]))
        stages.append([dict(policy=p.parameters(), score=rank(scores[p]), summary=scores[p])
                       for p in pool])
        if end < len(batch):
            pool = pool[:max(3, math.ceil(len(pool)/3))]
            if base not in pool:
                pool.append(base)
    return pool[0], stages, outcomes


def paired(before, after):
    """Reject unpaired cases or changed environments before comparison."""
    if not before or len(before) != len(after):
        raise ValueError("unpaired batches")
    lost, gained, common = [], [], []
    for a, b in zip(before, after):
        if (a["scenario"] != b["scenario"] or a["courseSHA256"] != b["courseSHA256"]
                or a["recovery"] != b["recovery"]):
            raise ValueError("changed comparison conditions")
        if passed(a) != passed(b):
            (lost if passed(a) else gained).append(a["scenario"]["seed"])
        if passed(a) and passed(b) and a["status"] == "model-arrived":
            common.append((a, b))
    return dict(before=summarize(before), after=summarize(after),
                lostSeeds=lost, gainedSeeds=gained, matchedArrivals=len(common),
                commonBefore=summarize([a for a, b in common]) if common else None,
                commonAfter=summarize([b for a, b in common]) if common else None)


def traffic_effect(active, controls):
    """Measure the effect of responding to obstacles at fixed settings.

    Count actual contacts and independently confirmed arrivals in both
    arms. An unaware driver can arrive after a cart clears naturally. It
    would be misleading to require a yield event from that control.
    """
    if not active or len(active) != len(controls):
        raise ValueError("unpaired traffic controls")
    scenes = {}
    avoided, introduced, gained, lost = [], [], [], []
    for on, off in zip(active, controls):
        if (not on["recovery"] or off["recovery"]
                or any(on[k] != off[k] for k in ("scenario", "courseSHA256", "policy"))):
            raise ValueError("changed traffic control conditions")
        scene, seed = on["scenario"]["scene"], on["scenario"]["seed"]
        row = scenes.setdefault(scene, Counter())
        hit, control_hit = bool(on["contacts"]), bool(off["contacts"])
        arrived, control_arrived = (r["status"] == "model-arrived" for r in (on, off))
        row.update(count=1, contactsWith=int(hit), contactsWithout=int(control_hit),
                   arrivedWith=int(arrived), arrivedWithout=int(control_arrived))
        if hit != control_hit:
            (introduced if hit else avoided).append(seed)
        if arrived != control_arrived:
            (gained if arrived else lost).append(seed)
    totals = Counter()
    for row in scenes.values():
        totals.update(row)
    return dict(**totals, scenes=scenes, avoidedContactSeeds=avoided,
                introducedContactSeeds=introduced, gainedArrivalSeeds=gained,
                lostArrivalSeeds=lost)


def screen(runner, base, finalists, training, repeats, progress=None, *, series=0):
    """Evaluate finalists on development draws without consulting holdout.

    The incumbent is always eligible. Refuse to exchange a previously
    successful seed for a different one, or to create a new contact on a
    previously blocked trip. Rank on both full matched sets, breaking ties
    in favor of leaving the incumbent in place.
    """
    pool = list(dict.fromkeys([base, *finalists]))
    batch = list(cases("development", repeats, series))
    if progress:
        progress(f"Screening {len(pool)} finalists on {len(batch)} development cases")
    results = runner.measure(pool, batch)
    reference = training[base] + results[0]
    scores = []
    for p, rows in zip(pool, results):
        joint = training[p] + rows
        match = paired(reference, joint)
        new_contacts = [a["scenario"]["seed"] for a, b in zip(reference, joint)
                        if not a["contacts"] and b["contacts"]]
        eligible = not match["lostSeeds"] and not new_contacts
        scores.append(dict(policy=p.parameters(), eligible=eligible, summary=summarize(rows),
                           combinedScore=rank(match["after"]), newContactSeeds=new_contacts,
                           lostSeeds=match["lostSeeds"], gainedSeeds=match["gainedSeeds"]))
    winner = min((r for r in scores if r["eligible"]), key=lambda r: r["combinedScore"])
    return Policy(**winner["policy"]), scores, dict(zip(pool, results))


def read_policy(path):
    """A selected policy is data only. Require the complete bounded schema."""
    raw = _strict_json(_read_bounded(path, 8192, "Watch policy"), "Watch policy")
    if not isinstance(raw, dict) or not set(REFERENCE.parameters()) <= set(raw) <= set(asdict(TUNED)):
        raise ValueError("expected a complete Watch steering policy")
    return Policy(**raw)


def challenge(seed):
    """Recover the exact matrix row, including its environment, from the ID."""
    bounded(seed, "seed", 0, 2**32-1, integer=True)
    series, index = divmod(seed, SERIES_STEP)
    if COAST_START <= index < COAST_START+MAX_COAST:
        return list(coast_cases(index-COAST_START+1, series))[-1]
    for split, start in RANGES.items():
        if 0 <= index-start < 1280:
            for case in cases(split, (index-start)//10+1, series):
                if case.seed == seed:
                    return case
    raise ValueError("no matrix case with that seed")


def _examples(course, output, policy, results):
    """Replay the first draw of every scenario plus diagnostic extremes.

    Show the largest final error among clean arrivals and the first failure
    of each kind. A user can reproduce any other row from its matrix seed.
    """
    holdout = results["holdout"]
    picks = {scene: next(r for r in results[split] if r["scenario"]["scene"] == scene)
             for split, scenes in (("holdout", TRIPS), ("faults", FAULTS)) for scene in scenes}
    arrivals = [r for r in holdout if passed(r)]
    if arrivals:
        picks["Largest final error"] = max(arrivals, key=lambda r: r["metrics"]["finalXZ"])
    for split, rows in results.items():
        for r in rows:
            if not passed(r):
                reason = r["reason"] or "missing-recovery"
                picks.setdefault(f"{split} · {reason}", r)
    return {label: highlight(course, output, policy, row, f"example-{i}")
            for i, (label, row) in enumerate(picks.items(), 1)}


def experiment(path, output, *, workers=4, base=TUNED, count=None, training=12, validation=8,
               repeats=12, faults=4, stress=8, coast=0, series=0, against=None, progress=None):
    """Search optionally, lock the selected policy, then test without tuning.

    All rows of all arms are persisted. Holdout and fault checks determine
    the exit status. Stress and long-coast cases are separate diagnostics. No
    result can modify the installed policy or any future invocation.
    """
    bounded(series, "series", 0, MAX_SERIES, integer=True)
    bounded(coast, "coast", 0, MAX_COAST, integer=True)
    for key, n in (("repeats", repeats), ("faults", faults), ("stress", stress)):
        bounded(n, key, 1, 128, integer=True)
    if count is not None:
        if against is not None:
            raise ValueError("an extra comparison policy is only available for benchmark")
        bounded(count, "candidates", 4, 96, integer=True)
        bounded(training, "training", 8, 128, integer=True)
        bounded(validation, "validation", 1, 128, integer=True)
    with Runner(path, workers) as runner:
        output.mkdir(parents=True)
        selected = base
        if against is not None:
            base = against
        write_json(output/"incumbent.json", base.parameters())
        write_json(output/"reference.json", REFERENCE.parameters())
        total = policy_count = screened = 0
        if count is not None:
            leader, stages, outcomes = optimize(runner, base, count, training, progress, series=series)
            total = sum(map(len, outcomes.values()))
            policy_count = len(outcomes)
            record_batch(output, "train", outcomes.keys(), outcomes.values())
            finalists = [Policy(**r["policy"]) for r in stages[-1]]
            selected, scores, dev = screen(runner, base, finalists, outcomes, validation,
                                           progress, series=series)
            screened = sum(map(len, dev.values()))
            record_batch(output, "development", dev.keys(), dev.values())
            write_json(output/"selection.json", dict(stages=stages, leader=leader.parameters(),
                                                    development=scores, selected=selected.parameters(),
                                                    base=base.parameters(), trainingRuns=total,
                                                    developmentRuns=screened))
            del outcomes, dev
        # Finish the selection record before even constructing the test
        # matrix. The winner can be reused explicitly, never auto-promoted.
        write_json(output/"policy.json", selected.parameters())
        policies = list(dict.fromkeys((REFERENCE, base, selected)))
        comparisons, results = {}, {}
        for split, n in (("holdout", repeats), ("faults", faults), ("stress", stress), ("coast", coast)):
            if not n:
                continue
            batch = list(coast_cases(n, series) if split == "coast" else cases(split, n, series))
            if progress:
                progress(f"Checking {len(batch)} {split} cases per policy")
            rows = runner.measure(policies, batch)
            record_batch(output, split, policies, rows)
            by_policy = dict(zip(policies, rows))
            chosen = results[split] = by_policy[selected]
            comparisons[split] = dict(
                reference=summarize(by_policy[REFERENCE]), base=summarize(by_policy[base]),
                selected=summarize(chosen), vsReference=paired(by_policy[REFERENCE], chosen),
                vsBase=paired(by_policy[base], chosen))
            if split == "holdout":
                if progress:
                    progress(f"Repeating {len(batch)} trips with traffic response disabled")
                controls, = runner.measure([selected], batch, recovery=False)
                traffic = traffic_effect(chosen, controls)
                record_traffic(output, chosen, controls)
        course = runner.course
    if progress:
        progress("Replaying selected cases and checking their timelines")
    scenes = {split: {scene: summarize([r for r in rows if r["scenario"]["scene"] == scene])
                      for scene in sorted({r["scenario"]["scene"] for r in rows})}
              for split, rows in results.items()}
    summary = dict(schema="taxi.watch-lab/1", classification="OFFLINE_SIMULATION_ONLY",
                   gameInputSent=False, physicalQualification=False, automaticDeployment=False,
                   settings=dict(series=series, candidates=count, training=training if count else None,
                                 validation=validation if count else None,
                                 repeats=repeats, faults=faults, stress=stress, coast=coast),
                   sourceBuild=course.data["sourceBuild"], courseSHA256=course.digest,
                   trainingRuns=total, developmentRuns=screened,
                   policyCount=policy_count, selected=selected.parameters(),
                   reference=REFERENCE.parameters(), base=base.parameters(),
                   policyId=identifier(selected.parameters()),
                   passed=all(passed(r) for s in ("holdout", "faults") for r in results[s]),
                   comparisons=comparisons, scenes=scenes, traffic=traffic,
                   replays=_examples(course, output, selected, results))
    write_json(output/"summary.json", summary)
    scorecard(output, summary)
    return summary


def _scenario(args):
    """Do not let a reproduction request silently override a manual setting."""
    manual = {key: value for key, value in vars(args).items() if value is not None
              and key not in ("command", "out", "course", "policy", "case")}
    if args.case is not None:
        if manual:
            raise ValueError("--case cannot be combined with environment overrides")
        return challenge(args.case)

    response, timing = PROFILES[manual.pop("profile", "standard")]

    def settings(defaults):
        return type(defaults)(**{k: manual.pop(k, v) for k, v in asdict(defaults).items()})
    return Scenario(response=settings(response), timing=settings(timing), **manual)


def parser():
    """Argparse and the desktop panel share the dataclasses and defaults."""
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    drive = commands.add_parser("drive", help="replay one trip with and without traffic response")
    drive.add_argument("--case", type=int, help="exact matrix seed, including timing and response")
    drive.add_argument("--scene", choices=SCENARIOS, help="default combined")
    drive.add_argument("--profile", choices=PROFILES, help="starting settings, default standard")
    drive.add_argument("--seed", type=int, help="random seed only, default 1179")
    drive.add_argument("--offset", type=float, help="initial heading error in degrees")
    for model, title in ((Response, "Plant response"), (Timing, "Delays, sampling and noise")):
        group = drive.add_argument_group(title)
        for f in fields(model):
            group.add_argument("--"+f.name.replace("_", "-"), type=type(f.default),
                               help=f"default {f.default}")
    compare = commands.add_parser("benchmark", help="test a fixed policy against the reference")
    compare.add_argument("--against", type=Path, help="also compare with a saved incumbent policy")
    search = commands.add_parser("optimize", help="select on training seeds, then benchmark")
    search.add_argument("--candidates", type=int, default=16, help="4–96 new proposals")
    search.add_argument("--training", type=int, default=12, help="8–128 training blocks")
    search.add_argument("--validation", type=int, default=8, help="1–128 development blocks")
    for cmd in (search, compare):
        cmd.add_argument("--workers", type=int, default=4, help="1–8 local workers")
        cmd.add_argument("--series", type=int, default=0, help="0–4000 for independent seed sets")
        cmd.add_argument("--repeats", type=int, default=12, help="1–128 holdout blocks")
        cmd.add_argument("--faults", type=int, default=4, help="1–128 fault blocks")
        cmd.add_argument("--stress", type=int, default=8, help="1–128 stress blocks")
        cmd.add_argument("--coast", type=int, default=0, help="0–1024 additional long-coast trips")
    for cmd in (drive, compare, search):
        cmd.add_argument("course", type=Path)
        cmd.add_argument("--policy", type=Path, help="saved policy.json to use as incumbent")
        cmd.add_argument("--out", required=True, type=Path, help="new private output directory")
    audit = commands.add_parser("verify", help="validate and reproduce a stored JSON episode")
    audit.add_argument("course", type=Path)
    audit.add_argument("episode", type=Path)
    observe = commands.add_parser("observe", help="compare two pinned historic bridge logs")
    observe.add_argument("folder", type=Path)
    return p


def main(argv=None):
    """Exit 0 on success, 1 on failed checks or stopped drive, 2 on refusal."""
    p = parser()
    args = p.parse_args(argv)
    try:
        if args.command == "observe":
            from .watch_observations import observe
            print(json.dumps(observe(args.folder), allow_nan=False))
            return 0
        if args.command == "verify":
            print(json.dumps(verify(args.course, args.episode)))
            return 0
        policy = read_policy(args.policy) if args.policy else TUNED
        if args.command == "drive":
            case = _scenario(args)
            result, control = replay(Course.open(args.course), case, policy, args.out)
            print(json.dumps(dict(status=result["status"], reason=result["reason"],
                                  metrics=result["metrics"], control=control["reason"] or control["status"],
                                  replay=str(args.out/"replay.html")), allow_nan=False))
            return 0 if result["status"] == "model-arrived" else 1
        against = read_policy(args.against) if getattr(args, "against", None) else None
        summary = experiment(args.course, args.out, workers=args.workers, series=args.series,
                             base=policy, against=against,
                             count=getattr(args, "candidates", None),
                             training=getattr(args, "training", 12),
                             validation=getattr(args, "validation", 8), repeats=args.repeats,
                             faults=args.faults, stress=args.stress, coast=args.coast,
                             progress=lambda text: print(text, file=sys.stderr, flush=True))
        traffic = summary["traffic"]
        print(json.dumps(dict(passed=summary["passed"], policyId=summary["policyId"],
                              avoidedContacts=len(traffic["avoidedContactSeeds"]),
                              introducedContacts=len(traffic["introducedContactSeeds"]),
                              report=str(args.out/"index.html"),
                              results={k: v["selected"] for k, v in summary["comparisons"].items()}),
                         allow_nan=False))
        return 0 if summary["passed"] else 1
    except (ValueError, OSError, Blocked, RuntimeError) as exc:
        p.exit(2, f"Watch experiment refused: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
