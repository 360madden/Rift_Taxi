"""Private location evidence for an explicitly imported IA journal.

extract reads a bounded, already parsed character document and returns
a grouping key, a small page summary and the full offline record. Reads
no files and never calls a scanner or writes to the discovery catalog.

An add-on book can outlive its survey. Keep its own snapshots, the state
at save time and earlier journal changes distinct. Neither shared stage
keys nor geographic proximity establish a simultaneous observation.
"""
from __future__ import annotations

from dataclasses import asdict
import math
import re

from . import journal, survey
from .catalog import Origin
from .discovery import Stage


def _typed_tree(value):
    """Normalize Lua field order without folding string and integer keys.

    Older books have no unique run identifier. Identical books for the
    same character are one *record*, possibly from several saved files.
    Keep every distinct save and never count these groups as clearances.
    """
    if isinstance(value, dict):
        return [(key, _typed_tree(v)) for key, v in
                sorted(value.items(), key=lambda item: (isinstance(item[0], str), item[0]))]
    return value


def _identity(key):
    """Keep the exact sparse key. A signed quest prefix is for search only."""
    journal._text(key.label, 1024)
    if isinstance(key.slot, str):
        journal._text(key.slot, 64)
    elif abs(key.slot) >= 2**53:
        raise ValueError("Invalid survey objective index.")
    return dict(asdict(key), public_id=key.public_id)


def _coordinates(row, keys):
    """Never splice one point across multiple samples, including height."""
    if not all(k in row for k in keys):
        return None
    return [journal._number(row[k], -1e6, 1e6) for k in keys]


def _sample_marker(row):
    """The catalog uses a zero sentinel. Keep an absent raw radius unknown."""
    values = {k[1:]: row[k] for k in ("mx", "my", "mz") if k in row}
    if "radius" in row:
        values["radius"] = row["radius"]
    return journal._point(values, marker=True) if values else None


def _example(row, role, key):
    """A diagnostic clue can lack a unit zone, a height, or all coordinates.

    The selected observer is captured in the same sample. The add-on
    rejects an explicitly different zone before recording a selection.
    Do not transfer that fact to any of the separately inspected units.
    """
    if row.get("reason") not in ("subject", "spelling", "name_variant"):
        raise ValueError("Invalid survey hint.")
    xz = _coordinates(row, "xz")
    if xz is None and any(k in row for k in "xyz"):
        raise ValueError("Incomplete survey hint.")
    xyz = None if xz is None else [xz[0], journal._number(row["y"], -1e6, 1e6)
                                   if "y" in row else None, xz[1]]
    observer = _coordinates(row, ("px", "py", "pz"))
    if observer is None:
        raise ValueError("Missing survey hint observer.")
    selected = role == "selected"
    return dict(role=role, name=journal._text(row.get("name"), 64), reason=row["reason"],
                observer=observer, xyz=xyz, marker=_sample_marker(row), listed=row["listed"] if selected else None,
                zone=key.zone if selected and row["zoneKnown"] else None)


def _history(changes, key, areas):
    """Match observations against one unambiguous marker in this same save.

    A change is an occasional observer sample. The journal doesn't give
    survey start times in this clock or a safe continuous walking path.
    Exclude transfers, other stages and same-title aliases completely.
    """
    rows = []
    for i in range(1, len(changes)+1):
        c = changes[i]
        if (c.get("domain") != "instant" or c.get("kind") != "observed"
                or c.get("id") != key.quest or c.get("zone") != key.zone
                or c.get("index") != key.slot or not c.get("label")):
            continue
        item = journal._stage(c, change=True)
        if (item["feet"] is None or areas.count(item["marker"]) != 1
                or Stage(key.zone, key.quest, item["index"], item["label"], item["total"]) != key):
            continue
        hits = journal._number(c["hits"], integer=True) if "hits" in c else None
        direct = (journal._number(c["objectiveHits"], 0, hits if hits is not None else 1e12, integer=True)
                  if "objectiveHits" in c else None)
        rows.append(dict(at=journal._number(c["at"]) if "at" in c else None,
                         area=areas.index(item["marker"])+1, xyz=item["feet"], done=item["done"],
                         hits=hits, objectiveHits=direct))
    return rows


def _context(doc, key, marker):
    """Current quest and saved feet are optional, independent context.

    A survey may be saved again after zoning. Require a single matching
    instant quest, exact typed objective key, text, total and first marker.
    Never guess by quest title, list ordinal or just the closest point.
    """
    player = doc["player"]
    quests = doc.get("quests")
    if player.get("zone") != key.zone or not isinstance(quests, dict) or marker is None:
        return None
    found = [q for q in quests.values() if isinstance(q, dict) and q.get("domain") == "instant"
             and q.get("id") == key.quest]
    if len(found) != 1 or not isinstance(found[0].get("objective"), dict):
        return None
    q = found[0]
    obj = q["objective"].get(key.slot)
    if not isinstance(obj, dict) or not obj.get("description") or not q.get("name"):
        return None
    if Stage(key.zone, key.quest, key.slot, obj["description"], obj.get("count") or None) != key:
        return None
    indicators = obj.get("indicator", {})
    if not isinstance(indicators, dict) or len(indicators) > 64:
        raise ValueError("Invalid survey indicator set.")
    # Lua may use sparse keys. Keep their exact types separately from
    # the display number assigned to each area in this saved file.
    keys = [journal._text(k, 64) if isinstance(k, str) else k for k in indicators]
    areas = [journal._point(area, marker=True) for area in indicators.values()]
    if areas.count(marker) != 1:
        return None
    done = (journal._number(obj["countDone"], 0, key.total, integer=True)
            if "countDone" in obj and key.total is not None else None)
    observer = dict(xyz=_coordinates(player, ("coordX", "coordY", "coordZ")),
                    location=journal._text(player["locationName"]) if player.get("locationName") else None)
    for k in ("health", "healthMax"):
        if k in player:
            observer[k] = journal._number(player[k])
    return dict(name=journal._text(q["name"]), areaKeys=keys, region=journal._text(q["categoryName"])
                if q.get("categoryName") else None, done=done, areas=areas, observer=observer,
                history=_history(doc.get("changes", {}), key, areas))


