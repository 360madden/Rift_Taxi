"""Validate one saved IA diagnostic without consulting the game.

The offline catalog and private research archive share this parser. Only
load_survey applies queued operations to an explicitly supplied Catalog.
inspect_survey validates every row and returns the same measurements and
proposed operations without opening or changing any database. Use the
bounded journal literal reader, never execute a character file as Lua.
"""
from __future__ import annotations

import hashlib
import math
import re

from . import journal
from .catalog import Note, Origin
from .discovery import Stage
from .journal import literal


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


def _roster_shape(counts):
    """Describe one completed traversal using only the measured key counts.

    A numeric key can have a string value. The scanner never treats that
    value as a unit ID. Preserve exact multiplicities across frame slices
    without guessing which ID, if any, such a value refers to.
    """
    parts = ["player"] if counts["player"] else []
    for key, label in (("strings", "other string"), ("numeric", "numeric"), ("other", "other")):
        n = counts[key]
        if n:
            parts.append(f"{n} {label} " + ("key" if n == 1 else "keys"))
    return "player only" if parts == ["player"] else " + ".join(parts) or "empty"


def _roster(summary):
    """Read the first 12 list attempts in order, independent of queue admission.

    Each successful comparison needs an earlier baseline, possibly one
    still draining. A sweep additionally needs queue service, so completed
    baseline cursors are an upper bound on sweeps, never an equality.
    """
    rows = journal._rows(summary.get("roster"), 12)
    limited = summary.get("rosterLimited", False)
    if type(limited) is not bool or limited and len(rows) != 12:
        raise ValueError("invalid roster limit")
    result = []
    baseline = False
    complete = 0
    fields = "player strings numeric other"
    for row in rows:
        kind, state = row.get("kind"), row.get("state")
        counts = _counters(row, fields)
        if (kind not in ("baseline", "comparison") or state not in ("failed", "partial", "complete")
                or any(type(counts.get(k)) is not int for k in fields.split())
                or counts["player"] > 1 or state == "failed" and any(counts.values())
                or kind == "comparison" and not baseline):
            raise ValueError("invalid roster attempt")
        if kind == "baseline" and state != "failed":
            baseline = True
            complete += state == "complete"
        record = dict(kind=kind, state=state, **counts)
        if state == "complete":
            record["shape"] = _roster_shape(counts)
        result.append(record)
    if not limited and summary["sweeps"] > complete:
        raise ValueError("survey sweeps exceed completed baselines")
    return result, limited


def _roster_budget(coverage, cost):
    """Account for retained scenes against the whole window before any writes.

    Failed comparisons use a List call and an error, but never increment
    comparisons. Either the stage ring or local count limit can lose
    attempts. Missing records cannot justify spending the same call twice.
    """
    if not any("roster" in s for s in coverage):
        return
    if (not all("roster" in s for s in coverage)
            or any(type(cost.get(k)) is not int for k in ("lists", "comparisons", "errors"))):
        raise ValueError("missing roster call totals")
    rows = [r for s in coverage for r in s["roster"]]
    failed = sum(r["state"] == "failed" for r in rows)
    compared = sum(r["kind"] == "comparison" and r["state"] != "failed" for r in rows)
    omitted = sum(s["rosterLimited"] for s in coverage)
    # bind increments resets just before resolving a plan. An error
    # during that step may stop a study without creating another scene.
    resets = cost.get("resets")
    if resets is not None and (type(resets) is not int or resets < len(coverage)
                               or not cost["errors"] and min(resets, 16) != len(coverage)):
        raise ValueError("roster evidence disagrees with scene count")
    wrapped = len(coverage) == 16 and (resets is None or resets > len(coverage))
    if (len(rows) + omitted > cost["lists"] or failed > cost["errors"]
            or compared > cost["comparisons"] or len(rows) - compared > cost["lists"] - cost["comparisons"]
            or not (omitted or wrapped) and len(rows) != cost["lists"]):
        raise ValueError("roster evidence disagrees with survey calls")
    for s in coverage:
        if s["rosterLimited"] or "selection" not in s:
            continue
        # The independent selection check uses direct membership, even
        # for false specifiers. Only a *completed* walk with no other
        # string key can rule out a listed, non-observer selection.
        valid = [r for r in s["roster"] if r["state"] != "failed"]
        possible = sum(r["state"] == "partial" or r["strings"] > 0 for r in valid)
        if s["selection"]["checks"] > len(valid) or s["selection"]["listed"] > possible:
            raise ValueError("selection counts disagree with roster attempts")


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


