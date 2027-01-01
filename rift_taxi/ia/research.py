"""Offline IA development history for 'ia research'.

Read or transactionally extend a private SQLite archive next to ia-runs.
No command here opens RIFT, installs anything, records input, executes Lua
or changes original receipts. Keep the archive out of ordinary gameplay
and out of the live scanner. A join is supporting evidence, never a grant
to act or a substitute for the independent replay in audit.py.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from . import installation, journal, locations, runs, study

_APPLICATION = 0x49415231  # IAR1, distinct from the discovery catalog.
_VERSION = 1
_TABLES = (
    "CREATE TABLE snapshots (digest TEXT PRIMARY KEY)",
    """CREATE TABLE events (
        id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, scope TEXT NOT NULL,
        tick INTEGER NOT NULL, session TEXT, quest TEXT NOT NULL, zone TEXT NOT NULL, utc REAL,
        body TEXT NOT NULL)""",
    "CREATE INDEX by_event ON events(scope, tick)",
    """CREATE TABLE descriptions (
        token TEXT PRIMARY KEY, scope TEXT NOT NULL, stage INTEGER NOT NULL, body TEXT NOT NULL)""",
    "CREATE INDEX by_stage ON descriptions(scope, stage)",
    """CREATE TABLE attempts (
        id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, digest TEXT NOT NULL, scope TEXT NOT NULL,
        session TEXT NOT NULL, tick INTEGER, span INTEGER, utc REAL, review TEXT NOT NULL, reason TEXT NOT NULL,
        body TEXT NOT NULL, trace TEXT NOT NULL)""",
    "CREATE INDEX by_attempt ON attempts(scope, tick)",
)
# Use the client's modular clock only inside the short completion interval.
# If both wall clocks are known also require the same possible run window.
# Even a valid time residue can recur after a reload or 46.6 hours.
# Suppress *both* directions of any ambiguous match, including ones that
# become ambiguous only when another snapshot arrives later.
_LINKS = """
WITH candidates AS (
    SELECT a.id AS run, e.id AS event,
           count(*) OVER (PARTITION BY a.id) AS runs,
           count(*) OVER (PARTITION BY e.id) AS events
    FROM attempts a JOIN events e ON e.scope=a.scope
    WHERE a.tick IS NOT NULL AND (a.tick-e.tick+16777216)%16777216 <= a.span
    AND (e.session IS NULL OR e.session=a.session)
    AND (a.utc IS NULL OR e.utc IS NULL OR e.utc BETWEEN a.utc-5 AND a.utc+720)
)
SELECT run, event FROM candidates WHERE runs=1 AND events=1
"""


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _require(ok, message="Conflicting IA history. Check the original receipts."):
    if not ok:
        raise ValueError(message)


@contextmanager
def _archive(path: Path, write: bool):
    """Hold one all-or-nothing transaction. Do not create a file for queries.

    Open an existing database only after checking the path and application
    identity. New private files use exclusive creation. A failed first
    transaction leaves no partially imported baseline.
    """
    if write:
        path.parent.mkdir(exist_ok=True, parents=True)
    if path.parent.exists():
        _require(runs._plain(path.parent, folder=True), "Unsafe IA archive directory.")
    created, memory = False, False
    try:
        _require(runs._plain(path) and path.stat().st_nlink == 1, "Unsafe IA archive.")
    except FileNotFoundError:
        if write:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            created = True
        else:
            memory = True
    db = None
    try:
        uri = ":memory:" if memory else path.absolute().as_uri()+("?mode=rw" if write else "?mode=ro")
        db = sqlite3.connect(uri, uri=True, isolation_level=None)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if created or memory:
            for statement in _TABLES:
                db.execute(statement)
            db.execute(f"PRAGMA application_id={_APPLICATION}")
            db.execute(f"PRAGMA user_version={_VERSION}")
        else:
            expected = (db.execute("PRAGMA application_id").fetchone()[0],
                        db.execute("PRAGMA user_version").fetchone()[0])
            _require(expected == (_APPLICATION, _VERSION), "Unexpected IA archive or version.")
        yield db
        db.commit()
        created = False
    finally:
        if db:
            db.close()
        if created and path.exists() and path.stat().st_size == 0:
            path.unlink()


def _merge(old, new):
    """Fill gaps from older complete snapshots. Never change a measured fact."""
    if old is None:
        return new
    if isinstance(old, dict) and isinstance(new, dict):
        # A saved completion can predate its delayed bar reading. Preserve
        # older evidence and add optional keys from the validated projection.
        return {k: _merge(old.get(k), new.get(k)) for k in old.keys() | new.keys()}
    _require(new is None or old == new)
    return old


def _has_surveys(db):
    """The additive table is absent from older version 1 archives."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='surveys'").fetchone()


