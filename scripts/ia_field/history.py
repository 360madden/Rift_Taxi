"""Import and query a private IA study. No client, controller or downloads.

Run python -B -m scripts.ia_field.history DATABASE COMMAND --help.
All writes go to the explicit local database. Inputs must be reviewed
local files. Use no third-party points without appropriate reuse rights.
The result of a query is a place to investigate, never a target or route.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

from rift_taxi.ability_facing import IA_FACING_BUILD
from rift_taxi.ia import runs
from rift_taxi.ia.catalog import Catalog, Note, Origin
from rift_taxi.ia.discovery import Stage
from rift_taxi.ia.link import Source
from scripts.ia_field.book import MAX_BYTES, _literal
from scripts.ia_field.variants import field_frames, join


def _bytes(path):
    if not runs._plain(path):
        raise ValueError("expected a private regular file")
    with path.open("rb") as file:
        value = file.read(MAX_BYTES+1)
    if len(value) > MAX_BYTES:
        raise ValueError("oversized catalog input")
    return value


def _stop(result):
    # Enumerate only repeatable categories. Never save a free-form log
    # message, player identity, command or path in a rejection row.
    text = result.get("reason", "")
    if text.startswith("no usable interaction target"):
        return "no_interaction"
    if "course feedback" in text:
        return "course_feedback"
    if "stationary facing" in text:
        return "facing"
    return "incomplete"


def retain(db, frames, originals, digest, result, *, field=None):
    """Retain only full journal joins with an independent frozen marker.

    Do not deduce spawns from a title, a history-only join or the number
    of repeated samples. Position and role come from the same observation.
    """
    report, rows = join(frames, originals)
    if report["status"] != "journal":
        return {"status": report["status"], "selected": 0}
    stage = Stage(*(report[k] for k in ("zone", "quest", "slot", "label", "total")))
    marker = next(f for f in frames if f.source == Source.MARKER and stage.fits(f))
    area = (*marker.destination, marker.radius)
    origin = Origin("journal", "1185", digest, "local only")
    db.sighting(Note(stage, origin, "marker", tuple(marker.destination), "", area))
    for role, name, point in rows:
        db.sighting(Note(stage, origin, role, point, name, area))
    uses = 0
    if result.get("completed") is False:
        db.failure(Note(stage, origin, "unknown", tuple(frames[0].position), "", area), _stop(result))
    elif field is not None and result.get("interactions"):
        uses = db.verified(stage, area, field, origin.build)
    hints = db.rank(stage, tuple(frames[0].position), build=origin.build, area=area)
    return dict(status="journal", public_id=stage.public_id, selected=len(rows),
                matched_uses=uses, objective_hints=len(hints))


def load_field(db, field, journals):
    """Bind build and source bytes before importing one retained field."""
    if not 1 <= len(journals) <= 16:
        raise ValueError("expected 1 to 16 private journals")
    proof = runs.record(field/"admission.json")
    if proof["desktop"].get("executable_sha256") != IA_FACING_BUILD:
        raise ValueError("unrecognized field build")
    result = runs.record(field/"trial"/"result.json")
    frames = field_frames(field)
    originals = [_bytes(path) for path in journals]
    digest = hashlib.sha256()
    for relative in ("admission.json", "trial/result.json", "trial/events.jsonl"):
        with (field/relative).open("rb") as file:
            digest.update(hashlib.file_digest(file, "sha256").digest())
    for stamp in sorted({hashlib.sha256(raw).digest() for raw in originals}):
        digest.update(stamp)
    return retain(db, frames, originals, digest.hexdigest(), result, field=field)


def load_points(db, raw):
    """Accept a small reviewed point list with explicit terms and full stage.

    No flags for verified interactions, inferred IDs or game-specific packets
    are supported. Reject unknown fields and preserve an absent height.
    """
    if len(raw) > MAX_BYTES:
        raise ValueError("oversized point list")
    data = json.loads(raw, object_pairs_hook=runs._unique, parse_constant=runs._invalid)
    if (not isinstance(data, dict) or set(data) != {"schema", "build", "terms", "rows"}
            or data["schema"] != "taxi.ia-points/1"
            or not isinstance(data["rows"], list) or not 1 <= len(data["rows"]) <= 4096):
        raise ValueError("invalid point list")
    origin = Origin("map", data["build"], hashlib.sha256(raw).hexdigest(), data["terms"])
    # Validate the entire import before the first write.
    rows = []
    for row in data["rows"]:
        try:
            row["stage"] = Stage(**row["stage"])
            for key in ("point", "area"):
                if row.get(key) is not None:
                    row[key] = tuple(row[key])
            note = Note(origin=origin, **row)
            if note.point is None:
                raise ValueError("missing position")
            rows.append(note)
        except (TypeError, KeyError) as exc:
            raise ValueError("invalid point fields") from exc
    for row in rows:
        db.sighting(row)
    return {"reference_points": len(rows)}


def _stage(row):
    """The observer normalizes fractions only. Keep sparse key types."""
    return Stage(row.get("zone"), row.get("quest"), row.get("slot"), row.get("label"),
                 row.get("total"))


def _ring(report, key, size):
    """SavedVariables writes a contiguous sequence, including after wrap."""
    table = report.get(key)
    if (not isinstance(table, dict) or len(table) > size
            or set(table) != set(range(1, len(table)+1))
            or any(not isinstance(r, dict) for r in table.values())):
        raise ValueError("invalid survey ring")
    return table


def _counters(table, names):
    """Whitelist aggregate measurements. Never pass through arbitrary strings."""
    if not isinstance(table, dict):
        raise ValueError("invalid study counters")
    values = {k: table[k] for k in names.split() if k in table}
    if any(type(v) not in (int, float) or not 0 <= v <= 1e12 for v in values.values()):
        raise ValueError("invalid study measurement")
    return values


def _detail_counts(table, stage):
    """One outcome per reviewed ID. Named zone rejects are subsets only."""
    buckets = "noDetail invalidDetail noID wrongID player noZone wrongZone unnamed"
    fields = buckets + " namedNoZone namedWrongZone"
    detail = _counters(table, fields)
    if any(type(detail.get(k)) is not int for k in fields.split()):
        raise ValueError("invalid survey detail count")
    if "named" not in stage or "partial" not in stage:
        raise ValueError("missing survey exposure totals")
    named = stage["named"]
    if (sum(detail[k] for k in buckets.split()) + named + stage["partial"] != stage["rows"]
            or detail["namedNoZone"] > detail["noZone"]
            or detail["namedWrongZone"] > detail["wrongZone"]
            or stage["candidate"] + stage["distant"] + stage.get("variants", 0) > named
            or stage.get("positioned", 0) + stage.get("unknownHeight", 0) > named + detail["unnamed"]):
        raise ValueError("inconsistent survey detail counts")
    return detail


def _unzoned_counts(table, detail):
    """Validate the separate missing-zone population and return counts only.

    Each projection is a subset of namedNoZone. An unknown height prevents
    using XZ to infer the 3D bin. Examples are private diagnostic data in
    the literal only. They never acquire the observer's zone or a Note.
    """
    fields = "distinctIDs xz xyz farXZ far3D inside checked hints variants hintXYZ hintInside"
    counts = _counters(table, fields)
    n = detail.get("namedNoZone", 0)
    limited = table.get("limitedIDs")
    if (not n or type(limited) is not bool
            or any(type(counts.get(k)) is not int for k in fields.split())):
        raise ValueError("invalid missing-zone counts")
    distinct = counts["distinctIDs"]
    xz, xyz, inside = counts["xz"], counts["xyz"], counts["inside"]
    flat, spatial, hints = counts["farXZ"], counts["far3D"], counts["hints"]
    if (not 1 <= distinct <= min(n, 64) or limited and (distinct < 64 or n <= 64)
            or not max(xyz, inside, flat) <= xz <= n
            or not flat - (xz - xyz) <= spatial <= xyz
            or not counts["variants"] <= hints <= counts["checked"] <= n):
        raise ValueError("inconsistent missing-zone counts")
    # Both the hint and the coordinate are drawn from the same n rows.
    # Bounds still apply when every exposed name has a complete position.
    for key, total in (("hintXYZ", xyz), ("hintInside", inside)):
        if not hints + total - n <= counts[key] <= min(hints, total):
            raise ValueError("inconsistent missing-zone overlap")
    examples = _ring(table, "examples", 4)
    if bool(examples) != bool(hints) or len(examples) > hints:
        raise ValueError("inconsistent missing-zone examples")
    return dict(counts, limitedIDs=limited, examples=len(examples))


def _selection_counts(table, stage):
    """Validate comparisons against an existing target, disclosing no identity.

    One fresh target may be present on a list tick and absent by the
    time its ID drains. Availability events can also produce a request
    without a list. Keep the two denominators independent. Neither a
    membership test nor a selected snapshot imports an NPC location.
    """
    keys = "checks listed hints listedHints requests sameName noZone"
    counts = _counters(table, keys)
    detail = stage.get("detail")
    if not detail or any(type(counts.get(k)) is not int for k in keys.split()):
        raise ValueError("invalid survey selection counters")
    checks, listed, hints = counts["checks"], counts["listed"], counts["hints"]
    requested, same, missing = counts["requests"], counts["sameName"], counts["noZone"]
    # Listed hints are exactly the intersection of two subsets of checks.
    # A same-name reply is one full named non-player row, even when its
    # explicit zone differs from the currently selected unit's zone.
    if (not (checks or requested) or max(listed, hints) > checks
            or not listed + hints - checks <= counts["listedHints"] <= min(listed, hints)
            or not missing <= same <= requested <= stage["rows"]
            or missing > detail["namedNoZone"]
            or same - missing > stage["named"] + detail["namedWrongZone"]):
        raise ValueError("inconsistent survey selection counts")

    example = table.get("example")
    counts["positioned"] = example is not None
    if example is not None:
        # The first complete example must come from the indicated subset.
        # Keep private coordinates in the source, including the observer's.
        if (not isinstance(example, dict) or type(example.get("listed")) is not bool
                or type(example.get("zoneKnown")) is not bool
                or not isinstance(example.get("name"), str)
                or not 0 < len(example["name"].encode("utf-8")) <= 64
                or example.get("reason") not in ("subject", "spelling", "name_variant")
                or any(type(example.get(k)) not in (float, int) or not -1e6 <= example[k] <= 1e6
                       for k in ("x", "y", "z", "px", "py", "pz"))):
            raise ValueError("invalid selected unit example")
        inside = counts["listedHints"]
        if not (inside if example["listed"] else hints - inside):
            raise ValueError("missing selection hint for example")
        counts.update(zoneKnown=example["zoneKnown"], exampleListed=example["listed"])
    return counts


def _interruption(report, stop):
    """Validate the observer at an emergency stop. Withhold private XYZ.

    Player HP can be unavailable at combat onset. A zero attributed to
    the player requires a measured positive maximum. A partial point
    cannot describe a position. Never turn this observer into a unit.
    """
    point = report.get("interruption")
    if stop not in ("combat", "player_down"):
        if point is not None:
            raise ValueError("unexpected survey interruption")
        return None
    if (not isinstance(point, dict) or not isinstance(point.get("zone"), str)
            or not 0 < len(point["zone"]) <= 128):
        raise ValueError("missing survey interruption")
    hp = _counters(point, "health healthMax")
    if (hp and ("health" not in hp or not hp.get("healthMax"))
            or (hp.get("health") == 0) != (stop == "player_down")):
        raise ValueError("inconsistent survey health")
    positioned = any(axis in point for axis in "xyz")
    if positioned and any(type(point.get(axis)) not in (int, float)
                          or not -1e6 <= point[axis] <= 1e6 for axis in "xyz"):
        raise ValueError("invalid survey interruption position")
    return dict(positioned=positioned, **hp)


def _window(report):
    """Return time and event evidence without copying arbitrary journal text.

    Nearest-rank p95 is at most 250 us if at most 5% of timed slices
    exceeded 250. Analogously for p99. These are pass/fail estimates for
    observed list/batch slices only, never frame timings or live FPS.
    A clock that never advanced within a slice gives no timing verdict.
    Earlier offline fixtures lack the panel clock and stop metadata.
    """
    cost = _counters(report.get("stats", {}),
                     "lists batches rows duplicates peak overflows errors resets invalidations "
                     "events oldest deferred cancelled urgentRows normalRows urgentWait timed "
                     "maxEventUs maxSliceUs over250 over500 windowSeconds elapsed comparisons diffNew")
    events, stop = report.get("events"), report.get("stop")
    if ((events is not None and type(events) is not bool)
            or stop not in (None, "off", "time_limit", "error", "clock", "display", "identity",
                            "combat", "player_down")):
        raise ValueError("bad survey termination")
    if "windowSeconds" in cost or "elapsed" in cost or stop is not None:
        if (cost.get("windowSeconds") != 60 or not 0 <= cost.get("elapsed", -1) <= 60
                or stop == "time_limit" and cost["elapsed"] != 60
                or stop in ("combat", "player_down") and cost["elapsed"] >= 60):
            raise ValueError("invalid survey interval")
    n, upper, tail = (cost.get(k, 0) for k in ("timed", "over250", "over500"))
    if any(type(v) is not int for v in (n, upper, tail)) or not tail <= upper <= n:
        raise ValueError("invalid timing counts")
    peak = cost.get("maxSliceUs")
    if peak is not None and ((peak > 250) != bool(upper) or (peak > 500) != bool(tail)):
        raise ValueError("survey timing peak disagrees with threshold counts")
    # The panel counts timed attempts even if both calls to the real
    # clock returned the same value. A positive peak (or a threshold
    # crossing in an older export without the peak) shows some resolution.
    # Neither the 60 s wall timer nor a callback peak establishes that.
    limits = dict(p95=20*upper <= n, p99=100*tail <= n) if n and (peak or upper) else None
    window = dict(cost=cost, events_supported=events, stop=stop, slice_targets=limits)
    if interruption := _interruption(report, stop):
        window["interruption"] = interruption
    return window


def _indicator(summary):
    """Keep marker context when no NPC matched. Withhold raw XYZ from stdout.

    First-observed distance remains distinct from a unit's observed range.
    Unknown height has no elevation. A changed or disappearing marker
    should never acquire an area-specific negative entry.
    """
    m, changed = summary.get("marker"), summary.get("changedMarker", False)
    if type(changed) is not bool or m is not None and not isinstance(m, dict):
        raise ValueError("invalid survey marker")
    if m is None:
        if changed:
            raise ValueError("missing initial marker")
        return None, None

    def number(key, *, optional=False, nonnegative=False):
        value = m.get(key)
        if optional and value is None:
            return None
        if type(value) not in (int, float) or not -1e6 <= value <= 1e6 or nonnegative and value < 0:
            raise ValueError("invalid marker number")
        return value

    radius = number("radius", optional=True, nonnegative=True)
    area = number("x"), number("y", optional=True), number("z"), radius or 0
    dy = number("elevation", optional=True)
    if (area[1] is None) != (dy is None):
        raise ValueError("missing marker height or elevation")
    return dict(horizontal=number("distance", nonnegative=True), dy=dy, radius=radius,
                changed=changed), area


def load_survey(db, raw, build):
    """Read the character-local survey only as data. Build is declared.

    Overwritten entries cannot be reconstructed. Neither a distant match
    nor an aggregate count qualifies as an interaction. Suppress names
    and any extraneous identifiers in the command summary.
    """
    document = _literal(raw)
    report = document.get("discovery")
    if (document.get("version") != 2 or not isinstance(report, dict)
            or report.get("version") != 1):
        raise ValueError("missing discovery study")
    origin = Origin("survey", build, hashlib.sha256(raw).hexdigest(), "local only")
    rows = _ring(report, "rows", 64)
    stages = _ring(report, "stages", 16)
    rejected = {"spelling", "name_variant", "relation", "owned", "rebound", "unproved_prop", "ineligible",
                "spent", "excluded", "combat", "no_position", "loot_owner"}
    last = report.get("last", 0)
    if (type(last) is not int or (len(rows) < 64 and last != len(rows))
            or len(rows) == 64 and not 1 <= last <= 64):
        raise ValueError("invalid survey cursor")
    pending = []
    pairs = 0
    for i in range(len(rows)):
        row = rows[1+(last+i) % len(rows)]
        reason = row.get("reason")
        point = None if "x" not in row else tuple(row.get(k) for k in "xyz")
        area = (None if "mx" not in row else
                (row["mx"], row.get("my"), row.get("mz"), row.get("radius", 0)))
        note = Note(_stage(row), origin, "objective", point, row.get("name"), area,
                    template=row.get("template"))
        if "paired" in row:
            if (row["paired"] is not True or reason != "distant"
                    or type(row.get("elapsed")) not in (int, float) or not 0 < row["elapsed"] < .35
                    or type(row.get("motion")) not in (int, float) or not 0 <= row["motion"] <= 1e6):
                raise ValueError("invalid survey pair")
            pairs += 1
        if reason in ("candidate", "distant"):
            xz, dy, d = (row.get(k) for k in ("horizontal", "dy", "spatial"))
            if (not point or point[1] is None or not note.name or
                    any(type(v) not in (int, float) or not -1e6 <= v <= 1e6 for v in (xz, dy, d))
                    or xz < 0 or d < 0 or not math.isclose(math.hypot(xz, dy), d, abs_tol=.001)
                    or (d > 120) != (reason == "distant")):
                raise ValueError("inconsistent survey distances")
            pending.append((db.sighting, (note,)))
        elif reason in rejected:
            pending.append((db.reject, (note, reason)))
        else:
            raise ValueError("unknown survey reason")
    window = _window(report)
    cost = window["cost"]
    # Lost data or an incomplete window cannot support a negative search.
    # Still retain separately observed positives and explicit rejections.
    intact = (not cost.get("errors") and not cost.get("overflows")
              and window["stop"] not in ("clock", "error", "combat", "player_down")
              and ("windowSeconds" not in cost or window["stop"] is not None))
    coverage = []
    selected_lists = selected_batches = 0
    for summary in stages.values():
        # A sweep drains a list of IDs. Only some IDs expose a name for
        # matching. Evaluate that evidence separately for each scene.
        if any(type(summary.get(k)) is not int or summary[k] < 0
               for k in ("rows", "candidate", "distant", "sweeps")):
            raise ValueError("invalid survey summary")
        # Older studies lack the optional variant count. A single sample
        # cannot be both a plausible name and an actual subject match.
        variants = summary.get("variants", 0)
        unchecked = summary.get("uncheckedVariants", 0)
        if (type(variants) is not int or variants < 0 or type(unchecked) is not int or unchecked < 0
                or variants + unchecked + summary["candidate"] + summary["distant"] > summary["rows"]):
            raise ValueError("invalid survey match counts")
        values = _counters(summary, "rows partial named positioned unknownHeight namedFarXZ namedFar3D "
                           "maxNamed3D distinctFarIDs farXZ far3D candidate distant variants uncheckedVariants "
                           "sweeps pairs rechecks expired")
        # These buckets can now establish coverage. Fractional counts
        # and names attributed to partial rows cannot support a search.
        if any(type(values.get(k, 0)) is not int for k in ("named", "namedFarXZ", "namedFar3D", "partial")):
            raise ValueError("invalid survey exposure count")
        named = values.get("named")
        if unchecked and (named is None or variants + unchecked + summary["candidate"] + summary["distant"] > named):
            raise ValueError("unchecked variants exceed named rows")
        # Both far buckets can include the same unit. Their maximum is
        # a lower bound for legacy exports that lack the overall count.
        far_names = max(values.get("namedFarXZ", 0), values.get("namedFar3D", 0))
        seen_names = named if named is not None else far_names
        if far_names > seen_names or seen_names + values.get("partial", 0) > values["rows"]:
            raise ValueError("inconsistent survey name counts")
        for sub, total in (("namedFarXZ", "farXZ"), ("namedFar3D", "far3D"), ("pairs", "distant"),
                           ("distinctFarIDs", "farXZ"), ("distant", "far3D")):
            if values.get(sub, 0) > values.get(total, values["rows"]):
                raise ValueError("survey counts disagree")
        if any(v > values["rows"] for k, v in values.items() if k not in ("maxNamed3D", "sweeps")):
            raise ValueError("survey counts exceed samples")
        # Older studies cannot distinguish absent, malformed and stale
        # responses. Leave that breakdown unknown rather than invent zeros.
        if "detail" in summary:
            values["detail"] = _detail_counts(summary["detail"], values)
        detail = values.get("detail", {})
        if "unzoned" in summary:
            values["unzoned"] = _unzoned_counts(summary["unzoned"], detail)
        if "selection" in summary:
            selection = _selection_counts(summary["selection"], values)
            values["selection"] = selection
            selected_lists += selection["checks"]
            selected_batches += selection["requests"]
            # Older stages may have rolled out. Retained counts can be
            # smaller than the total, but can never exceed the shared API
            # budget. Validate before any queued catalog writes.
            if (type(cost.get("lists")) is not int or selected_lists > cost["lists"]
                    or type(cost.get("batches")) is not int or selected_batches > cost["batches"]):
                raise ValueError("selection comparisons exceed survey calls")
        values["limitedIDs"] = summary.get("limitedIDs") is True
        values["public_id"] = _stage(summary).public_id
        marker, area = _indicator(summary)
        values["indicator"] = marker
        # A timed window can spend its entire budget recording a marker.
        # Keep this distinct from a completed search. Only expose fixed
        # classifications, never copy arbitrary mode or instruction text.
        if not summary["rows"]:
            no_subject = (not summary["sweeps"] and summary.get("mode") in
                          ("marker", "ground", "defense", "need_tool"))
            values["search"] = "no_subject" if no_subject else "no_rows"
        elif summary["candidate"] or summary["distant"]:
            values["search"] = "observed_match"
        elif variants:
            values["search"] = "name_variant"
        elif unchecked:
            # A skipped reference has no established owner or location.
            # Even without another hint it rules out a negative site.
            values["search"] = "variant_unchecked"
        elif "unzoned" in values or (seen_names and detail.get("namedNoZone")):
            # A same-zone bystander cannot turn a discarded name into a
            # negative site. Keep the old no-name status for older exports
            # with zero searchable names and no separate measurements.
            values["search"] = "unverified_zone"
        elif values.get("selection", {}).get("hints"):
            # A selected clue can be absent from the scanned population.
            # The hint cannot prove a match or an empty location.
            values["search"] = "selection_hint"
        elif named == 0:
            # survey.lua excludes players, missing, partial and cross-zone
            # details from named. None of them tests the objective name.
            values["search"] = "no_named_units"
        elif seen_names and intact and not (marker and marker["changed"]) and summary["sweeps"]:
            values["search"] = "no_candidate"
            note = Note(_stage(summary), origin, "unknown", None, "", area)
            pending.append((db.failure, (note, "survey_no_candidate")))
        else:
            values["search"] = "inconclusive"
        coverage.append(values)
    for action, args in pending:
        action(*args)
    return dict(observations=len(rows), repeat_sightings=pairs, coverage=coverage,
                declared_build=build, **window)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    field = sub.add_parser("field", help="retain independently joined evidence")
    field.add_argument("field", type=Path)
    field.add_argument("journals", nargs="+", type=Path)
    survey = sub.add_parser("survey", help="import one private saved study")
    survey.add_argument("journal", type=Path)
    survey.add_argument("--build", required=True, help="observed client build from the same session")
    sub.add_parser("points", help="import local reviewed points").add_argument("file", type=Path)
    sub.add_parser("query", help="rank hints for one exact stage").add_argument("file", type=Path)
    sub.add_parser("stats", help="count observations and stop reasons")
    args = parser.parse_args()
    result = {}
    if args.action in ("query", "stats") and not args.database.is_file():
        parser.error("unknown study database")
    with Catalog(args.database) as db:
        if args.action == "field":
            result = load_field(db, args.field, args.journals)
        elif args.action == "survey":
            result = load_survey(db, _bytes(args.journal), args.build)
        elif args.action == "points":
            result = load_points(db, _bytes(args.file))
        elif args.action == "query":
            spec = runs.record(args.file)
            stage = Stage(**spec.pop("stage"))
            here = tuple(spec.pop("here"))
            if spec.get("area") is not None:
                spec["area"] = tuple(spec["area"])
            result["hints"] = [dict(asdict(h), confidence=h.note.origin.confidence)
                               for h in db.rank(stage, here, **spec)]
        result.update(rows=db.counts(), reasons=db.reasons())
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