_INTREPID_PROPS = {
    "operate": ("A Light to Read By", "Countering the Countermeasures", "Not Entirely Stable",
                "Restored Glory"),
    "collect": ("Tome Raider", "Lost Treasures of Hammerknell", "They Don't Make Them Like This Anymore!",
                "Dark Idolatry", "You Don't Want to Know What's in the Box"),
    "destructible": ("An End to the Pain", "Revoking the Abyssal Claim", "Unholy Growths"),
}


def _intrepid_prop(summary):
    """Return the exact first-slot hypothesis without accepting a room or title alone."""
    slot, title = summary.get("slot"), summary.get("questName")
    label, mode = summary.get("label"), summary.get("mode")
    if type(slot) is not int or slot != 1 or not all(isinstance(v, str) for v in (title, label, mode)):
        return None
    if title == "Seeds of Destruction" and mode == "destructible":
        if label.removesuffix(" #/#") == "Destroy the Seeds of Destruction in The Heart of Darkness":
            return "Seed of Destruction"
    if title in _INTREPID_PROPS.get(mode, ()):
        from .hammerknell import resolve
        line = resolve(title, slot, label)
        if line and label.removesuffix(" #/#") == line.instruction:
            return line.names[0]
    return None


def _prop_instruction(summary):
    """Allow the passive object check without widening active target rules."""
    label, mode = summary.get("label"), summary.get("mode")
    if "harvest" in summary or not isinstance(label, str) or len(label) > 1024:
        return False
    if mode == "operate":
        return bool(re.match(r"^\W*(?:#/#\W*)?(?:smash\W+open|sabotage)\W+\w", label, re.I))
    if mode != "destructible":
        return False
    # The companion strips the count and punctuation before checking
    # bare Smash. A tool clause or Smash open uses a different plan.
    words = re.findall(r"[a-z0-9']+", label.lower())
    return (len(words) >= 2 and words[0] == "smash" and words[1] != "open"
            and "with" not in words and "using" not in words)


def _object_clues(table, stage, private, expected_name=None):
    """Validate broad-area clues without creating catalog notes or filling in zones.

    The marker is the one measured alongside this object. Entry geometry
    can change by the time the object is seen. Preserve that distinction.
    """
    fields = "checks hover hints zoned"
    # Older records measured only checks and new admissions. Absence
    # of those admissions cannot reconstruct the underlying bindings.
    outcomes = "bound listed lookupErrors"
    if isinstance(table, dict) and any(k in table for k in outcomes.split()):
        fields += " " + outcomes
    data = _counters(table, fields)
    if any(type(data.get(k)) is not int for k in fields.split()):
        raise ValueError("invalid object counts")
    if "bound" in data and not (data["listed"] + data["hover"] <= data["bound"]
                                 <= data["checks"] - data["lookupErrors"]):
        raise ValueError("inconsistent mouseover counts")
    missing = stage.get("detail", {}).get("namedNoZone", 0)
    hints, zoned = data["hints"], data["zoned"]
    if (data["hover"] > data["checks"] or not 0 <= hints-zoned <= missing
            or zoned > stage.get("named", 0)):
        raise ValueError("inconsistent object counts")
    examples = []
    for row in journal._rows(table.get("examples"), 4):
        xyz = journal._point(row)
        observer = journal._point({k: row.get("p"+k) for k in "xyz"})
        marker = sample_marker(row)
        if (type(row.get("zoneKnown")) is not bool or type(row.get("hover")) is not bool
                or "zone" in row or not marker or not 3 < (marker[3] or 0) < 255
                or math.hypot(xyz[0]-marker[0], xyz[2]-marker[2]) > marker[3]+1e-6):
            raise ValueError("invalid object projection")
        examples.append(dict(name=journal._text(row.get("name"), 64), xyz=xyz, observer=observer,
                             marker=marker, zoneKnown=row["zoneKnown"], hover=row["hover"]))
    if expected_name and any(e["name"].lower() != expected_name.lower() for e in examples):
        raise ValueError("unexpected Intrepid prop name")
    known = sum(e["zoneKnown"] for e in examples)
    if (bool(examples) != bool(hints) or known > zoned or len(examples)-known > hints-zoned
            or any(e["hover"] for e in examples) and not data["hover"]):
        raise ValueError("inconsistent object examples")
    if private:
        data["examples"] = examples
    return data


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