def _survey(db, doc, digest, check):
    """Backfill known sources as well as new ones in the journal transaction.

    A snapshot digest identifies a save. The internal token groups identical
    books from the same owner across saves. Neither identifies a unique run.
    Compare the entire projection on replay. Do not rewrite a baseline after
    a parser change or leave a half-created table on a failed first import.
    """
    if "discovery" not in doc:
        if _has_surveys(db):
            _require(not db.execute("SELECT 1 FROM surveys WHERE digest=?", (digest,)).fetchone(),
                     "Unexpected survey linked to a journal. Original evidence preserved.")
        return
    from . import survey_record
    token, brief, detail = survey_record.extract(doc, digest)
    values = token, _json(brief), _json(detail)
    if not _has_surveys(db):
        _require(not check, "Survey missing. Reimport the original journal to index its survey.")
        db.execute("""CREATE TABLE surveys (
            id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, token TEXT NOT NULL,
            body TEXT NOT NULL, detail TEXT NOT NULL)""")
        db.execute("CREATE INDEX by_survey ON surveys(token)")
    old = db.execute("SELECT token,body,detail FROM surveys WHERE digest=?", (digest,)).fetchone()
    if old or check:
        _require(old == values, "Survey missing or changed. Original evidence preserved.")
    else:
        db.execute("INSERT INTO surveys(digest,token,body,detail) VALUES(?,?,?,?)", (digest, *values))


def _journal(db, file, check):
    """Read at most one bounded inert snapshot. No player fields enter SQLite."""
    _require(runs._plain(file), "Expected a regular character journal.")
    with file.open("rb") as stream:
        payload = stream.read(journal.MAX_BYTES+1)
    digest = hashlib.sha256(payload).hexdigest()
    known = db.execute("SELECT 1 FROM snapshots WHERE digest=?", (digest,)).fetchone()
    if check:
        _require(known, "Journal source missing or changed. Original baseline preserved.")
    elif not known:
        db.execute("INSERT INTO snapshots VALUES(?)", (digest,))
    doc = journal.literal(payload)
    events, descriptions = journal.evidence_from_document(doc)
    _survey(db, doc, digest, check)
    locations.index(db, doc, digest, check)
    if known and not check:
        return
    for key, scope, tick, session, item in events:
        old = db.execute("SELECT body FROM events WHERE token=?", (key,)).fetchone()
        if old:
            richer = _json(_merge(json.loads(old[0]), item))
            if richer != old[0]:
                _require(not check)
                db.execute("UPDATE events SET body=? WHERE token=?", (richer, key))
        else:
            _require(not check)
            db.execute("""INSERT INTO events(token,scope,tick,session,quest,zone,utc,body)
                          VALUES(?,?,?,?,?,?,?,?)""",
                       (key, scope, tick, session, item["quest"], item["zone"], item["serverTime"], _json(item)))
    for scope, tag, quest, zone, name, label, total, marker in descriptions:
        body = _json(dict(quest=quest, zone=zone, name=name, label=label, total=total, marker=marker))
        key = journal.identity(scope, tag, body)
        if check:
            _require(db.execute("SELECT 1 FROM descriptions WHERE token=? AND body=?",
                                (key, body)).fetchone())
        else:
            db.execute("INSERT OR IGNORE INTO descriptions VALUES(?,?,?,?)", (key, scope, tag, body))


