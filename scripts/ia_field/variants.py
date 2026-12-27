"""Correlate one admitted field stage with private SavedVariables backups.

Run python -B -m scripts.ia_field.variants FIELD JOURNAL [JOURNAL ...].
Reads bounded literal data via the practice importer. Emits a research summary
including NPC labels, never account names, native IDs or character keys. No
network, Lua execution, game input, database writes or completion verdict.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

from rift_taxi.ia import audit, runs
from rift_taxi.ia.discovery import Stage
from rift_taxi.ia.link import Source, fingerprint
from scripts.ia_field.book import _literal, MAX_BYTES


def _near(row, point):
    """Only tolerate half a grid step per axis plus serialization precision."""
    return all(type(row.get(axis)) in (float, int) and abs(row[axis] - v) <= 1/128 + 1e-7
               for axis, v in zip("xyz", point, strict=True))


def _table(data, name):
    rows = data.get(name, {})
    if not isinstance(rows, dict) or any(not isinstance(x, dict) for x in rows.values()):
        raise ValueError("invalid journal collection")
    return rows.values()


def _session(frame):
    return frame.character, frame.actor, frame.zone, frame.epoch


def _binding(frame):
    """Key candidate observations by the add-on's centisecond clock and counters."""
    return frame.clock, frame.done, frame.hits, frame.named_hits, frame.source


_REASONS = {"objective": Source.OBJECTIVE, "attacker": Source.ATTACKER, "assist": Source.ASSIST}


def compare(frames, journals):
    """Public summary omits locations. Join retains them for private study."""
    return join(frames, journals)[0]


def join(frames, journals):
    """Compare the opening stage only. Withhold ambiguous names or moving circles.

    Require identity, stage and independent marker agreement before considering
    a saved selection. Exact clocks are required only for per-frame joins.
    Missing rows are ordinary because the journal records changes, not ticks.
    Later completion history supplies at most a variant hypothesis.
    """
    first = frames[0]
    if not first.quest or not first.objective or any(_session(f) != _session(first) for f in frames):
        raise ValueError("mixed or missing field session")
    group = [f for f in frames if (f.quest, f.objective, f.total) ==
             (first.quest, first.objective, first.total)]
    markers = [(tuple(f.destination), f.radius) for f in group
               if f.source == Source.MARKER and f.destination is not None]
    circles = set(markers)
    out = dict(status="unknown", marker_frames=len(markers), indicators=len(circles))
    sources = defaultdict(list)
    for frame in group:
        if frame.target and frame.source in _REASONS.values():
            sources[_binding(frame)].append(frame)
    history, stages = set(), defaultdict(list)
    for raw in journals:
        data = _literal(raw)
        if data.get("version") != 2:
            raise ValueError("unsupported journal version")
        for row in _table(data, "completions"):
            key = row.get("id")
            if isinstance(key, str) and fingerprint(key) == first.quest:
                history.add(key)
        p = data.get("player", {})
        if (not isinstance(p, dict) or not isinstance(p.get("id"), str)
                or fingerprint(p["id"]) != first.actor
                or fingerprint(f"{p.get('name')}@{p.get('shard')}") != first.character):
            continue
        for row in _table(data, "changes"):
            if row.get("domain") != "instant" or not row.get("label") or row.get("index") is None:
                continue
            stage = Stage(row["zone"], row["id"], row["index"], row["label"], row.get("total"))
            if not stage.fits(first):
                continue
            marker = row.get("marker")
            if len(circles) == 1 and isinstance(marker, dict):
                point, radius = markers[0]
                # Unknown height cannot confirm a three-dimensional marker.
                if point[1] and marker.get("radius") == radius and _near(marker, point):
                    stages[stage].append(row)
    if not stages:
        if len(history) == 1:
            out.update(status="history", quest=next(iter(history)))
        return out, []
    if len(stages) != 1:
        return dict(out, status="ambiguous"), []
    stage, rows = next(iter(stages.items()))
    names = defaultdict(set)
    for row in rows:
        name, reason = row.get("target"), row.get("reason")
        if not isinstance(name, str) or not name or reason not in _REASONS:
            continue
        ticks = math.floor(row["at"] * 100) % (1 << 24)
        key = ticks, row.get("done"), row.get("hits"), row.get("objectiveHits"), _REASONS[reason]
        found = sources.get(key)
        if found and len(found) == 1 and _near(row, found[0].position):
            names[(reason, key)].add(name)
    counts, labels, witnesses = Counter(), defaultdict(set), []
    for (reason, key), alternatives in names.items():
        if len(alternatives) == 1:
            counts[reason] += 1
            labels[reason].update(alternatives)
            # Link sources 3 through 5 carry the selected unit's coordinates.
            # Do not substitute the player, an area marker or a saved name
            # with no unique matching frame. Never retain transient unit IDs.
            point = sources[key][0].destination
            if point is not None:
                witnesses.append((reason, next(iter(alternatives)), tuple(point)))
    return dict(out, **asdict(stage), public_id=stage.public_id, status="journal",
                matches=dict(counts), names={k: sorted(v) for k, v in labels.items()}), witnesses


def field_frames(field: Path):
    """Read only retained frames. A selected destination is never a journal marker."""
    admission = runs.record(field / "admission.json")
    log = runs.records(field / "trial" / "events.jsonl")
    return [audit._frame(admission["frame"]), *(audit._frame(r["frame"]) for r in log
                                              if r["event"] == "frame")]


def exposure(frames):
    """Report selected units by source, never markers or an exposure radius.

    Count short target tags only inside one recorded link session. They
    cannot establish distinct world identities across sessions or reveal
    unpublished candidates. Exclude admission in the caller.
    """
    rows = defaultdict(list)
    first = None
    for frame in frames:
        if first is None:
            first = _session(frame)
        if _session(frame) != first:
            raise ValueError("mixed field sessions")
        if (frame.source not in (*_REASONS.values(), Source.INTERACTION)
                or not frame.target or frame.destination is None):
            continue
        rows[Source(frame.source).name.lower()].append(
            (frame.target, math.dist(frame.position[::2], frame.destination[::2]),
             math.dist(frame.position, frame.destination)))
    return {name: dict(tags=len({t for t, _, _ in pts}), samples=len(pts),
                       max_xz=max(xz for _, xz, _ in pts), max_3d=max(d for _, _, d in pts),
                       over_xz=sum(xz > 120 for _, xz, _ in pts), over_3d=sum(d > 120 for _, _, d in pts))
            for name, pts in rows.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", type=Path)
    parser.add_argument("journals", nargs="+", type=Path)
    args = parser.parse_args()
    originals = []
    for path in args.journals:
        with path.open("rb") as src:
            originals.append(src.read(MAX_BYTES + 1))
    frames = field_frames(args.field)
    result = compare(frames, originals)
    result["trial_targets"] = exposure(frames[1:])
    result["journal_sha256"] = [hashlib.sha256(b).hexdigest() for b in originals]
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