_DANGER_STOPS = ("combat", "player_down", "health_loss")


def _interruption(report, stop):
    """Validate the observer at an emergency stop. Withhold private XYZ.

    Player HP can be unavailable at combat onset. A zero attributed to
    the player requires a measured positive maximum. A partial point
    cannot describe a position. Never turn this observer into a unit.
    """
    point = report.get("interruption")
    if stop not in _DANGER_STOPS:
        if point is not None:
            raise ValueError("unexpected survey interruption")
        return None
    if (not isinstance(point, dict) or not isinstance(point.get("zone"), str)
            or not 0 < len(point["zone"]) <= 128):
        raise ValueError("missing survey interruption")
    hp = _counters(point, "health healthMax previousHealth")
    if (hp and ("health" not in hp or not hp.get("healthMax"))
            or (hp.get("health") == 0) != (stop == "player_down")
            or ("previousHealth" in hp) != (stop == "health_loss")
            or stop == "health_loss" and not 0 < hp["health"] < hp["previousHealth"] <= hp["healthMax"]):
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
                            *_DANGER_STOPS)):
        raise ValueError("bad survey termination")
    if "windowSeconds" in cost or "elapsed" in cost or stop is not None:
        if (cost.get("windowSeconds") != 60 or not 0 <= cost.get("elapsed", -1) <= 60
                or stop == "time_limit" and cost["elapsed"] != 60
                or stop in _DANGER_STOPS and cost["elapsed"] >= 60):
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
    if "zoneEvents" in report:
        if type(report["zoneEvents"]) is not bool:
            raise ValueError("invalid zone event support")
        window["zoneEvents"] = report["zoneEvents"]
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


def sample_marker(row):
    """Keep XYZ and optional radius distinct from the catalog's zero sentinel."""
    values = {k[1:]: row[k] for k in ("mx", "my", "mz") if k in row}
    if "radius" in row:
        values["radius"] = row["radius"]
    return journal._point(values, marker=True) if values else None