def _attempt(db, folder, check):
    """Preserve the initial replay as the baseline across policy revisions.

    A routine sync compares the source digest without replaying old cases.
    Explicit --check always runs current code and compares the entire case,
    including locations, action order, counter changes and replay verdict.
    """
    token, digest = study.fingerprint_files(folder)
    old = db.execute("SELECT id,digest FROM attempts WHERE token=?", (token,)).fetchone()
    if old:
        _require(old[1] == digest, "IA source changed since import. Original baseline preserved.")
        if not check:
            return old[0]
    else:
        _require(not check, "IA case missing from the archive.")
    key, proof, scope, session, tick, span, data = study.extract(folder)
    _require((key, proof) == (token, digest))
    trace = {k: data.pop(k) for k in ("locations", "actions", "progress", "hitChanges")}
    values = (token, digest, scope, session, tick, span, data["utc"], data["review"], data["reason"],
              _json(data), _json(trace))
    columns = "token,digest,scope,session,tick,span,utc,review,reason,body,trace"
    if check:
        baseline = db.execute(f"SELECT {columns} FROM attempts WHERE id=?", (old[0],)).fetchone()
        if baseline != values:
            # Report changed sections, never private values. Only the
            # built-in verdict labels can be shown with an old/new pair.
            prior, path_data = json.loads(baseline[-2]), json.loads(baseline[-1])
            changed = [k for k in data if prior.get(k) != data[k]]
            changed.extend(k for k in trace if path_data.get(k) != trace[k])
            known = ("matched_trip", "matched_steps", "stopped", "transfer_only", "event_only", "replayed")
            before = baseline[7]
            status = f" from {before} to {data['review']}" if before in known and before != data["review"] else ""
            fields = ", ".join(changed) or "join metadata"
            raise ValueError(f"IA case {old[0]} changed{status} on replay ({fields}). Original baseline preserved.")
        return old[0]
    return db.execute(f"INSERT INTO attempts({columns}) VALUES(?,?,?,?,?,?,?,?,?,?,?)", values).lastrowid


def _description(db, scope, stage):
    """Match variant, stage, count and known area, never just a title.

    The grid rounds coordinates to 1/64. A half-step is the largest
    possible difference from a known marker component. Missing marker Y
    remains unknown. Ambiguous names or variants stay unlabelled.
    """
    choices = set()
    records = db.execute("SELECT body FROM descriptions WHERE scope=? AND stage=?", (scope, stage["tag"]))
    observed = stage.get("firstMarker")
    for raw, in records:
        desc = json.loads(raw)
        marker = desc["marker"]
        if stage["total"] != desc["total"]:
            continue
        if observed and marker:
            if any(a is not None and b is not None and abs(a-b) > 1/128+1e-7
                   for a, b in zip(marker, observed["xyz"])):
                continue
            if marker[3] is not None and min(255, int(marker[3])) != observed["radius"]:
                continue
        choices.add((desc["quest"], desc["zone"], desc["name"], desc["label"]))
    return choices.pop() if len(choices) == 1 else None


def _case(db, row, links):
    id_, scope, summary, details = row
    item = json.loads(summary)
    if details:
        item.update(json.loads(details))
    event = links.get(id_)
    item.update(id=id_, journalEvent=event, quest=None, zone=None, name=None)
    if event is not None:
        saved = json.loads(db.execute("SELECT body FROM events WHERE id=?", (event,)).fetchone()[0])
        item.update(quest=saved["quest"], zone=saved["zone"], name=saved["name"])
    names = set()
    for stage in item["stages"]:
        desc = _description(db, scope, stage)
        if desc and (not item["quest"] or (item["quest"], item["zone"]) == desc[:2]):
            stage["label"] = desc[-1]
            names.add(desc[:3])
    if len(names) == 1 and not event:
        item["quest"], item["zone"], item["name"] = names.pop()
    return item


