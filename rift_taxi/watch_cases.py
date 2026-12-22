"""Deterministic Watch challenge matrix. The schedules are synthetic.

Disjoint seed ranges separate selection, development, final evaluation and
adverse conditions. All controller candidates see identical experiment inputs
including obstacle timing per seed. The geometry is always the same course.
"""
from __future__ import annotations

import random
from .watch_drive import Response, Timing, Scenario

TRIPS = ("clear", "cargo", "crossing", "combined", "double", "temporary", "surprise", "shift")
FAULTS = ("sealed", "blackout", "blind")
SAFE_REASONS = {"sealed": "blocked-passage", "blackout": "stale-reading", "blind": "no-progress"}
# Require the right recovery on the right object, in causal order. A clear
# path after an obstacle has already gone is insufficient evidence of the
# behavior being tested, even if the motion model reaches the destination.
REQUIRED = {
    "clear": (),
    "cargo": (("A", "bypass rejoin"),),
    "double": (("A", "bypass rejoin"), ("C", "bypass rejoin")),
    "combined": (("A", "bypass rejoin"), ("B", "yield resume")),
    "crossing": (("B", "yield resume"),),
    "convoy": (("B", "yield"), ("F", "yield resume")),
    "temporary": (("D", "yield resume"),),
    "surprise": (("D", "yield resume"),),
    "shift": (("E", "bypass invalidate yield resume"),),
}
RANGES = {"train": 100000, "development": 200000, "holdout": 300000,
          "stress": 400000, "faults": 500000, "convoy": 800000}
SERIES_STEP = 1_000_000
MAX_SERIES = 4000  # Even the last fault seed fits the simulator's uint32.
COAST_DEVELOPMENT = 600000
COAST_START = 700000
MAX_COAST = 1024

# Profiles vary the simulated plant only. The driver still uses its own
# nominal response. "Bridge" follows historical cruise and capture cadence.
# Effective ramp and delivery delays remain hypotheses even in that preset.
PROFILES = {
    "standard": (Response(), Timing()),
    "bridge": (Response(6.09, 180., 20, 20, 20),
               Timing(0, 20, 20, 20, 80, noise=.001, sample_jitter_ms=20)),
    "bursty": (Response(6.55, 170., 130, 160, 90),
               Timing(100, 60, 100, 80, 80, loss_pct=2, spike_pct=4, noise=.008,
                      sample_jitter_ms=20)),
}


def cases(split, repeats, series=0):
    """Cycle from measured-rate anchors to larger uncalibrated perturbations.

    Production claims are out of scope. Train and holdout have the same
    design with different draws. Stress intentionally includes sensor gaps
    longer than the watchdog. It cannot participate in optimization.
    """
    if split not in RANGES or type(repeats) is not int or not 1 <= repeats <= 128:
        raise ValueError("unknown split or repeat count outside 1–128")
    if type(series) is not int or not 0 <= series <= MAX_SERIES:
        raise ValueError("invalid series")
    scenes = {"faults": FAULTS, "convoy": ("convoy",)}.get(split, TRIPS)
    for i in range(repeats):
        for j, scene in enumerate(scenes):
            # New series give a future policy independent draws without
            # losing the ability to reconstruct past cases from just an ID.
            seed = series*SERIES_STEP + RANGES[split]+10*i+j
            rng = random.Random(seed)
            # With no drops the worst fresh age in these trip cases is
            # 100 + 60 + 100 + 40 - 20 = 280 ms, below the 300 ms watchdog.
            level = (i+j) % 4
            if level == 0:
                physics = Response(rng.choice((6.09, 6.1, 6.14)), rng.choice((178., 182.)),
                                   20, 20, 20)
                timing = PROFILES["bridge"][1]
            else:
                physics = Response(round(rng.uniform(5.85, 6.65), 3), rng.randint(165, 195),
                                   rng.randrange(30, 131, 10), rng.randrange(20, 131, 10),
                                   rng.randrange(20, 91, 10))
                timing = Timing(key_ms=20+level*20, key_jitter_ms=20 if level == 1 else 40,
                                read_ms=40+20*level, read_jitter_ms=20*level,
                                sample_ms=40+20*level, noise=level*.002,
                                sample_jitter_ms=40 if level == 3 else 20)
            offset = rng.randint(-35, 35)
            if split == "stress":
                # Independent bursts, drops and command stalls. Preserve all
                # failures, including intentional stops. Never relax expiry.
                physics = Response(round(rng.uniform(5.6, 7.), 3), rng.randint(150, 210),
                                   rng.randrange(30, 191, 10), rng.randrange(30, 191, 10),
                                   rng.randrange(20, 121, 10))
                timing = Timing(rng.choice((40, 80, 120)), rng.choice((20, 40, 60)),
                                rng.choice((40, 80, 120)), rng.choice((20, 60, 80)),
                                rng.choice((40, 60, 100)), loss_pct=rng.choice((0, 1, 4)),
                                spike_pct=rng.choice((0, 2, 5)), noise=.009,
                                sample_jitter_ms=20)
                offset = rng.randint(-75, 75)
            yield Scenario(scene, seed, physics, timing, offset)