def _observer(table, key, cost, marker, private):
    """Validate first and last fresh scene samples independently of the save.

    Frame age is measured on the update clock. Only elapsedMs is relative
    to the real survey timer. A fresh cached sample may predate the first
    update by up to 349 whole milliseconds. Do not subtract these clocks
    or use the final journal's position to supply a missing measurement.
    """
    window = table.get("observer")
    points = _ring(table, "areas", 8)
    limited = table.get("areasLimited", False)
    if (not isinstance(window, dict) or type(limited) is not bool
            or cost.get("windowSeconds") != 60 or "elapsed" not in cost):
        raise ValueError("Invalid timed observer record.")
    n = journal._number(window.get("samples"), 1, integer=True)
    if ("last" in window) != (n > 1):
        raise ValueError("Inconsistent observer endpoint count.")
    areas, keys = [], []
    for i in range(1, len(points)+1):
        area = points[i]
        index = area.get("key")
        if isinstance(index, str):
            journal._text(index, 64)
        elif index is not None:
            journal._number(index, -65534, 65534, integer=True)
        if index is not None and index in keys:
            raise ValueError("Duplicate indicator key.")
        keys.append(index)
        areas.append(journal._point(area, marker=True))

    def endpoint(row):
        if not isinstance(row, dict):
            raise ValueError("Missing observer endpoint.")
        elapsed = journal._number(row.get("elapsedMs"), 0, 59999, integer=True)
        age = journal._number(row.get("ageMs"), 0, 349, integer=True)
        hp = journal._number(row.get("health"))
        maximum = journal._number(row.get("healthMax"))
        # The add-on never samples a held, down or low-health observer.
        # Combat and down events have their own independent stop record.
        if elapsed > cost["elapsed"]*1000+1e-6 or not maximum or hp/maximum < .35:
            raise ValueError("Invalid observer timing or health.")
        done = None
        if "done" in row:
            if key.total is None:
                raise ValueError("Unexpected observer count.")
            done = journal._number(row["done"], 0, key.total, integer=True)
        return dict(xyz=journal._point(row), marker=sample_marker(row), elapsedMs=elapsed, ageMs=age,
                    done=done, health=hp, healthMax=maximum,
                    place=journal._text(row["place"]) if "place" in row else None)

    first = endpoint(window.get("first"))
    last = endpoint(window["last"]) if n > 1 else None
    current = first["marker"]
    changed = table.get("changedMarker", False)
    if last and (last["elapsedMs"] < first["elapsedMs"]
                 or last["marker"] != current and not changed):
        raise ValueError("Inconsistent last observer sample.")
    # A marker can first appear after the opening sample, or a ninth
    # indicator can be nearest. Keep the independently resolved marker.
    if not limited and ((current is not None) != bool(areas) or areas and current not in areas):
        raise ValueError("Observer marker disagrees with initial indicators.")
    if current is None:
        if marker is not None and not changed:
            raise ValueError("Missing opening marker.")
    else:
        x, y, z = first["xyz"]
        distance = math.hypot(current[0]-x, current[2]-z)
        if (not marker or current != journal._point(table["marker"], marker=True)
                or not math.isclose(distance, marker["horizontal"], abs_tol=.001)
                or current[1] is not None and not math.isclose(current[1]-y, marker["dy"], abs_tol=.001)
                or any(math.hypot(a[0]-x, a[2]-z)+.001 < distance for a in areas)):
            raise ValueError("Inconsistent observer marker geometry.")
    name = journal._text(table["questName"]) if "questName" in table else None
    region = journal._text(table["region"]) if "region" in table else None
    if private:
        return dict(observer=dict(samples=n, first=first, last=last), entryAreas=areas, entryKeys=keys,
                    areasLimited=limited, questName=name, region=region)
    return dict(observer=dict(samples=n, firstMs=first["elapsedMs"], lastMs=last["elapsedMs"] if last else None,
                              areas=len(areas), limited=limited))


def load_survey(db, raw, build):
    """Read the character-local survey only as data. Build is declared.

    Overwritten entries cannot be reconstructed. Neither a distant match
    nor an aggregate count qualifies as an interaction. Suppress names
    and any extraneous identifiers in the command summary.
    """
    origin = Origin("survey", build, hashlib.sha256(raw).hexdigest(), "local only")
    result, pending = inspect_survey(literal(raw), origin)
    # Choose callbacks locally. No strings from a journal name a method.
    actions = {"sighting": db.sighting, "reject": db.reject, "failure": db.failure}
    for action, args in pending:
        actions[action](*args)
    return result