def _surveys(db, result, page, selected):
    """Page by local snapshot number. Show how many share the same book."""
    result["surveys"] = []
    totals = result["totals"]
    totals.update(surveyRecords=0, surveySnapshots=0)
    if not _has_surveys(db):
        _require(selected is None, "Unknown IA survey.")
        return
    counts = db.execute("SELECT count(DISTINCT token),count(*) FROM surveys").fetchone()
    totals.update(surveyRecords=counts[0], surveySnapshots=counts[1])
    # Resolve the first saved number rather than publishing a hash that
    # could be used to correlate owner information between archives.
    columns = """s.id, (SELECT min(id) FROM surveys WHERE token=s.token),
                 (SELECT count(*) FROM surveys WHERE token=s.token)"""
    sql = f"SELECT {columns},s.body FROM surveys s ORDER BY s.id DESC LIMIT ? OFFSET ?"
    for number, study, copies, raw in db.execute(sql, page):
        result["surveys"].append(dict(json.loads(raw), id=number, study=study, copies=copies))
    if selected is not None:
        sql = f"SELECT {columns},s.digest,s.detail FROM surveys s WHERE s.id=?"
        row = db.execute(sql, (selected,)).fetchone()
        _require(row, "Unknown IA survey.")
        number, study, copies, digest, raw = row
        result["survey"] = dict(json.loads(raw), id=number, study=study, copies=copies, sourceSHA256=digest)


def _report(db, args):
    """Page summaries by stable local ID. Client frame time cannot sort visits."""
    links = dict(db.execute(_LINKS))
    by_event = {v:k for k,v in links.items()}
    reviews = dict(db.execute("SELECT review,count(*) FROM attempts GROUP BY review"))
    journals = db.execute("SELECT count(*) FROM events").fetchone()[0]
    variants = db.execute("SELECT count(*) FROM (SELECT DISTINCT quest,zone FROM events)").fetchone()[0]
    totals = dict(journalEvents=journals, variants=variants, attempts=sum(reviews.values()),
                  linkedEvents=len(links), matchedTrips=reviews.get("matched_trip", 0), byReview=reviews)
    page = args.limit, args.offset
    recent = db.execute("SELECT id,scope,body,NULL FROM attempts ORDER BY id DESC LIMIT ? OFFSET ?", page)
    result = dict(totals=totals, runs=[_case(db, row, links) for row in recent], events=[])
    for i, raw in db.execute("SELECT id,body FROM events ORDER BY id DESC LIMIT ? OFFSET ?", page):
        result["events"].append(dict(json.loads(raw), id=i, attempt=by_event.get(i)))
    _surveys(db, result, page, args.survey)
    result["stages"] = locations.page(db, totals, page)
    if args.stage is not None:
        result["stage"] = locations.detail(db, args.stage, args.before_point)
    if args.case is not None:
        row = db.execute("SELECT id,scope,body,trace FROM attempts WHERE id=?", (args.case,)).fetchone()
        _require(row, "Unknown IA case.")
        result["case"] = _case(db, row, links)
    return result


def _managed():
    """Only completed, named launcher receipts. Never inspect an active trial."""
    for path in runs.recent():
        if (path/"exit.json").exists() and (path/"launch.json").exists() and (
                (path/"trial/result.json").exists() or (path/"travel/result.json").exists()):
            yield path


