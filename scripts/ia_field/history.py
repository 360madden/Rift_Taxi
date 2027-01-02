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
from pathlib import Path

from rift_taxi.ability_facing import IA_FACING_BUILD
from rift_taxi.ia import runs
from rift_taxi.ia.catalog import Catalog, Note, Origin
from rift_taxi.ia.discovery import Stage
from rift_taxi.ia.link import Source
from rift_taxi.ia.journal import MAX_BYTES
from rift_taxi.ia.survey import load_survey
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
