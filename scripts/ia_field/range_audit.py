"""Audit a directory of retained nearby-unit receipts without invoking a reader.

Run python -B -m scripts.ia_field.range_audit PATH. Reads only saved JSON and
writes aggregate JSON to stdout. Host, IDs, addresses, names and coordinates
are used in memory only. Source digests bind the saved files to their reports,
not to a trusted publisher. This analyzes sequential read times, NOT the age of
a game-world position. The old receipts lack zone, stage and interaction proof.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import statistics


@dataclass(frozen=True)
class _Sample:
    """One historical candidate. A repeated address can still hide an ABA change."""

    epoch: tuple
    unit: str
    address: str
    point: tuple[float, float, float]
    xz: float
    height: float
    when: datetime
    name: str
    template: int | None
    pair_ms: float | None
    level: bool

    @property
    def identity(self):
        return self.epoch, self.unit, self.address

    @property
    def spatial(self):
        return math.hypot(self.xz, self.height)


def _utc(value):
    """Require an offset. Python truncates the original seventh fractional digit."""
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("missing timestamp offset")
    return stamp


def _xyz(point):
    value = tuple(point[d] for d in "xyz")
    if not all(type(v) in (int, float) and math.isfinite(v) for v in value):
        raise ValueError("invalid candidate position")
    return value


def _index(rows):
    by_key = {row["unitKey"]: row for row in rows}
    if len(by_key) != len(rows):
        raise ValueError("duplicate unit in one source")
    return by_key


def _capture(folder, seen):
    """Check the retained sources and join requests by owner, key and address.

    The projected report alone cannot establish a name. Cross-check its text
    against the bound raw fallback for this particular schema. No fuzzy joins.
    """
    report = json.loads((folder / "nearby-report.json").read_bytes())
    if (report["schema"] != "rr2-physical-nearby-units/1" or report["inputSent"] is not False
            or report["worldIdentityStatus"] != "unavailable"):
        raise ValueError("unsupported nearby evidence")

    def read(kind):
        raw = (folder / f"unit-{kind}-native.json").read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != report["sourceSha256"]["unit" + kind.title()].lower():
            raise ValueError("source digest mismatch")
        if kind == "positions":
            if digest in seen:
                raise ValueError("duplicate position capture")
            seen.add(digest)
        return json.loads(raw)["observation"]

    pos, names = read("positions"), read("names")
    levels = read("levels") if report["sourceSha256"].get("unitLevels") else None
    identity, actor = pos["identity"], pos["selfKey"]
    fields = ("processId", "processStartUtcTicks", "executableSha256")
    if (not actor or not report["host"] or actor != report["selfKey"]
            or any(identity[k] != report["process"][k] for k in fields)
            or any(o["identity"] != identity or o["selfKey"] != actor
                   for o in (names, levels) if o is not None)):
        raise ValueError("source owner mismatch")
    epoch = (report["host"], *(identity[k] for k in fields), actor)
    indexed = _index(pos["rows"])
    requests = _index(names["rows"])
    projections = _index(report["samples"])
    numeric = _index(levels["rows"]) if levels else {}
    if requests.keys() != projections.keys() or not requests.keys() <= indexed.keys() - {actor}:
        raise ValueError("request membership mismatch")
    start, finish = _utc(pos["startedAtUtc"]), _utc(pos["completedAtUtc"])
    begin, end = _utc(names["startedAtUtc"]), _utc(names["completedAtUtc"])
    if not start <= finish <= begin <= end:
        raise ValueError("overlapping or reversed source clocks")
    x, y, z = _xyz(pos["selfPositionCandidate"])
    result = []
    for key, row in indexed.items():
        if key == actor:
            continue
        address = row["entityAddressDecimal"]
        point = _xyz(row["positionCandidate"])
        when = _utc(row["completedAtUtc"])
        if not start <= when <= finish:
            raise ValueError("position outside acquisition")
        label, template, delay = "unqueried", None, None
        if key in requests:
            raw = requests[key]
            stamp = _utc(raw["completedAtUtc"])
            if not begin <= stamp <= end:
                raise ValueError("name outside acquisition")
            delay = (stamp - when).total_seconds() * 1000
            if address != raw["entityAddressDecimal"]:
                label = "changed"
            else:
                template = raw.get("templateKey") or None
                text = raw.get("fallbackText")
                available = (raw["status"] == "raw-candidate" and isinstance(text, str)
                             and text.strip() and text == projections[key].get("nameCandidate"))
                label = "named" if available else "missing"
        level = numeric.get(key, {})
        has_level = (level.get("entityAddressDecimal") == address
                     and type(level.get("numericLevelCandidate")) is int)
        result.append(_Sample(epoch, key, address, point, math.hypot(point[0] - x, point[2] - z),
                              point[1] - y, when, label, template, delay, has_level))
    return result, (finish - start).total_seconds() * 1000, pos["examined"], pos["unitLimitReached"]


def _count(rows):
    """Count unique candidate keys and incarnations within each group independently."""
    return dict(samples=len(rows), keys=len({(s.epoch, s.unit) for s in rows}),
                entities=len({s.identity for s in rows}), xyz=len({s.point for s in rows}),
                names=dict(Counter(s.name for s in rows)),
                templates=len({s.template for s in rows if s.template is not None}),
                levels=sum(s.level for s in rows))


def _bands(rows, dimension):
    """Disjoint right-closed bins. A crossing entity can occur in two bins."""
    lower = -1
    result = []
    for upper in (120, 200, 400, 1000, math.inf):
        subset = [s for s in rows if lower < getattr(s, dimension) <= upper]
        result.append(dict(through=upper if math.isfinite(upper) else None, **_count(subset)))
        lower = upper
    return result


def audit(root: Path) -> dict:
    """Aggregate *all* original position bundles below root. Fail on broken joins."""
    samples, durations, seen = [], [], set()
    examined = capped = 0
    for path in sorted(root.rglob("unit-positions-native.json")):
        rows, elapsed, units, limit = _capture(path.parent, seen)
        samples.extend(rows)
        durations.append(elapsed)
        examined += units
        capped += limit
    if not samples:
        raise ValueError("no non-self samples")

    # A revisit interval is a bound on the observation gap only. No age or
    # continuous presence can be inferred between independent snapshots.
    previous = {}
    revisit = {"first": [], "within_30s": [], "over_30s": []}
    height = {"below": [], "within_24": [], "above": []}
    moved = 0
    for row in sorted(samples, key=lambda s: s.when):
        last = previous.get(row.identity)
        group = "first"
        if last:
            group = "within_30s" if (row.when - last.when).total_seconds() <= 30 else "over_30s"
            moved += row.point != last.point
        revisit[group].append(row)
        previous[row.identity] = row
        height["below" if row.height < -24 else "above" if row.height > 24 else "within_24"].append(row)
    delays = [s.pair_ms for s in samples if s.pair_ms is not None]
    return dict(captures=len(seen), sessions=len({s.epoch for s in samples}), examined=examined,
                capped=capped, all=_count(samples), far=_count([s for s in samples if s.xz > 120]),
                horizontal=_bands(samples, "xz"), spatial=_bands(samples, "spatial"),
                height={k: _count(v) for k, v in height.items()},
                revisit={k: _count(v) for k, v in revisit.items()}, moved_on_revisit=moved,
                median_position_ms=round(statistics.median(durations), 3),
                max_xz=max(s.xz for s in samples), max_spatial=max(s.spatial for s in samples),
                max_named_xz=max((s.xz for s in samples if s.name == "named"), default=None),
                pair_ms=[min(delays), statistics.median(delays), max(delays)] if delays else [],
                past_status_window=sum(t > 350 for t in delays),
                zone_unknown=len(samples), position_age_unknown=len(samples),
                task_unknown=len(samples), confirmed_objectives=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(audit(parser.parse_args().root), indent=2, allow_nan=False))