def _export(db, data, path):
    """Include direct links across page boundaries, never unbounded history."""
    from .report import write
    events = {row["id"]: row for row in data["events"]}
    cases = {row["id"]: row for row in data["runs"]}
    selected = data.get("case", {}).get("id")
    if selected:
        cases[selected] = data["case"]
    links = dict(db.execute(_LINKS))
    for item in events.values():
        linked = item["attempt"]
        if linked and linked not in cases:
            row = db.execute("SELECT id,scope,body,NULL FROM attempts WHERE id=?", (linked,)).fetchone()
            cases[linked] = _case(db, row, links)
    # Fetch the full route only for a requested export. Read lengths
    # first so many dense attempts cannot exhaust a machine's memory.
    remaining = 24*1024*1024
    traces = []
    for case in cases.values():
        id_ = case["id"]
        eid = case["journalEvent"]
        if eid and eid not in events:
            raw = db.execute("SELECT body FROM events WHERE id=?", (eid,)).fetchone()[0]
            events[eid] = dict(json.loads(raw), id=eid, attempt=id_)
        size, = db.execute("SELECT length(CAST(trace AS BLOB)) FROM attempts WHERE id=?", (id_,)).fetchone()
        remaining -= size
        _require(remaining >= 0, "Report too large. Select a smaller page with --limit and --offset.")
        raw = db.execute("SELECT trace FROM attempts WHERE id=?", (id_,)).fetchone()[0]
        traces.append(dict(case, **json.loads(raw)))
    # Include an explicitly selected survey once even outside the page.
    # Its detailed points compete for the same byte budget as route traces.
    sources = {row["id"]: row for row in data["surveys"]}
    chosen = data.get("survey", {}).get("id")
    if chosen:
        sources[chosen] = data["survey"]
    surveys = []
    for number, row in sources.items():
        size, = db.execute("SELECT length(CAST(detail AS BLOB)) FROM surveys WHERE id=?", (number,)).fetchone()
        remaining -= size
        _require(remaining >= 0, "Report too large. Select a smaller page with --limit and --offset.")
        digest, raw = db.execute("SELECT digest,detail FROM surveys WHERE id=?", (number,)).fetchone()
        surveys.append(dict(json.loads(raw), id=number, study=row["study"], copies=row["copies"],
                            sourceSHA256=digest))
    # Each stage has its own 192-record limit. Charge each page at
    # serialization time before retaining a second stage in memory.
    stages = []
    selected_stage = data.get("stage", {}).get("id")
    ids = dict.fromkeys(row["id"] for row in data["stages"])
    if selected_stage:
        ids[selected_stage] = None
    for number in ids:
        stage = data["stage"] if selected_stage == number else locations.detail(db, number)
        stage = locations.for_export(db, stage, surveys)
        remaining -= len(_json(stage))
        _require(remaining >= 0, "Report too large. Select a smaller page with --limit and --offset.")
        stages.append(stage)
    size = write(path, dict(totals=data["totals"], selected=selected, runs=traces, events=list(events.values()),
                            selectedSurvey=chosen, surveys=surveys, selectedStage=selected_stage, stages=stages))
    return dict(attempts=len(traces), journalEvents=len(events), surveys=len(surveys), stages=len(stages), bytes=size)


