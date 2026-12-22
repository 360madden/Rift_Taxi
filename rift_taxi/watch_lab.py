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
import hashlib
import json
import math
import random
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory

from .contracts import _read_bounded, _strict_json
from .watch_cases import (
    COAST_DEVELOPMENT, COAST_START, FAULTS, MAX_COAST, MAX_SERIES, PROFILES, RANGES,
    SERIES_STEP, TRIPS, cases, coast_cases, passed,
)
from .watch_drive import Course, Policy, Scenario, run, percentile
from .watch_driver import REFERENCE, TUNED
from .watch_dynamics import Response, Timing, TraceTiming, bounded
from .watch_observations import observe, read_cadence, save_cadence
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
    def __init__(self, path, workers, *, cadence=None):
        if type(workers) is not int or not 1 <= workers <= 8:
            raise ValueError("workers must be between 1 and 8")
        self.path = path
        self.workers = workers
        if cadence is not None:
            TraceTiming(gaps_us=cadence)
        self.cadence = cadence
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
        if self.cadence is not None:
            batch = [case.with_cadence(self.cadence) for case in batch]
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
                firstStopArrivals=sum(m["corrections"] == 0 for m in arrivals),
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
    feedback = dict(trim_guard=base.trim_guard, check_bypass=base.check_bypass,
                    learn_braking=base.learn_braking, learn_pulses=base.learn_pulses,
                    retry_feedback=base.retry_feedback, retry_limit=base.retry_limit,
                    aim_inside=base.aim_inside)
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


def _pairs(before, after):
    """Reject unpaired cases or changed environments before comparison."""
    if not before or len(before) != len(after):
        raise ValueError("unpaired batches")
    for a, b in zip(before, after):
        if (a["scenario"] != b["scenario"] or a["courseSHA256"] != b["courseSHA256"]
                or a["recovery"] != b["recovery"]):
            raise ValueError("changed comparison conditions")
        yield a, b


