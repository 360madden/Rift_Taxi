"""Stage-by-stage IA journal history for the offline research archive.

index() accepts the same validated character document as journal.evidence.
page() and detail() only query the private SQLite transaction supplied
by research.py. No game files, account lookups, network or catalog writes.

A change is an occasional report of the observer's position and counters.
It can carry a target *name* with no unit coordinates. Never promote that
name to a position or connect a path across frames, saves or transfers.
"""
from __future__ import annotations

from dataclasses import asdict
import json
import math

from . import journal
from .discovery import Stage

_PAGE = 192  # One whole add-on change ring. A long-lived stage can have many pages.
_TABLES = (
    """CREATE TABLE journal_stages (
        id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, body TEXT NOT NULL)""",
    """CREATE TABLE journal_points (
        id INTEGER PRIMARY KEY, stage INTEGER NOT NULL, token TEXT NOT NULL UNIQUE, body TEXT NOT NULL)""",
    "CREATE INDEX by_journal_stage ON journal_points(stage,id)",
    """CREATE TABLE point_sources (
        digest TEXT NOT NULL, point INTEGER NOT NULL, PRIMARY KEY (digest,point))""",
    "CREATE INDEX by_journal_point ON point_sources(point,digest)",
)
_CONFLICT = "Journal positions missing or changed. Check the original source and archive."


def _map_context(row, point):
    """Preserve advice as its own layer. Never join a lead into unit XYZ."""
    count = journal._number(row.get("areaCount"), 1, 1_000_000, integer=True)
    choice = journal._number(row.get("areaChoice"), 1, count, integer=True)
    edge = journal._number(row.get("areaEdge"), 0, 3e6)
    ground = row.get("areaGround")
    if ground not in ("unknown", "inside", "high", "low", "band"):
        raise ValueError("Invalid map ground status.")
    limited = row.get("areasLimited", False)
    areas = [journal._point(m, marker=True) for m in journal._rows(row.get("areas", {}), 32)]
    marker = journal._point(row["areaMarker"], marker=True) if "areaMarker" in row else point["marker"]
    feet = point["feet"]
    if (not marker or not feet or type(limited) is not bool or (limited and areas)
            or not limited and (len(areas) != count or areas[choice-1] != marker)
            or any(a[3] is None or not 3 < a[3] < 255 for a in [marker, *areas])
            or not math.isclose(edge, max(0., math.dist(marker[:3:2], feet[::2])-marker[3]), abs_tol=.001)):
        raise ValueError("Inconsistent map areas.")
    lead = None
    if "areaLead" in row:
        site = row["areaLead"]
        if not isinstance(site, dict) or site.get("source") not in ("map", "survey", "journal", "replay"):
            raise ValueError("Invalid map lead source.")
        xyz = journal._point(site, marker=site["source"]=="map")[:3]
        if math.dist(xyz[::2], marker[:3:2]) > marker[3]+.001:
            raise ValueError("Historical site outside the chosen highlight.")
        lead = dict(source=site["source"], xyz=xyz)
    sighting = None
    if "areaSight" in row:
        hit = row["areaSight"]
        xyz = journal._point(hit)
        if not xyz:
            raise ValueError("Missing distant sighting.")
        index = journal._number(hit.get("area"), 1, count, integer=True)
        distance = journal._number(hit.get("distance"), 0, 4e6)
        circle = journal._point(hit.get("marker"), marker=True) if limited else areas[index-1]
        if (not circle or circle[3] is None or not 3 < circle[3] < 255 or distance <= 120
                or math.dist(xyz[::2], circle[:3:2]) > circle[3]+.001
                or not math.isclose(math.dist(xyz, feet), distance, abs_tol=.001)):
            raise ValueError("Inconsistent distant sighting.")
        sighting = dict(area=index, marker=circle, name=journal._text(hit.get("name")), xyz=xyz,
                        distance=distance)
    reference = row.get("areaReference", False)
    if type(reference) is not bool:
        raise ValueError("Invalid map reference.")
    return dict(areas=areas, marker=marker, limited=limited, count=count, choice=choice, ground=ground, edge=edge,
                lead=lead, reference=reference, sighting=sighting)


