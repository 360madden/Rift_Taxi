"""Bounded, private IA history for offline discovery experiments.

No game access, automatic installation or link to Pilot. The caller selects
a local file, a reviewed source and the exact stage. Only audit replay can
write the interaction partition. Nothing in any partition is permission to
target, navigate or act. A source digest identifies bytes, not authenticity.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3

from . import navigation
from .discovery import Stage
from .link import Point

Place = tuple[float, float | None, float]
Area = tuple[float, float | None, float, float]
_KINDS = ("sighting", "interaction", "rejected", "failure")
_ROLES = ("objective", "attacker", "assist", "giver", "receiver", "marker", "unknown")
_CONFIDENCE = {"replay": "step-correlated", "journal": "frame-matched",
               "survey": "observed", "map": "reference"}
# The ID protects other databases from accidental use. Both limits apply
# independently to each partition so e.g. rejections never evict uses.
_FILE_ID = 0x49414431
_SCHEMA = """
CREATE TABLE history (
    id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL, stage TEXT NOT NULL, build TEXT NOT NULL,
    area TEXT NOT NULL, role TEXT NOT NULL, floor TEXT, template TEXT,
    reason TEXT, payload TEXT NOT NULL
);
CREATE INDEX stage_history ON history(kind,stage,id);
CREATE INDEX by_template ON history(template,stage,build,floor);
CREATE INDEX by_location ON history(stage,build,area,role,floor,kind);
CREATE INDEX by_kind ON history(kind,id);
"""


def _text(s, limit=128):
    return isinstance(s, str) and len(s) <= limit and s.isprintable() and bool(s.strip())


def _coords(p, area=False, unknown=True):
    """XZ always present. Never turn missing Y into sea level."""
    if not isinstance(p, tuple) or len(p) != (4 if area else 3):
        raise ValueError("invalid position")
    for i, value in enumerate(p):
        if i == 1 and unknown and value is None:
            continue
        if type(value) not in (float, int) or not -1e6 <= value <= 1e6 or i == 3 and value < 0:
            raise ValueError("invalid position")
    return tuple(None if v is None else float(v) if v else 0. for v in p)


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class Origin:
    source: str
    build: str
    sha256: str
    terms: str

    def __post_init__(self):
        if (self.source not in _CONFIDENCE or not _text(self.build, 64)
                or not isinstance(self.sha256, str) or not re.fullmatch("[0-9a-f]{64}", self.sha256)
                or not _text(self.terms, 256)):
            raise ValueError("invalid provenance")

    @property
    def confidence(self):
        return _CONFIDENCE[self.source]


@dataclass(frozen=True)
class Note:
    stage: Stage
    origin: Origin
    role: str
    point: Place | None
    name: str
    area: Area | None = None
    floor: str | None = None
    template: str | None = None

    def __post_init__(self):
        if (not isinstance(self.stage, Stage) or not isinstance(self.origin, Origin)
                or self.role not in _ROLES or self.name != "" and not _text(self.name, 256)
                or self.floor is not None and not _text(self.floor, 64)
                or self.template is not None and (not isinstance(self.template, str)
                    or not re.fullmatch(r"(?:t[0-9a-fA-F]{16}|npc:[0-9a-fA-F]{8})", self.template))):
            raise ValueError("invalid observation")
        if self.point is not None:
            object.__setattr__(self, "point", _coords(self.point))
        if self.area is not None:
            object.__setattr__(self, "area", _coords(self.area, area=True))

    @classmethod
    def read(cls, payload):
        data = json.loads(payload)
        data["stage"], data["origin"] = Stage(**data["stage"]), Origin(**data["origin"])
        for key in ("point", "area"):
            if data[key] is not None:
                data[key] = tuple(data[key])
        return cls(**data)


@dataclass(frozen=True)
class Hint:
    note: Note
    horizontal: float
    spatial: float | None
    limit: str


def map_sites(path: Path) -> list[Note]:
    """Read positive, fully typed sites without creating or migrating a catalog.

    Check the stored payload against its index and digest. This protects
    against mismatched records, not fabricated history. Only use a local
    catalog built from reviewed journals and replay receipts.
    """
    query = """SELECT kind,digest,stage,area,payload FROM history
               WHERE kind IN ('sighting','interaction') AND role='objective'
               AND build='1185' AND reason IS NULL ORDER BY id LIMIT 16385"""
    sites = []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
            if (db.execute("PRAGMA application_id").fetchone() != (_FILE_ID,)
                    or db.execute("PRAGMA user_version").fetchone() != (1,)):
                raise ValueError("Unknown IA catalog.")
            for kind, digest, stage, area, payload in db.execute(query):
                note = Note.read(payload)
                if (len(sites) >= 16384 or note.role != "objective" or not note.point
                        or note.origin.build != "1185" or _json(asdict(note.stage)) != stage
                        or _json(note.area) != area or _json(asdict(note)) != payload
                        or (note.origin.source == "replay") != (kind == "interaction")
                        or hashlib.sha256(_json((kind, None, payload)).encode()).hexdigest() != digest):
                    raise ValueError("Inconsistent IA history.")
                sites.append(note)
    except (sqlite3.Error, TypeError, KeyError) as error:
        raise ValueError("Cannot read private IA catalog.") from error
    return sites


class Catalog:
    """One explicit local transaction. Reimporting identical evidence is a no-op.

    Keep the stage as a canonical full tuple including zone, variant and the
    typed slot. Every query visits at most two bounded partitions for this
    stage. A new catalog has no floor, task, template or NPC assumptions.
    """

    def __init__(self, path: Path, *, per_stage=128, capacity=4096):
        if not (type(per_stage) is int and type(capacity) is int and
                1 <= per_stage <= min(256, capacity) and capacity <= 8192):
            raise ValueError("invalid catalog limit")
        self._stage_limit, self._limit = per_stage, capacity
        self.forget_stage()
        new = not path.exists()
        # Reserve new files exclusively. Never initialize an unrelated
        # existing database, even one with no database tables.
        if new:
            path.touch(exist_ok=False)
        self._db = db = sqlite3.connect(path, timeout=1)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            if new:
                db.executescript(_SCHEMA + f"PRAGMA application_id={_FILE_ID}; PRAGMA user_version=1;")
            if (db.execute("PRAGMA application_id").fetchone() != (_FILE_ID,) or
                    db.execute("PRAGMA user_version").fetchone() != (1,)):
                raise ValueError("unknown IA catalog")
            # Bound disk growth and memory use independently of row quotas.
            db.execute("PRAGMA max_page_count=32768")
            db.execute("PRAGMA cache_size=-1024")
            db.execute("BEGIN")
        except Exception:
            db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.forget_stage()
        try:
            self._db.__exit__(exc_type, exc, tb)
        finally:
            self._db.close()

    def counts(self):
        counts = dict(self._db.execute("SELECT kind,count(*) FROM history GROUP BY kind"))
        return {k: counts.get(k, 0) for k in _KINDS}

    def reasons(self):
        return dict(self._db.execute("SELECT reason,count(*) FROM history "
                                     "WHERE reason IS NOT NULL GROUP BY reason"))

    def forget_stage(self):
        """Drop the one prepared set. Never cache an ID or a travel decision."""
        self._binding, self._places = None, ()

    def _save(self, kind, note, reason=None):
        if (kind == "interaction") != (note.origin.source == "replay"):
            raise ValueError("expected independent replay")
        if kind in ("failure", "rejected"):
            if not _text(reason, 64):
                raise ValueError("missing failure reason")
        elif note.point is None:
            raise ValueError("missing position")
        payload = _json(asdict(note))
        key = hashlib.sha256(_json((kind, reason, payload)).encode()).hexdigest()
        stage = _json(asdict(note.stage))
        inserted = self._db.execute(
            "INSERT INTO history(digest,kind,stage,build,area,role,floor,template,reason,payload)"
            " VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(digest) DO NOTHING",
            (key, kind, stage, note.origin.build, _json(note.area), note.role, note.floor,
             note.template, reason, payload))
        if not inserted.rowcount:
            return
        self.forget_stage()
        for where, args, limit in (("kind=? AND stage=?", (kind, stage), self._stage_limit),
                                   ("kind=?", (kind,), self._limit)):
            # Evict oldest imports. Re-reading a file cannot refresh a row's age.
            self._db.execute(f"DELETE FROM history WHERE id IN (SELECT id FROM history "
                             f"WHERE {where} ORDER BY id DESC LIMIT -1 OFFSET ?)", (*args, limit))

    def sighting(self, note: Note):
        self._save("sighting", note)

    def reject(self, note: Note, reason: str):
        self._save("rejected", note, reason)

    def failure(self, note: Note, reason: str):
        self._save("failure", note, reason)

    def verified(self, stage: Stage, area: Area | None, field: Path, build: str) -> int:
        """Use original logs, both ledgers when traveling and the exact stage.

        Call only after independent full-key and area reconciliation. Never
        accept a supplied verdict, a click alone or a claimed counter delta.
        """
        from . import audit, runs
        from ..ability_facing import IA_FACING_BUILD

        frames = audit.verified_uses(field)
        if not frames:
            return 0
        proof = runs.record(field/"admission.json")
        if (proof["desktop"].get("executable_sha256") != IA_FACING_BUILD or build != "1185"
                or any(not stage.fits(f) for f in frames)):
            raise ValueError("wrong interaction build or stage")
        digest = hashlib.sha256()
        for filename in ("admission.json", "trial/result.json", "trial/events.jsonl",
                         "trial/release.jsonl", "departure.json", "travel/result.json",
                         "travel/release.jsonl"):
            path = field/filename
            if path.exists():
                if not runs._plain(path) or path.stat().st_size > 16*1024*1024:
                    raise ValueError("unsafe replay source")
                with path.open("rb") as data:
                    digest.update(hashlib.file_digest(data, "sha256").digest())
        origin = Origin("replay", build, digest.hexdigest(), "local only")
        for f in frames:
            self._save("interaction", Note(stage, origin, "objective", f.destination, "", area))
        return len(frames)

    def _prepare(self, stage, build, area, role, floor, template):
        """Reuse inert rows only for this exact lookup in the same transaction."""
        binding = (stage, build, area, role, floor, template)
        if self._binding == binding:
            return self._places
        query = ("SELECT payload FROM history WHERE kind IN ('interaction','sighting') "
                 "AND stage=? AND build=? AND area=? AND role=?")
        args = [_json(asdict(stage)), build, _json(area), role]
        for key, value in (("floor", floor), ("template", template)):
            if value is not None:
                query += " AND "+key+"=?"
                args.append(value)
        # The absolute per-stage limit is 256 in each of two partitions.
        # Bound reads as well as writes, even for a malformed local file.
        places = tuple(Note.read(row[0]) for row in self._db.execute(
            query+" ORDER BY id DESC LIMIT 512", args))
        if any(r.stage != stage or r.origin.build != build or r.area != area or r.role != role
               or r.point is None or floor is not None and r.floor != floor
               or template is not None and r.template != template for r in places):
            raise ValueError("inconsistent catalog index")
        self._binding, self._places = binding, places
        return places

    def rank(self, stage: Stage, here: Point, *, build: str, area: Area | None = None,
             role="objective", template=None, floor=None, limit=8) -> list[Hint]:
        """Offline shortlist. Even 'unchecked' has no sight, path or entity proof.

        Supplying a floor or template excludes unknowns. Require exact area
        agreement even for absence. Retain unknown heights as weaker hints.
        An area center is never treated as a possible objective by default.
        Current feet, distances, limits and ordering are recomputed each call.
        """
        if type(limit) is not int or not 1 <= limit <= 32 or role not in _ROLES:
            raise ValueError("invalid shortlist")
        here = _coords(here, unknown=False)
        if area is not None:
            area = _coords(area, area=True)
        order = ("unchecked", "unknown_height", "outside_indicator", "height", "radius")
        ranked = []
        for row in self._prepare(stage, build, area, role, floor, template):
            p = row.point
            horizontal = math.dist(here[::2], p[::2])
            spatial = math.dist(here, p) if p[1] is not None else None
            if horizontal > navigation._RADIUS:
                status = "radius"
            elif spatial is None:
                status = "unknown_height"
            elif abs(here[1]-p[1]) > navigation._HEIGHT:
                status = "height"
            elif (area and 0 < area[3] < 255
                  and math.hypot(area[0]-p[0], area[2]-p[2]) > area[3]):
                # A patrol can leave the circle. Retain that observation
                # for review, but prefer locations inside this indicator.
                status = "outside_indicator"
            else:
                status = "unchecked"
            priority = (order.index(status), tuple(_CONFIDENCE).index(row.origin.source),
                        horizontal if spatial is None else spatial)
            ranked.append((priority, Hint(row, horizontal, spatial, status)))
        # One suggestion per site, even if many journals repeat it. Preserve
        # distinct known templates and floors at identical coordinates.
        sites = {}
        for _, hit in sorted(ranked, key=lambda pair: pair[0]):
            n = hit.note
            sites.setdefault((n.point, n.floor, n.template), hit)
            if len(sites) == limit:
                break
        return list(sites.values())