def _show(data, term):
    totals = data["totals"]
    term.line(f"IA research   {totals['attempts']} attempts   {totals['journalEvents']} journal events   "
              f"{totals['linkedEvents']} linked   {totals['matchedTrips']} complete trip replays")
    if totals["stages"]:
        term.line(f"{totals['journalSamples']} journal position samples in {totals['stages']} stages")
    if totals["surveySnapshots"]:
        term.line(f"{totals['surveyRecords']} distinct survey records in {totals['surveySnapshots']} saves")
    if "checked" in data:
        term.line(f"Compared {data['checked']} original attempts with the baseline.")
    if "report" in data:
        term.line("Saved a private offline report. Keep its coordinates local.")
    if "stage" in data:
        item = data["stage"]
        term.line(f"Stage {item['id']}   {item['name']}   {item['label']}   {item['zone']}")
        term.line(f"{item['samples']} samples across {item['sources']} journal saves")
        if any(point["marker"] for point in item["points"]):
            term.line("The recorded zone is the observer zone. Marker zones are unverified.")
        for shared in item["sharedMarkers"]:
            term.line(f"Marker {shared['marker']} also appeared in observer zone {shared['otherZone']} "
                      f"on stage #{shared['otherStage']} at point #{shared['otherPoint']} in the same save.")
        for point in item["points"]:
            role = point["role"] or "no target role"
            term.line(f"#{point['id']}   observer XYZ {point['feet']}   {role}   {point['name'] or ''}   "
                      f"objective hits {point['objectiveHits'] if point['objectiveHits'] is not None else '?'}")
            if advice := point.get("map"):
                term.line(f"Area {advice['choice']}/{advice['count']}   edge {advice['edge']:.1f} m   "
                          f"ground {advice['ground']}   marker {advice['marker']}")
                if lead := advice["lead"]:
                    term.line(f"Historical {lead['source']}   XYZ {lead['xyz']}")
                elif advice["reference"]:
                    term.line("Historical reports in this area")
                if hit := advice["sighting"]:
                    term.line(f"Distant sighting   {hit['name']}   XYZ {hit['xyz']}   "
                              f"area {hit['area']}   {hit['distance']:.1f} m")
        if item["beforePoint"]:
            term.line(f"Older samples with --stage {item['id']} --before-point {item['beforePoint']}")
    elif "survey" in data:
        item = data["survey"]
        term.line(f"Survey save {item['id']}   record {item['study']}   {item['stop'] or 'legacy'}   "
                  f"{item['cost'].get('elapsed', '?')} s")
        if item.get("addonVersion"):
            term.line(f"Survey add-on {item['addonVersion']}")
        for stage in item["stages"]:
            context = stage["context"]
            name = stage.get("questName") or (context["name"] if context else stage["quest"])
            term.line(f"{name}   {stage['label']}   {stage['search']}")
            term.line(f"{stage['sweeps']} sweeps   {stage['rows']} rows   {stage.get('named', '?')} zoned names")
            if retry := stage.get("zoneRetry"):
                term.line(f"Zone refreshes   {retry['confirmed']} confirmed of {retry['queued']} queued")
            if objects := stage.get("prop") or stage.get("harvest"):
                kind = "Prop" if "prop" in stage else "Harvest"
                term.line(f"{kind}   {objects['zoned']} zoned of {objects['hints']} clues   "
                          f"{objects['hover']} extra IDs from {objects['checks']} hover checks")
                if "bound" in objects:
                    missing = objects["checks"] - objects["bound"] - objects["lookupErrors"]
                    term.line(f"Mouseover   bound {objects['bound']}   listed {objects['listed']}   "
                              f"no ID {missing}   errors {objects['lookupErrors']}")
                for clue in objects["examples"]:
                    status = "zone matched" if clue["zoneKnown"] else "zone unknown"
                    term.line(f"{kind} clue   {clue['name']}   {status}   XYZ {clue['xyz']}")
            # Keep issuance order. A stopped cursor can have zero visits
            # without ever having observed the end of an empty table.
            if "roster" not in stage:
                term.line("Roster counts unavailable in this save.")
            elif not stage["roster"]:
                term.line("No list attempts in this scene.")
            else:
                for i, row in enumerate(stage["roster"], 1):
                    description = row.get("shape", row["state"])
                    if row["state"] == "partial":
                        n = sum(row[k] for k in ("player", "strings", "numeric", "other"))
                        description = f"partial   {n} visited"
                    term.line(f"List {i}   {row['kind']}   {description}")
                if stage["rosterLimited"]:
                    term.line("Only the first 12 list attempts were retained.")
            if observer := stage.get("observer"):
                for label in ("first", "last"):
                    if point := observer[label]:
                        term.line(f"{label.title()} observer XYZ {point['xyz']}   {point['elapsedMs']} ms   "
                                  f"age {point['ageMs']} ms   {point['place'] or ''}")
                if stage["areasLimited"]:
                    term.line("The entry marker set is incomplete.")
                for index, area in enumerate(stage["entryAreas"], 1):
                    term.line(f"Entry area {index} XYZ {area[:3]}   radius {area[3]}")
            if context:
                term.line(f"Saved observer XYZ {context['observer']['xyz']}   {len(context['history'])} earlier samples")
                for index, area in enumerate(context["areas"], 1):
                    term.line(f"Area {index} XYZ {area[:3]}   radius {area[3]}")
            elif stage["marker"]:
                term.line(f"Survey area XYZ {stage['marker'][:3]}   radius {stage['marker'][3]}")
        term.line("Saved context may be later than the observation. Use --json for diagnostic samples.")
    elif "case" in data:
        item = data["case"]
        term.line(f"Case {item['id']}   {item['name'] or 'Unknown IA'}   {item['review']}   {item['reason']}")
        term.line(f"{item['frames']} frames   {len(item['actions'])} released actions   "
                  f"{len(item['locations'])} location records")
        if item["observed"]:
            observed = item["observed"]
            hits, direct = (observed[k] if observed.get(k) is not None else "?"
                            for k in ("playerHits", "objectiveHits"))
            term.line(f"{hits} player hits   {direct} objective hits")
        for stage in item["stages"]:
            count = (f"{stage['done']} to {stage['last']} of {stage['total']}"
                     if None not in (stage["done"], stage["last"], stage["total"]) else "count unknown")
            term.line(f"Stage {stage['index']}   {stage.get('label', 'Unlabelled')}   {count}")
            if (marker := stage.get("firstMarker")):
                xyz = " / ".join("?" if value is None else str(value) for value in marker["xyz"])
                term.line(f"Area XYZ {xyz}   radius {marker['radius']}   XZ distance {marker['horizontal']}")
        for place in item["locations"]:
            if place["role"] in ("departure", "landing", "admission", "finish", "stop", "verified_use"):
                term.line(f"{place['role']}   zone {place['zoneTag']}   XYZ {place['xyz']}")
        term.line("Use --json for the full private route, objective areas, progress and action details.")
    else:
        for item in data["runs"]:
            term.line(f"#{item['id']}   {item['name'] or 'Unknown IA'}   {item['review']}   {item['reason']}")
        for event in data["events"]:
            # A group completion can coexist with a denial of personal
            # credit, and a noncombat contribution can have no damage.
            direct, hits = event["objectiveHits"], event["hits"]
            if not hits:
                observed = "no hits recorded"
            elif direct is None:
                observed = f"{hits} hits, hit type unknown"
            elif direct:
                observed = f"objective hits {direct} of {hits}"
            else:
                observed = f"{hits} hits without an objective match"
            term.line(f"Group event {event['id']}   {event['name']}   {event['observedSeconds']} s   {observed}")
        for row in data["surveys"]:
            names = ", ".join(s["name"] or s["quest"] for s in row["stages"]) or "No stages"
            term.line(f"Survey {row['id']}   {names}   {row['stop'] or 'legacy'}   {row['elapsed']} s")
        if data["surveys"]:
            term.line("Use --survey ID for saved locations and search evidence.")
        for row in data["stages"]:
            term.line(f"Stage {row['id']}   {row['name']}   {row['label']}   {row['samples']} samples")
        if data["stages"]:
            term.line("Use --stage ID for observed locations. Samples can overlap surveys or events.")
        term.line("Newest imports first. Group events and hits cannot prove personal credit.")
        term.line("Use --case ID for a route or --sync to index finished launcher receipts.")