def changes(document, digest):
    """Yield original ordinal, stage token, stage, point token and point.

    Keep the ordinal so filtered changes cannot create a false adjacency.

    Stage identity includes owner scope and the complete typed objective.
    Progress, player, marker and contributor observations vary independently.
    Repeated identical rows with a frame time share a point. Without a
    clock, restrict deduplication to the original source and row number.
    """
    owner = tuple(document["player"][k] for k in ("id", "name", "shard"))
    default = "instant" if document["version"] == 1 else None
    for ordinal, row in enumerate(journal._rows(document.get("changes", {}), _PAGE), 1):
        if (row.get("domain", default) != "instant" or row.get("kind") not in ("observed", "confirmed")
                or not row.get("quest") or not row.get("label") or row.get("index") is None):
            continue
        stage = journal._stage(row, change=True)
        if not any(stage[k] for k in ("feet", "marker", "unit")):
            continue
        quest, zone = journal._keys(row)
        key = Stage(zone, quest, stage["index"], stage["label"], stage["total"])
        info = dict(asdict(key), public_id=key.public_id, name=journal._text(row["quest"]))
        scope = journal.identity(owner, info)
        # Only the add-on's recognized non-player classifications can
        # carry a displayed label. Unit IDs and owner fields stay out.
        role = row.get("reason") if row.get("reason") in ("objective", "attacker", "assist") else None
        name = journal._text(row["target"]) if role and row.get("target") else None
        hits = journal._number(row["hits"], integer=True) if "hits" in row else None
        objective = (journal._number(row["objectiveHits"], 0, hits if hits is not None else 1e12, integer=True)
                     if "objectiveHits" in row else None)
        at = journal._number(row["at"]) if "at" in row else None
        point = dict(kind=row["kind"], at=at, done=stage["done"], feet=stage["feet"], unit=stage["unit"],
                     marker=stage["marker"], role=role, name=name, hits=hits, objectiveHits=objective)
        if "areaCount" in row:
            point["map"] = _map_context(row, point)
        sample = journal.identity(scope, point, (digest, ordinal) if at is None else None)
        yield ordinal, scope, info, sample, point