def inspect_survey(document, origin, *, positions=False):
    """Classify a validated book, including interrupted and untimed legacy studies."""
    report = document.get("discovery")
    if (document.get("version") != 2 or not isinstance(report, dict)
            or report.get("version") != 1):
        raise ValueError("missing discovery study")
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
            pending.append(("sighting", (note,)))
        elif reason in rejected:
            pending.append(("reject", (note, reason)))
        else:
            raise ValueError("unknown survey reason")
    window = _window(report)
    cost = window["cost"]
    if "addonVersion" in report:
        version = journal._text(report["addonVersion"], 32)
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
            raise ValueError("Invalid survey add-on version.")
        window["addonVersion"] = version
    # Lost data or an incomplete window cannot support a negative search.
    # Still retain separately observed positives and explicit rejections.
    intact = (not cost.get("errors") and not cost.get("overflows")
              and ("windowSeconds" not in cost or window["stop"] == "time_limit"))
    coverage = []
    selected_lists = selected_batches = 0
    zone_reads = hover_checks = 0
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
        # Absent in older studies. An empty array in a new scene means
        # no List attempt, distinct from a successfully read empty table.
        # An event may supply a name even when List offered no usable ID.
        # Preserve those observations without declaring a failed site.
        searchable = True
        if "roster" in summary or "rosterLimited" in summary:
            roster, limited = _roster(summary)
            values.update(roster=roster, rosterLimited=limited)
            searchable = (not limited and any(r["strings"] for r in roster)
                          and all(r["state"] == "complete" and not r["numeric"] and not r["other"]
                                  for r in roster))
        # Older studies cannot distinguish absent, malformed and stale
        # responses. Leave that breakdown unknown rather than invent zeros.
        if "detail" in summary:
            values["detail"] = _detail_counts(summary["detail"], values)
        detail = values.get("detail", {})
        if "unzoned" in summary:
            values["unzoned"] = _unzoned_counts(summary["unzoned"], detail)
        # The opt-in observer has one list clock and one eight-ID retry
        # allowance for the entire survey, including across task types.
        # Older Harvest-only records keep their original keys and totals.
        kind = "prop" if "prop" in summary else "harvest"
        expected_name = None
        if kind == "prop":
            expected_name = _intrepid_prop(summary)
            if "harvest" in summary or (not expected_name and not _prop_instruction(summary)):
                raise ValueError("invalid prop instruction")
        elif "harvest" in summary and summary.get("mode") != "collect":
            raise ValueError("invalid harvest mode")
        if "zoneRetry" in summary:
            retry = _counters(summary["zoneRetry"], "queued confirmed harvest prop")
            speculative = retry.get(kind, 0)
            if (type(retry.get("queued")) is not int or type(retry.get("confirmed")) is not int
                    or retry.get("harvest" if kind == "prop" else "prop", 0)
                    or type(speculative) is not int or speculative > retry["queued"]
                    or window.get("zoneEvents") is False and speculative != retry["queued"]
                    or not 1 <= retry["queued"] <= values.get("unzoned", {}).get("distinctIDs", 0)
                    or retry["confirmed"] > min(retry["queued"], seen_names)):
                raise ValueError("invalid zone refresh counts")
            zone_reads += retry["queued"]
            if zone_reads > 8:
                raise ValueError("zone refresh budget exceeded")
            values["zoneRetry"] = retry
        if kind in summary:
            values[kind] = _object_clues(summary[kind], values, positions, expected_name)
            hover_checks += values[kind]["checks"]
            if type(cost.get("lists")) is not int or hover_checks > cost["lists"]:
                raise ValueError("object checks exceed list budget")
        clues = values.get(kind, {})
        if values.get("zoneRetry", {}).get(kind, 0) > clues.get("hints", 0)-clues.get("zoned", 0):
            raise ValueError("object refreshes exceed missing-zone clues")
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
        if any(k in summary for k in ("observer", "areas", "areasLimited", "questName", "region")):
            values.update(_observer(summary, _stage(summary), cost, marker, positions))
        # A timed window can spend its entire budget recording a marker.
        # Keep this distinct from a completed search. Only expose fixed
        # classifications, never copy arbitrary mode or instruction text.
        if not summary["rows"]:
            no_subject = (not summary["sweeps"] and summary.get("mode") in
                          ("marker", "ground", "defense", "need_tool"))
            values["search"] = "no_subject" if no_subject else "no_rows"
        elif summary["candidate"] or summary["distant"]:
            values["search"] = "observed_match"
        elif clues.get("hints"):
            values["search"] = kind + "_hint"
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
        elif kind in values:
            # A roster of bystanders says nothing about unlisted objects.
            values["search"] = "inconclusive"
        elif seen_names and intact and searchable and not (marker and marker["changed"]) and summary["sweeps"]:
            values["search"] = "no_candidate"
            note = Note(_stage(summary), origin, "unknown", None, "", area)
            pending.append(("failure", (note, "survey_no_candidate")))
        else:
            values["search"] = "inconclusive"
        coverage.append(values)
    _roster_budget(coverage, cost)
    return (dict(observations=len(rows), repeat_sightings=pairs, coverage=coverage,
                 declared_build=origin.build, **window), pending)
