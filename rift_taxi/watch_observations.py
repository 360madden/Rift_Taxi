"""Recheck two local, historical bridge logs without a game or live reader.

This optional build-time comparison uses only the reviewed November 23
exports. Report aggregate timing, cruise and straight-line residuals, never
actor identity or coordinates. A position timestamp cannot tell us when
a game applied a key or a controller received a reading. No calibration
or policy is installed by this command.
"""
from datetime import datetime
import json
import math
from statistics import mean, median

from .watch_cases import PROFILES
from .watch_drive import percentile
from .watch_dynamics import IDLE, Motion, integrate
from .watch_import import pinned

LOGS = {
    "return-live-r1.jsonl": "39a35b172efe56733e80de71d7eb2f075fda90ea1d7bb73e0cf4b6f768ae37fd",
    "return-live-r2.jsonl": "eedcd8c035303e969556d5e3ffbb7fd414cd58b978c153b969c60397c279921b",
}


def _segment(row):
    """Screen for one W hold with no other key transitions in its interval."""
    events = row.get("keySendEvents") or []
    edges = [e for e in events if e["key"] == "w"]
    if [e["phase"] for e in edges] != ["key-down", "key-up"]:
        return None
    start, end = (datetime.fromisoformat(e["callStartedAtUtc"]) for e in edges)
    if any(e["key"] != "w" and start <= datetime.fromisoformat(e["callStartedAtUtc"]) <= end
           for e in events):
        return None
    hold = (end-start).total_seconds()
    path = [((datetime.fromisoformat(p["observedAtUtc"])-start).total_seconds(),
             (p["x"], p["z"])) for p in row["path"]]
    previous = [p for t, p in path if t < 0]
    # Exclude the edges of the hold from the cruise estimate. A chord
    # across the long, straight interior is less sensitive to quantization
    # than dividing one very small displacement by its sample interval.
    interior = [(t, pos) for t, pos in path if .160 <= t <= hold-.100]
    if not previous or len(interior) < 2 or path[-1][0] <= hold:
        return None
    (a, u), (b, v) = interior[0], interior[-1]
    samples = [(t, math.dist(previous[-1], p)) for t, p in path if t >= 0]
    return hold, math.dist(u, v)/(b-a), samples


def _residuals(segments, response, timing):
    """Run a straight pulse using each real duration and capture timestamp.

    Compare the deterministic central response only. W jitter, sensor
    delivery, turning and traffic cannot be validated from these chords.
    The logs informed the bridge preset, so these are in-sample residuals.
    """
    errors, first, last = [], [], []
    for hold, _, samples in segments:
        initial = Motion((0., 0., 0.), 0.)
        released = integrate(initial, "W", response, hold)
        current = []
        for t, measured in samples:
            dt = max(0., t-timing.key_ms/1000)
            if dt <= hold:
                state = integrate(initial, "W", response, dt)
            else:
                state = integrate(released, IDLE, response, dt-hold)
            current.append(abs(state.xyz[0]-measured))
        first.append(current[0])
        last.append(current[-1])
        errors.extend(current)
    return dict(meanAbsXZ=mean(errors), firstMeanAbsXZ=mean(first), endMeanAbsXZ=mean(last))


def observe(folder):
    """Refuse unreviewed sources before using their timestamps or positions."""
    segments = []
    for name, digest in LOGS.items():
        raw = pinned(folder/name, digest)
        for line in raw.decode("utf-8-sig").splitlines():
            if line.strip() and (segment := _segment(json.loads(line))):
                segments.append(segment)
    if len(segments) != 11:
        raise ValueError("unexpected number of eligible bridge segments")
    gaps = [(b-a)*1000 for hold, _, samples in segments
            for (a, _), (b, _) in zip(samples, samples[1:]) if b < hold]
    return dict(classification="HISTORICAL_OFFLINE_COMPARISON", sources=LOGS,
                segments=len(segments), medianCruiseXZ=median(s[1] for s in segments),
                captureGaps=len(gaps), medianGapMs=median(gaps), p95GapMs=percentile(gaps, .95),
                profiles={k: _residuals(segments, *p) for k, p in PROFILES.items()},
                detectsActuationDelay=False, physicalQualification=False, gameInputSent=False)