def paired(before, after):
    lost, gained, common = [], [], []
    for a, b in _pairs(before, after):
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
    # Introduce four asymmetric ramp draws for every eight ordinary trips.
    # Earlier policy archives retain the original search and seed schedule.
    n_coast = 4*repeats if base.learn_braking or base.learn_pulses else 0
    if n_coast:
        batch.extend(coast_cases(n_coast, series, development=True))
    if progress:
        progress(f"Screening {len(pool)} finalists on {len(batch)} development cases "
                 f"including {n_coast} long coasts")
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
        if n_coast:
            scores[-1]["coastDevelopment"] = summarize(rows[-n_coast:])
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
    for start in (COAST_START, COAST_DEVELOPMENT):
        if start <= index < start+MAX_COAST:
            return list(coast_cases(index-start+1, series,
                                    development=start == COAST_DEVELOPMENT))[-1]
    for split, start in RANGES.items():
        if 0 <= index-start < 1280:
            for case in cases(split, (index-start)//10+1, series):
                if case.seed == seed:
                    return case
    raise ValueError("no matrix case with that seed")


def changed_examples(current, previous):
    """First gain and first loss per split, even when total counts tie."""
    result = {}
    for selected, prior in _pairs(current, previous):
        if passed(selected) != passed(prior):
            label = "Recovered trip" if passed(selected) else "Lost trip"
            result.setdefault(label, (selected, prior))
    return result


def _examples(course, output, policy, results, incumbent):
    """Replay the first draw of every scenario plus diagnostic extremes.

    Show the largest final error among clean arrivals and the first failure
    of each kind. A user can reproduce any other row from its matrix seed.
    """
    holdout = results["holdout"]
    picks = {scene: next(r for r in results[split] if r["scenario"]["scene"] == scene)
             for split, scenes in (("holdout", TRIPS), ("faults", FAULTS)) for scene in scenes}
    if "convoy" in results:
        picks["Two crossing carts"] = results["convoy"][0]
    arrivals = [r for r in holdout if passed(r)]
    if arrivals:
        picks["Largest final error"] = max(arrivals, key=lambda r: r["metrics"]["finalXZ"])
    for split, rows in results.items():
        for r in rows:
            if not passed(r):
                reason = r["reason"] or "missing-recovery"
                picks.setdefault(f"{split} · {reason}", r)
        if incumbent:
            for change, (selected, _) in changed_examples(rows, incumbent[split]).items():
                picks[f"{split} · {change}"] = selected
    prior = {r["scenario"]["seed"]: r for rows in incumbent.values() for r in rows}
    saved, links = {}, {}
    for label, row in picks.items():
        seed = row["scenario"]["seed"]
        if seed not in saved:
            saved[seed] = highlight(course, output, policy, row, f"example-{len(saved)+1}",
                                    previous=prior.get(seed))
        links[label] = saved[seed]
    return links


def experiment(path, output, *, workers=4, base=TUNED, count=None, training=12, validation=8,
               repeats=12, faults=4, stress=8, coast=0, series=0, against=None, progress=None,
               cadence=None, convoy=0):
    """Search optionally, lock the selected policy, then test without tuning.

    Persist all arms. Holdout, faults and any requested convoy checks
    determine exit status. Stress and long-coast cases are diagnostics.
    No result can modify the installed policy or any future invocation.
    """
    bounded(series, "series", 0, MAX_SERIES, integer=True)
    bounded(coast, "coast", 0, MAX_COAST, integer=True)
    bounded(convoy, "convoy", 0, 128, integer=True)
    for key, n in (("repeats", repeats), ("faults", faults), ("stress", stress)):
        bounded(n, key, 1, 128, integer=True)
    if count is not None:
        if against is not None:
            raise ValueError("an extra comparison policy is only available for benchmark")
        bounded(count, "candidates", 4, 96, integer=True)
        bounded(training, "training", 8, 128, integer=True)
        bounded(validation, "validation", 1, 128, integer=True)
    with Runner(path, workers, cadence=cadence) as runner:
        output.mkdir(parents=True)
        if cadence is not None:
            save_cadence(output/"cadence.json", cadence)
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
        comparisons, results, incumbent = {}, {}, {}
        controls_by_split = {}
        for split, n in (("holdout", repeats), ("faults", faults), ("convoy", convoy),
                         ("stress", stress), ("coast", coast)):
            if not n:
                continue
            batch = list(coast_cases(n, series) if split == "coast" else cases(split, n, series))
            if progress:
                progress(f"Checking {len(batch)} {split} cases per policy")
            rows = runner.measure(policies, batch)
            record_batch(output, split, policies, rows)
            by_policy = dict(zip(policies, rows))
            chosen = results[split] = by_policy[selected]
            if selected != base:
                incumbent[split] = by_policy[base]
            comparisons[split] = dict(
                reference=summarize(by_policy[REFERENCE]), base=summarize(by_policy[base]),
                selected=summarize(chosen), vsReference=paired(by_policy[REFERENCE], chosen),
                vsBase=paired(by_policy[base], chosen))
            if split in ("holdout", "convoy"):
                if progress:
                    progress(f"Repeating {len(batch)} trips with traffic response disabled")
                controls, = runner.measure([selected], batch, recovery=False)
                controls_by_split[split] = traffic_effect(chosen, controls)
                record_traffic(output, chosen, controls, prefix="" if split == "holdout" else "convoy-")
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
                   passed=all(passed(r) for s in ("holdout", "faults", "convoy") for r in results.get(s, ())),
                   comparisons=comparisons, scenes=scenes, traffic=controls_by_split["holdout"],
                   replays=_examples(course, output, selected, results, incumbent))
    if convoy:
        summary["settings"]["convoy"] = convoy
        summary["convoyTraffic"] = controls_by_split["convoy"]
    if cadence is not None:
        summary["cadence"] = dict(gaps=len(cadence), sha256=identifier(cadence))
    write_json(output/"summary.json", summary)
    scorecard(output, summary)
    return summary


def compare_files(archive, reproduced):
    """Check every regenerated machine artifact, including all replay arms.

    Derive paths from the new run only. Never follow a path supplied in
    a summary or load its HTML. Presentation can change between releases.
    """
    def digest(path):
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").digest()

    count = 0
    for actual in sorted(reproduced.rglob("*")):
        if actual.suffix not in (".csv", ".json"):
            continue
        name = actual.relative_to(reproduced)
        prior = archive/name
        if (not prior.is_file() or prior.stat().st_size != actual.stat().st_size
                or digest(prior) != digest(actual)):
            raise ValueError(f"batch file missing or different: {name}")
        count += 1
    return count