def review(args, term):
    """CLI entry point. All inputs stay private, including parser failures."""
    _require(1 <= args.limit <= 128 and 0 <= args.offset < 2**63
             and all(v is None or 0 < v < 2**63 for v in (args.case, args.survey, args.stage, args.before_point))
             and (args.before_point is None or args.stage is not None),
             "Invalid IA page or selection. Use --before-point only with --stage.")
    _require(not args.check or args.folder or args.sync or args.journal,
             "Choose --folder, --journal or --sync to check original evidence.")
    try:
        path = installation.run_directory().parent/"ia-research.sqlite3"
        folders = list(args.folder)
        if args.sync:
            folders.extend(reversed(list(_managed())))
        write = bool(folders or args.journal) and not args.check
        with _archive(path, write) as db:
            for file in args.journal:
                _journal(db, file, args.check)
            ids = {_attempt(db, folder, args.check) for folder in folders}
            data = _report(db, args)
            if args.check:
                data.update(checked=len(ids), checkedJournals=len(args.journal))
            if args.report:
                data["report"] = _export(db, data, args.report)
    except (OSError, sqlite3.Error, TypeError, AttributeError, KeyError, IndexError,
            ArithmeticError, RecursionError) as exc:
        raise ValueError("Could not read the private IA evidence. Check the receipts and archive.") from exc
    if not args.json:
        _show(data, term)
    return data
