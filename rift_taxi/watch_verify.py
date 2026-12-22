"""Checks on saved offline driving episodes, independent of controller state.

Verify causal snapshot use, ordered delivery, finite key budgets, support
witnesses, terminal stop and aggregate metrics from stored intervals. A
second deterministic run detects any other edits. These are consistency
checks, not authentication, physics calibration or live authorization.
"""
from __future__ import annotations

import hashlib
import json
import math

from .contracts import _read_bounded, _strict_json
from .watch_drive import Course, Scenario, Policy, run
from .watch_dynamics import DT, IDLE, KEYS, MAX_AGE, MAX_TICKS, QUIET_TICKS
from .watch_sim import DECK
from .watch_surface import Blocked


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def identifier(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError("Watch audit: " + message)


def check(course, report):
    """Inspect even the failed and post-STOP intervals of a detailed report."""
    require(report["courseSHA256"] == course.digest, "course changed")
    require(report["schema"] == "taxi.watch-dynamics/1"
            and report["classification"] == "OFFLINE_SIMULATION_ONLY", "wrong schema")
    require(all(report[k] is False for k in ("gameInputSent", "physicalQualification",
                                            "productionInputAuthorized", "corridorClearanceVerified")),
            "authority changed")
    require(report["stopped"] is True, "no STOP")
    frames = report["samples"]
    initial, end = frames[0], frames[-1]
    ticks = len(frames)-2
    require(0 < ticks <= MAX_TICKS and end["tick"] == ticks, "duration")
    require(initial["tick"] == 0 and tuple(initial["xyz"]) == course.start, "start")
    require(end["request"] == end["keys"] == IDLE and end["xyz"] == frames[-2]["xyz"],
            "terminal release")
    edges = report["edges"]
    require(all(a["requested"] < b["requested"] and a["due"] < b["due"]
                for a, b in zip(edges, edges[1:])), "edge order")
    require(all(0 <= e["requested"] < ticks and e["requested"] <= e["due"]
                and e["keys"] in KEYS for e in edges), "edge timing")
    due = {e["due"]: e["keys"] for e in edges}
    requests = {e["requested"]: e["keys"] for e in edges}
    packets = dict(report["packets"])
    require(len(packets) == len(report["packets"]), "duplicate captures")
    require(all(0 <= t <= ticks and (d is None or d >= t) for t, d in packets.items()),
            "invalid packet clock")
    require(0 <= report["cancelled"] <= len(edges), "cancellation count")
    require(all(0 <= e["tick"] <= ticks for e in report["events"]) and
            all(a["tick"] <= b["tick"] for a, b in zip(report["events"], report["events"][1:])),
            "event order")
    latest = -1
    forward = 0
    stopped = False
    requested = applied = IDLE
    top = report["scenario"]["response"]["speed"]
    noise = report["scenario"]["timing"]["noise"]
    last_hit = None
    contacts = []
    for i, frame in enumerate(frames[1:-1]):
        prior = frames[i]
        require(frame["tick"] == i+1, "missing or duplicate interval")
        sample = frame["observedTick"]
        if sample is not None:
            arrival = packets.get(sample)
            require(latest <= sample <= i and arrival is not None and sample <= arrival <= i,
                    "stale order or future sample")
            captured = frames[sample]
            require(all(abs(a-b) <= noise+.000051 for a, b in
                        zip(captured["xyz"], frame["observed"])), "observation outside noise bound")
            require(set(frame["seen"]) <= {b[0] for b in captured["traffic"]},
                    "obstacle absent at capture")
            latest = sample
        else:
            require(latest == -1, "measurement disappeared")
        if frame["request"] != IDLE:
            require(latest >= 0 and i-latest <= MAX_AGE, "motion without recent capture")
        requested = requests.get(i, requested)
        applied = due.get(i, applied)
        # A hard surface contact is discovered after the attempted step. It
        # can still contain the last applied edge. Subsequent steps are idle.
        if stopped or frame["mode"] == "stopped" and frame["hit"] != "static":
            stopped = True
            requested = applied = IDLE
        require(frame["request"] == requested and frame["keys"] == applied, "key history")
        forward += int("W" in applied)
        require(math.dist(frame["xyz"][::2], prior["xyz"][::2]) <= top*DT+1e-8,
                "discontinuous displacement")
        require(0 <= frame["speed"] <= top+1e-8, "speed bound")
        require(prior["progress"] <= frame["progress"] <= course.total, "route progress")
        if frame["hit"] and frame["hit"] != last_hit:
            contacts.append(dict(tick=i+1, name=frame["hit"]))
        last_hit = frame["hit"]
        try:
            # Check the recorded step against its predecessor's height,
            # which prevents a substituted elevated deck from self-validating.
            x, y, z = frame["xyz"]
            height, body = course.surface.stand(x, prior["xyz"][1], z)
        except Blocked as exc:
            raise ValueError("Watch audit: unsupported sample") from exc
        require(abs(height-y) < 1e-6 and frame["body"] == body, "incorrect support")
    metrics = report["metrics"]
    require(contacts == report["contacts"] and len(contacts) == metrics["contactEpisodes"],
            "contact log")
    require(metrics["forwardDuty"] == forward/ticks and metrics["seconds"] == ticks*DT,
            "duration or W duty")
    goal = course.points[-1].xyz
    error = math.dist(goal[::2], end["xyz"][::2])
    require(abs(error-metrics["finalXZ"]) < 1e-9, "final error")
    if report["status"] == "model-arrived":
        require(error <= .30 and abs(end["xyz"][1]-goal[1]) <= .30, "arrival bounds")
        require(report["settled"] and not stopped and not report["reason"]
                and not contacts and not report["cancelled"], "contradicted arrival")
        require(all(s["keys"] == IDLE and s["speed"] == 0 and s["omega"] == 0
                    for s in frames[-QUIET_TICKS-1:-1]), "motion after arrival")
        require(len(report["witnesses"]) == 3, "missing deck section")
        cursor = 0
        for w, label, anchor in zip(report["witnesses"], ("ramp", "crown", "landing"),
                                    (7230, 7284, 7340)):
            require(cursor < w["tick"] <= ticks and w["section"] == label, "section order")
            cursor = w["tick"]
            s = frames[cursor]
            require(s["body"] == DECK and s["xyz"] == w["xyz"]
                    and abs(w["xyz"][0]-anchor) <= .25, "unwitnessed crossing")
        confirmation = report["events"][-1]
        require(confirmation["kind"] == "confirmed" and confirmation["tick"] == ticks
                and end["observedTick"] == confirmation["captured"]
                and end["observed"] == confirmation["xyz"]
                and packets.get(end["observedTick"]) is not None
                and packets[end["observedTick"]] <= ticks
                and math.dist(end["observed"][::2], goal[::2]) <= .28
                and abs(end["observed"][1]-goal[1]) <= .30
                and 0 <= ticks-end["observedTick"] <= MAX_AGE, "missing measured confirmation")
    else:
        require(report["status"] == "blocked" and bool(report["reason"]), "unknown outcome")
    return dict(intervals=ticks, appliedForwardTicks=forward,
                reportId=identifier(report), outcome=report["status"])


def verify(path, file):
    """Read one bounded JSON episode, validate its timeline and reproduce it."""
    course = Course.open(path)
    report = _strict_json(_read_bounded(file, 12*1024**2, "Watch episode"), "Watch episode")
    try:
        result = check(course, report)
        require(type(report["recovery"]) is bool, "recovery flag")
        again = run(course, Scenario.from_dict(report["scenario"]), Policy(**report["policy"]),
                    recovery=report["recovery"])
        require(canonical(again) == canonical(report), "not reproducible")
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        raise ValueError("malformed Watch episode") from exc
    return {**result, "reproduced": True, "physicalQualification": False}