def _batch_summary(course, folder):
    prior = _strict_json(_read_bounded(folder/"summary.json", 4*1024**2, "Watch summary"),
                         "Watch summary")
    if (not isinstance(prior, dict) or prior.get("schema") != "taxi.watch-lab/1"
            or prior.get("classification") != "OFFLINE_SIMULATION_ONLY"
            or prior.get("courseSHA256") != course.digest):
        raise ValueError("invalid Watch study or different course")
    s = prior.get("settings")
    keys = {"series", "training", "validation", "candidates", "repeats", "stress", "faults", "coast"}
    if not isinstance(s, dict) or not keys <= set(s) <= keys | {"convoy"}:
        raise ValueError("invalid Watch experiment settings")
    return prior


def replay_case(path, folder, seed, output):
    """Recreate one test seed, including its prior policy and optional clock.

    Rebuild the scenario from the matrix, never from a supplied row. Check
    both matching outcomes before writing anything. No saved path, HTML or
    training result is consulted. Use verify-batch for a whole study.
    """
    course = Course.open(path)
    prior = _batch_summary(course, folder)
    settings = prior["settings"]
    case = challenge(seed)
    series, index = divmod(seed, SERIES_STEP)
    for split in ("holdout", "faults", "convoy", "stress", "coast"):
        count = settings.get("repeats" if split == "holdout" else split, 0)
        start = COAST_START if split == "coast" else RANGES[split]
        stride = 1 if split == "coast" else 10
        limit = MAX_COAST if split == "coast" else 128
        if (series == settings["series"] and type(count) is int and 0 < count <= limit
                and 0 <= index-start < count*stride):
            break
    else:
        raise ValueError("seed outside the saved evaluation splits")
    if "cadence" in prior:
        gaps = read_cadence(folder/"cadence.json")
        if prior["cadence"] != dict(gaps=len(gaps), sha256=identifier(gaps)):
            raise ValueError("batch capture schedule differs")
        case = case.with_cadence(gaps)
    selected = read_policy(folder/"policy.json")
    base = read_policy(folder/"incumbent.json")
    if (identifier(selected.parameters()) != prior.get("policyId")
            or selected.parameters() != prior.get("selected") or base.parameters() != prior.get("base")):
        raise ValueError("batch policy differs")
    data = _strict_json(_read_bounded(folder/(split+".json"), 64*1024**2, "Watch results"),
                        "Watch results")
    for p in dict.fromkeys((selected, base)):
        try:
            arm, = (r for r in data if r["policy"] == p.parameters())
            expected, = (r for r in arm["runs"] if r["scenario"]["seed"] == seed)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("missing, ambiguous or malformed batch row") from exc
        if identifier(run(course, case, p, detail=False)) != identifier(expected):
            raise ValueError(f"repeated outcome differs from saved {split} row")
    actual = replay(course, case, selected, output, against=base if base != selected else None)[0]
    return dict(reproduced=True, passed=passed(actual), seed=seed, split=split,
                outcome=actual["reason"] or actual["status"], policyId=prior["policyId"],
                replay=str(output/"replay.html"), physicalQualification=False, gameInputSent=False)


def reproduce(path, folder, *, workers=4, progress=None):
    """Repeat selection and evaluation from saved inputs, even after a miss."""
    prior = _batch_summary(Course.open(path), folder)
    s = prior["settings"]
    # Replay the original search from the incumbent, never from its winner.
    # A fixed benchmark instead compares the submitted policy and incumbent.
    base = read_policy(folder/"incumbent.json")
    against = None
    if s["candidates"] is None:
        base, against = read_policy(folder/"policy.json"), base
    cadence = read_cadence(folder/"cadence.json") if "cadence" in prior else None
    with TemporaryDirectory(prefix="watch-check-") as temp:
        out = Path(temp)/"repeat"
        summary = experiment(path, out, workers=workers, base=base, against=against,
                             series=s["series"], count=s["candidates"], training=s["training"],
                             validation=s["validation"], repeats=s["repeats"], faults=s["faults"],
                             stress=s["stress"], coast=s["coast"], convoy=s.get("convoy", 0),
                             cadence=cadence, progress=progress)
        checked = compare_files(folder, out)
    return dict(reproduced=True, passed=summary["passed"], checkedFiles=checked,
                policyId=summary["policyId"], courseSHA256=summary["courseSHA256"],
                physicalQualification=False, gameInputSent=False)