def _review(context, examples):
    """Project each circle independently. An overlap can count in both.

    Every distance here uses the saved observer, unlike the initial
    survey range. Earlier samples reference the marker recorded at their
    own time. Never silently move them to today's nearest center.
    Counts of selected and unzoned examples are projections only.
    """
    here = context["observer"]["xyz"]
    for i, (x, y, z, radius) in enumerate(context["areas"], 1):
        def horizontal(p):
            return math.hypot(x-p[0], z-p[2])

        def inside(samples):
            if not radius:
                return None
            return sum(1 for p in samples if p and horizontal(p) <= radius)

        earlier = [r["xyz"] for r in context["history"] if r["area"] == i]
        xz = horizontal(here) if here else None
        yield dict(xz=xz, dy=y-here[1] if here and y is not None else None,
                   inside=xz <= radius if radius and here else None,
                   historySamples=len(earlier), historyInside=inside(earlier),
                   selectedInside=inside(e["xyz"] for e in examples if e["role"] == "selected"),
                   missingZoneInside=inside(e["xyz"] for e in examples if e["role"] == "missing_zone"))


def _sample(row, note):
    """Keep the independent 64-entry ring even after its scene rolls out.

    Rejected rows can describe owned or unrelated units. Limit displayed
    names to subject matches and name variants. Do not save unit IDs,
    player names, specifiers, ownership or unvalidated template strings.
    """
    reason = row["reason"]
    show = reason in ("candidate", "distant", "spelling", "name_variant")
    return dict(_identity(note.stage), reason=reason, xyz=note.point, marker=_sample_marker(row),
                name=note.name if show else None, template=note.template if show else None,
                paired=row.get("paired", False), elapsed=row.get("elapsed") if row.get("paired") else None,
                motion=row.get("motion") if row.get("paired") else None,
                horizontal=row.get("horizontal") if reason in ("candidate", "distant") else None,
                spatial=row.get("spatial") if reason in ("candidate", "distant") else None)

def extract(doc, digest):
    """Return immutable evidence for this snapshot or None for legacy files.

    The private grouping token includes owner scope but never appears in
    the viewer. File identity is a separate digest used by --check. A
    saved journal does not establish its client build or add-on version.
    """
    if "discovery" not in doc:
        return None
    book = doc["discovery"]
    result, pending = survey.inspect_survey(doc, Origin("survey", "unknown", digest, "local only"))
    owner = tuple(doc["player"][k] for k in ("id", "name", "shard"))
    token = journal.identity(owner, _typed_tree(book))
    result.pop("declared_build")
    if "interruption" in result:
        point = book["interruption"]
        if not re.fullmatch(r"z[0-9A-Fa-f]{16}", point["zone"]):
            raise ValueError("Invalid survey stop zone.")
        result["interruption"].update(zone=point["zone"], xyz=_coordinates(point, "xyz"))

    # The ring cursor orders retained rows, not stages. Repeated stage
    # keys can represent different scenes. Keep samples independent of
    # those scenes, never join to whichever one happens to be first.
    rows = book["rows"]
    samples = []
    for i in range(len(rows)):
        row = rows[1+(book["last"]+i) % len(rows)]
        note = pending[i][1][0]
        samples.append(_sample(row, note))
    readings, summaries = [], []
    for stage, coverage in zip(book["stages"].values(), result.pop("coverage"), strict=True):
        key = survey._stage(stage)
        marker = journal._point(stage.get("marker"), marker=True)
        context = _context(doc, key, marker)
        examples = [_example(v, "missing_zone", key)
                    for v in stage.get("unzoned", {}).get("examples", {}).values()]
        if examples:
            # Each stored spelling comes from one whole sample. It can
            # be missing Y, but that must agree with the stage totals.
            counts = coverage["unzoned"]
            complete = sum(1 for e in examples if e["xyz"] and e["xyz"][1] is not None)
            if (complete > counts["hintXYZ"]
                    or len(examples)-complete > counts["hints"]-counts["hintXYZ"]):
                raise ValueError("Inconsistent survey hint positions.")
        if "example" in stage.get("selection", {}):
            examples.append(_example(stage["selection"]["example"], "selected", key))
        if context:
            context["areaReview"] = list(_review(context, examples))
        label = _identity(key)
        readings.append(dict(label, **coverage, marker=marker, examples=examples, context=context))
        summaries.append(dict(label, search=coverage["search"], rows=coverage["rows"],
                              named=coverage.get("named"), sweeps=coverage["sweeps"],
                              name=context["name"] if context else None))
    summary = dict(stop=result["stop"], elapsed=result["cost"].get("elapsed"), stages=summaries)
    detail = dict(result, stages=readings, samples=samples,
                  savedAt=journal._number(doc["at"]) if "at" in doc else None)
    return token, summary, detail
