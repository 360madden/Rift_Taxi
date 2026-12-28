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


def _rows(document, digest):
    """Derive stage and sample tokens from a strict allowlist of facts.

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
        sample = journal.identity(scope, point, (digest, ordinal) if at is None else None)
        yield scope, info, sample, point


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
    rows = list(_rows(doc, digest))
    if not _present(db):
        if not rows:
            return
        if check:
            raise ValueError("Locations missing. Reimport the original journal to index its positions.")
        for sql in _TABLES:
            db.execute(sql)
    expected = set()
    for scope, info, sample, point in rows:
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
    return result