def _present(db):
    """Older archives need no alteration for ordinary read-only queries."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='journal_stages'").fetchone()


def _store(db, table, token, data, check, stage=None):
    """Compare an existing projection byte for byte. Never repair it on replay."""
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    row = db.execute(f"SELECT id,body FROM {table} WHERE token=?", (token,)).fetchone()
    if row:
        if body != row[1]:
            raise ValueError(_CONFLICT)
        return row[0]
    if check:
        raise ValueError(_CONFLICT)
    if stage is None:
        return db.execute("INSERT INTO journal_stages(token,body) VALUES(?,?)", (token, body)).lastrowid
    return db.execute("INSERT INTO journal_points(token,body,stage) VALUES(?,?,?)", (token, body, stage)).lastrowid


def index(db, doc, digest, check):
    """Backfill old journal digests and validate original point membership.

    The source link table retains every save containing the same point.
    A mismatching projection, swapped stage or extra link fails a check.
    Source and observations commit atomically with the other IA evidence.
    """
    rows = list(changes(doc, digest))
    if not _present(db):
        if not rows:
            return
        if check:
            raise ValueError("Locations missing. Reimport the original journal to index its positions.")
        for sql in _TABLES:
            db.execute(sql)
    expected = set()
    for _, scope, info, sample, point in rows:
        stage = _store(db, "journal_stages", scope, info, check)
        number = _store(db, "journal_points", sample, point, check, stage)
        expected.add((number, stage))
        if not check:
            db.execute("INSERT OR IGNORE INTO point_sources VALUES(?,?)", (digest, number))
    found = db.execute("""SELECT point,p.stage FROM point_sources s LEFT JOIN journal_points p ON s.point=p.id
                          WHERE digest=?""", (digest,))
    if set(found) != expected:
        raise ValueError(_CONFLICT)


def _summary(db, number, body):
    item = json.loads(body)
    count, sources = db.execute("""SELECT count(DISTINCT p.id),count(DISTINCT s.digest)
        FROM journal_points p JOIN point_sources s ON s.point=p.id WHERE p.stage=?""", (number,)).fetchone()
    return dict(item, id=number, samples=count, sources=sources)


def page(db, totals, bounds):
    """Return a bounded page of stage descriptions without expanding points."""
    totals.update(stages=0, journalSamples=0)
    if not _present(db):
        return []
    totals["stages"] = db.execute("SELECT count(*) FROM journal_stages").fetchone()[0]
    totals["journalSamples"] = db.execute("SELECT count(*) FROM journal_points").fetchone()[0]
    rows = db.execute("SELECT id,body FROM journal_stages ORDER BY id DESC LIMIT ? OFFSET ?", bounds)
    return [_summary(db, *row) for row in rows]


def _placeholders(values):
    # Bind only IDs on the visible page (at most 192 points or 129 saves).
    return ",".join("?" for _ in values)


def _seen_markers(point):
    """Include unselected circles, including retained examples after rollover."""
    advice = point.get("map", {})
    values = [point["marker"], advice.get("marker"), *advice.get("areas", ())]
    if advice.get("sighting"):
        values.append(advice["sighting"]["marker"])
    return dict.fromkeys(tuple(m) for m in values if m)


def _shared_markers(db, stage):
    """Find one witness per marker, even outside this page of stages.

    The change records the observer's zone. A marker can be visible before
    transport. An identical marker on the same objective in two observer
    zones in a single journal is a warning, never a destination assignment.
    Require common source bytes, so two owners or independent saves cannot
    supply each other's evidence. The raw stage remains unchanged.
    """
    groups, ids = {}, []
    for p in stage["points"]:
        markers = _seen_markers(p)
        if markers:
            ids.append(p["id"])
        for marker in markers:
            groups.setdefault(marker, []).append(p["id"])
    fields = ("quest", "name", "slot", "label", "total")
    if not groups:
        return
    # Read peer rows once for this entire page, even with 192 distinct
    # centers and many overlapping journal saves. Membership is indexed in
    # both directions. The IN subqueries deduplicate before reading bodies.
    sql = f"""SELECT p.id,p.stage,s.body,p.body FROM journal_points p
        JOIN journal_stages s ON s.id=p.stage
        WHERE p.stage<>? AND p.id IN (
            SELECT point FROM point_sources WHERE digest IN (
                SELECT digest FROM point_sources WHERE point IN ({_placeholders(ids)})))
        ORDER BY p.id"""
    for number, other, body, sample in db.execute(sql, (stage["id"], *ids)):
        peer = json.loads(body)
        if peer["zone"] == stage["zone"] or any(peer[k] != stage[k] for k in fields):
            continue
        # The common save above might refer only to a different marker
        # on this page. Confirm the exact shared geometry before linking.
        for marker in _seen_markers(json.loads(sample)):
            points = groups.get(marker)
            if not points:
                continue
            if len(points) != len(ids):
                same = f"""SELECT 1 FROM point_sources a JOIN point_sources b USING(digest)
                           WHERE a.point=? AND b.point IN ({_placeholders(points)}) LIMIT 1"""
                if not db.execute(same, (number, *points)).fetchone():
                    continue
            yield dict(marker=list(marker), otherStage=other, otherPoint=number, otherZone=peer["zone"])
            del groups[marker]
        if not groups:
            return


def for_export(db, stage, surveys):
    """Link all and only visible saves containing a displayed point.

    The representative source on the point can be any earlier copy.
    Intersect the bounded pages in SQLite rather than exporting every
    journal digest. Preserve the selected CLI page without modifying it.
    """
    fields = ("quest", "zone", "slot", "label", "total")
    saves = {book["sourceSHA256"]:book["id"] for book in surveys
             if any(all(stage[k] == scene[k] for k in fields) for scene in book["stages"])}
    ids = [p["id"] for p in stage["points"]]
    linked = []
    if ids and saves:
        sql = f"""SELECT DISTINCT digest FROM point_sources
                  WHERE digest IN ({_placeholders(saves)}) AND point IN ({_placeholders(ids)})"""
        linked = sorted(saves[h] for h, in db.execute(sql, (*saves, *ids)))
    return dict(stage, surveySaves=linked)


def observation(db, number, point_id):
    """Read one exact sample and its marker conflicts without paging older rows.

    Match the pair even though a point ID is unique. This catches stale
    selections from a different stage. Use the same representative digest
    and shared-marker rule as detail(), scoped to just this observation.
    """
    row = _present(db) and db.execute(
        """SELECT s.body,p.body,(SELECT min(digest) FROM point_sources WHERE point=p.id),
                  (SELECT count(*) FROM point_sources WHERE point=p.id)
           FROM journal_points p JOIN journal_stages s ON p.stage=s.id
           WHERE p.id=? AND s.id=?""", (point_id, number)).fetchone()
    if not row or not row[2]:
        raise ValueError("Unknown IA stage and point combination. Check the research archive.")
    stage = dict(json.loads(row[0]), id=number)
    point = dict(json.loads(row[1]), id=point_id, sourceSHA256=row[2], copies=row[3])
    shared = {tuple(w["marker"]) for w in _shared_markers(db, dict(stage, points=[point]))}
    return stage, point, _seen_markers(point), shared


def detail(db, number, before=None):
    """Return at most one ring, oldest import first, with a stable older cursor.

    Point IDs order imports and cannot reconstruct elapsed time. Source
    digests let a developer independently recover the saved journal.
    Use a representative digest plus a count to avoid unbounded expansions.
    """
    row = _present(db) and db.execute("SELECT id,body FROM journal_stages WHERE id=?", (number,)).fetchone()
    if not row:
        raise ValueError("Unknown IA stage.")
    result = _summary(db, *row)
    sql = """SELECT p.id,p.body,
             (SELECT min(digest) FROM point_sources WHERE point=p.id),
             (SELECT count(*) FROM point_sources WHERE point=p.id)
             FROM journal_points p WHERE p.stage=? AND p.id<? ORDER BY p.id DESC LIMIT ?"""
    rows = db.execute(sql, (number, before or 2**63-1, _PAGE+1)).fetchall()
    result["beforePoint"] = rows[_PAGE-1][0] if len(rows) > _PAGE else None
    result["points"] = [dict(json.loads(body), id=i, sourceSHA256=source, copies=count)
                        for i, body, source, count in reversed(rows[:_PAGE])]
    result["sharedMarkers"] = list(_shared_markers(db, result))
    return result