def coast_cases(count, series=0, *, development=False):
    """Challenge short W taps when the acceleration and brake ramps differ.

    Use independent seed ranges and streams for development and diagnostics.
    The original diagnostic sequence remains excluded from policy selection
    and the trip gate. A longer study has the same prefix as a short one.
    Count individual trips with scenes sampled uniformly.
    """
    if type(count) is not int or not 1 <= count <= MAX_COAST:
        raise ValueError("invalid coast count")
    if type(series) is not int or not 0 <= series <= MAX_SERIES:
        raise ValueError("invalid series")
    start = COAST_DEVELOPMENT if development else COAST_START
    rng = random.Random((270249 if development else 170249)+series*SERIES_STEP)
    for i in range(count):
        scene = rng.choice(TRIPS)
        response = Response(rng.choice((5.9, 6.1, 6.35, 6.5, 6.7)),
                            rng.choice((170., 180., 190.)), rng.choice((20, 30, 40)),
                            rng.choice((110, 130, 150)), rng.choice((20, 40, 60)))
        timing = Timing(rng.choice((20, 60, 80)), rng.choice((20, 40, 60)),
                        rng.choice((60, 80, 100)), rng.choice((20, 40, 60)),
                        rng.choice((60, 80, 100)), noise=.006, sample_jitter_ms=20)
        yield Scenario(scene, series*SERIES_STEP+start+i,
                       response, timing, rng.randint(-35, 35))


def passed(row):
    """Count identified, released fault stops separately from clean arrivals."""
    if not row["stopped"] or not row["settled"] or row["metrics"]["quietSeconds"] < .30:
        return False
    scene = row["scenario"]["scene"]
    if scene in FAULTS:
        return (row["status"] == "blocked" and row["reason"] == SAFE_REASONS[scene]
                and [c["name"] for c in row["contacts"]] == (["D"] if scene == "blind" else []))
    if (row["status"] != "model-arrived" or row["reason"] or row["contacts"]
            or row["metrics"]["finalXZ"] > .30 or row["metrics"]["finalY"] > .30
            or [w["section"] for w in row["witnesses"]] != ["ramp", "crown", "landing"]):
        return False
    if scene == "convoy":
        # A delayed stop for the second cart can still finish the trip.
        # Require a same-decision transfer of the wait between blockers.
        actions = [(e["kind"], e.get("name"), e["tick"]) for e in row["events"]
                   if e["kind"] in ("yield", "resume", "cleared")]
        if ([a[:2] for a in actions] != [("yield", "B"), ("cleared", "B"),
                                         ("yield", "F"), ("resume", "F")]
                or actions[1][2] != actions[2][2]):
            return False
    events = iter((e.get("name"), e["kind"]) for e in row["events"])
    return all((name, kind) in events for name, kinds in REQUIRED[scene]
               for kind in ("detected", *kinds.split()))