def _scenario(args):
    """Do not let a reproduction request silently override a manual setting."""
    manual = {key: value for key, value in vars(args).items() if value is not None
              and key not in ("command", "out", "course", "policy", "case", "against", "cadence")}
    if args.cadence and ("sample_ms" in manual or "sample_jitter_ms" in manual):
        raise ValueError("--cadence replaces sample interval and jitter")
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
    for cmd in (drive, compare):
        cmd.add_argument("--against", type=Path, help="also compare with a saved incumbent policy")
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
        cmd.add_argument("--convoy", type=int, default=0, help="0–128 additional two-cart checks")
    for cmd in (drive, compare, search):
        cmd.add_argument("course", type=Path)
        cmd.add_argument("--cadence", type=Path,
                         help="replay ordered capture gaps instead of random sampling")
        cmd.add_argument("--policy", type=Path, help="saved policy.json to use as incumbent")
        cmd.add_argument("--out", required=True, type=Path, help="new private output directory")
    audit = commands.add_parser("verify", help="validate and reproduce a stored JSON episode")
    audit.add_argument("course", type=Path)
    audit.add_argument("episode", type=Path)
    batch = commands.add_parser("verify-batch", help="rerun a saved benchmark or search and check JSON and CSV")
    batch.add_argument("course", type=Path)
    batch.add_argument("folder", type=Path)
    batch.add_argument("--workers", type=int, default=4, help="1–8 local workers")
    single = commands.add_parser("replay-case", help="check and replay one seed from a saved batch")
    single.add_argument("course", type=Path)
    single.add_argument("folder", type=Path)
    single.add_argument("seed", type=int)
    single.add_argument("--out", required=True, type=Path, help="new private output directory")
    observe = commands.add_parser("observe", help="compare two pinned historic bridge logs")
    observe.add_argument("folder", type=Path)
    observe.add_argument("--save-cadence", type=Path, help="new private file of ordered capture gaps")
    return p


def main(argv=None):
    """Exit 0 on success, 1 on failed checks or stopped drive, 2 on refusal."""
    p = parser()
    args = p.parse_args(argv)
    try:
        if args.command == "observe":
            print(json.dumps(observe(args.folder, save_to=args.save_cadence), allow_nan=False))
            return 0
        if args.command == "verify":
            print(json.dumps(verify(args.course, args.episode)))
            return 0
        if args.command == "replay-case":
            print(json.dumps(replay_case(args.course, args.folder, args.seed, args.out)))
            return 0
        if args.command == "verify-batch":
            print(json.dumps(reproduce(args.course, args.folder, workers=args.workers,
                                       progress=lambda s: print(s, file=sys.stderr, flush=True))))
            return 0
        policy = read_policy(args.policy) if args.policy else TUNED
        against = read_policy(args.against) if getattr(args, "against", None) else None
        cadence = read_cadence(args.cadence) if args.cadence else None
        if args.command == "drive":
            case = _scenario(args)
            if cadence is not None:
                case = case.with_cadence(cadence)
            result, control, *_ = replay(Course.open(args.course), case, policy, args.out,
                                         against=against)
            print(json.dumps(dict(status=result["status"], reason=result["reason"],
                                  metrics=result["metrics"], control=control["reason"] or control["status"],
                                  replay=str(args.out/"replay.html")), allow_nan=False))
            return 0 if result["status"] == "model-arrived" else 1
        summary = experiment(args.course, args.out, workers=args.workers, series=args.series,
                             base=policy, against=against, cadence=cadence,
                             count=getattr(args, "candidates", None),
                             training=getattr(args, "training", 12),
                             validation=getattr(args, "validation", 8), repeats=args.repeats,
                             faults=args.faults, stress=args.stress, coast=args.coast, convoy=args.convoy,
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
