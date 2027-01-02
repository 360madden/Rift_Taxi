"""Parse private Taxi journals as inert data for offline analysis only.

The practice importer and IA development archive share one bounded grammar.
Only nested literals and RIFT's fixed shared-table layout are accepted. No Lua interpreter,
game access, file discovery, named player output or network is involved.
Saved clocks and positions are historical observations, never input authority.
"""
from __future__ import annotations

import json
import math
import re

MAX_BYTES = 2_000_000
_MAX_TOKENS = 150_000
_DEPTH = 16
# RIFT sometimes writes one copy of a table shared by several changes.
# Match the whole fixed declaration as a signature. Never run a loop from
# the file, accept arbitrary variables or substitute inside quoted strings.
_SHARED = re.compile(r'local ref = \{\}\nfor k=1,([1-9][0-9]{0,4}) do ref\[k\] = \{\} end\n')
_TOKEN = re.compile(r'\s*("(?:[^"\\\r\n]|\\.)*"|[a-zA-Z_][a-zA-Z0-9_]*|'
                    r'-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?|[{},.=\[\]])')


def _check_shared(root, tables):
    """Bound the expanded document, even for nested or cyclic references.

    Walk every use, as a consumer serializing to JSON would. The depth
    limit also terminates cycles. Count repeated keys and strings so that a
    small input cannot multiply large strings across many otherwise tiny rows.
    """
    remaining, text = _MAX_TOKENS, MAX_BYTES
    unseen = {id(row) for row in tables.values()}

    def visit(item, depth):
        nonlocal remaining, text
        remaining -= 1
        if isinstance(item, str):
            text -= len(item)
        if depth > _DEPTH or remaining < 0 or text < 0:
            raise ValueError("oversized expanded journal")
        if isinstance(item, dict):
            unseen.discard(id(item))
            for key, child in item.items():
                if isinstance(key, str):
                    text -= len(key)
                visit(child, depth+1)

    visit(root, 0)
    if unseen:
        raise ValueError("unused journal reference")


def literal(data: bytes):
    """Decode inert fields and lists. Shared tables retain aliases. Treat as read-only."""
    if len(data) > MAX_BYTES:
        raise ValueError("oversized journal")
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\\\n", "\\n").strip()
    parts = []
    header = _SHARED.match(text)
    pos = header.end() if header else 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or len(parts) >= _MAX_TOKENS:
            raise ValueError("unexpected journal token")
        parts.append(m[1])
        pos = m.end()
    i = 0
    # Allocate only slots actually encountered in the bounded token stream.
    # Forward references can point to a later definition in the same preamble.
    count = int(header[1]) if header else 0
    tables = {}

    def reference():
        """Consume the literal [slot] after ref, never a computed index."""
        nonlocal i
        slot = parts[i+1]
        if (parts[i] != "[" or parts[i+2] != "]" or not re.fullmatch(r"[1-9][0-9]{0,4}", slot)
                or int(slot) > count):
            raise ValueError("invalid journal reference")
        i += 3
        return tables.setdefault(slot, {})

    def bracket_key():
        """Preserve integer versus quoted keys for sparse indicators."""
        nonlocal i
        token = parts[i+1]
        if parts[i+2:i+4] != ["]", "="] or not (
                token.startswith('"') or re.fullmatch(r"-?[0-9]{1,16}", token)):
            raise ValueError("invalid literal table key")
        key = json.loads(token)
        if type(key) is int and abs(key) >= 2**53:
            raise ValueError("invalid numeric table key")
        i += 4
        return key

    def value(depth):
        nonlocal i
        if depth > _DEPTH:
            raise ValueError("too many nested tables")
        token = parts[i]
        i += 1
        if token == "ref" and header:
            return reference()
        if token != "{":
            if token not in ("true", "false") and token[0].isalpha():
                raise ValueError("unexpected name in literal")
            item = json.loads(token)
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError("nonfinite journal number")
            return item
        row, number = {}, 1
        while parts[i] != "}":
            if parts[i] == "[":
                key = bracket_key()
            elif parts[i+1] == "=":
                key = parts[i]
                if not key.isidentifier():
                    raise ValueError("invalid key in table")
                i += 2
            else:
                key, number = number, number+1
            if key in row:
                raise ValueError("duplicate key in table")
            row[key] = value(depth+1)
            if parts[i] == ",":
                i += 1
            elif parts[i] != "}":
                raise ValueError("missing table separator")
        i += 1
        return row

    try:
        # Only flat field initializers precede the single named root.
        # No statements after the root, slot replacements or chained access.
        while header and parts[i] == "ref":
            i += 1
            row = reference()
            if parts[i] == "[":
                key = bracket_key()
            elif parts[i] == "." and parts[i+1].isidentifier() and parts[i+2] == "=":
                key = parts[i+1]
                i += 3
            else:
                raise ValueError("invalid journal reference field")
            if key in row:
                raise ValueError("duplicate key in journal reference")
            row[key] = value(2)
        if parts[i:i+3] != ["RiftTaxiJournal", "=", "{"]:
            raise ValueError("not a Taxi journal")
        i += 2
        result = value(0)
    except IndexError as exc:
        raise ValueError("truncated journal") from exc
    if i != len(parts) or not isinstance(result, dict):
        raise ValueError("expected a single journal table")
    if header:
        if len(tables) != count or not all(tables.values()):
            raise ValueError("incomplete journal references")
        _check_shared(result, tables)
    return result


def _rows(value, maximum):
    """RIFT saves dense lists here. Reject sparse or keyed substitutes."""
    if (not isinstance(value, dict) or len(value) > maximum
            or set(value) != set(range(1, len(value)+1))
            or not all(isinstance(v, dict) for v in value.values())):
        raise ValueError("Invalid journal sequence.")
    return tuple(value[i] for i in range(1, len(value)+1))


def _text(value, bound=256):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > bound:
        raise ValueError("Invalid journal text.")
    return value


def _number(value, minimum=0, maximum=1e12, *, integer=False):
    if (type(value) not in (int, float) or not minimum <= value <= maximum
            or integer and type(value) is not int):
        raise ValueError("Invalid journal measurement.")
    return value


def saved_bar(doc):
    """Read an optional save boundary, never a recovered quest reward.

    A player change, stale frame or mentor level invalidates the endpoint.
    The private frame time has no meaning across client sessions.
    """
    if "saveXP" not in doc:
        return None
    p, u = doc["saveXP"], doc.get("player")
    fields = {"at", "serverTime", "level", "unmentored", "needed", "accumulated"}
    if (type(p) is not dict or p.keys() != fields or type(u) is not dict
            or doc.get("version") != 2 or p["unmentored"] is not True
            or u.get("mentoring") is not None and u["mentoring"] is not False):
        raise ValueError("Invalid XP save boundary.")
    tick = _number(doc.get("at"))
    _number(p["at"], tick, tick+.351)
    level = _number(u.get("level"), 1, 2147483647, integer=True)
    cap = _number(p["needed"], 1, 2147483647, integer=True)
    return dict(level=_number(p["level"], level, level, integer=True), needed=cap,
                accumulated=_number(p["accumulated"], 0, cap, integer=True),
                serverTime=_number(p["serverTime"], 1, 253402300799, integer=True))


def _experience(row, start, end):
    """Accept only the four sparse bar readings from this occurrence.

    The absolute frame clock is private archive evidence, excluded from
    identity and never used to drive the game. RIFT serializes fractional
    times with limited precision. Allow small roundoff at the delayed edge.
    """
    kinds = ("first", "prior", "finish", "follow")
    flags = ("reset", "lateReset", "overlap")
    scalars = ("listed", "pulses")
    if (not isinstance(row, dict) or not row or row.keys()-set(kinds+flags+scalars)
            or ("follow" in row and "finish" not in row)):
        raise ValueError("Invalid IA experience observation.")
    out = {}
    for key in flags:
        if key in row:
            if row[key] is not True or (key != "reset" and "follow" not in row):
                raise ValueError("Invalid IA experience flag.")
            out[key] = True
    for key in scalars:
        if key in row:
            out[key] = _number(row[key], 0, 2147483647, integer=True)
    bounds = ((start, start), (start, end), (end, end), (end+1.499, end+2.501))
    for key, (low, high) in zip(kinds, bounds):
        if key not in row:
            continue
        p = row[key]
        if not isinstance(p, dict) or p.keys() != {"at", "accumulated", "needed"}:
            raise ValueError("Invalid IA experience bar.")
        cap = _number(p["needed"], 1, 2147483647, integer=True)
        out[key] = dict(at=_number(p["at"], low, high), needed=cap,
                        accumulated=_number(p["accumulated"], 0, cap, integer=True))
    return out


def _point(data, *, marker=False):
    """Coordinates are always XYZ. Only marker elevation may be unknown."""
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Invalid journal point.")
    xyz = [None if k=="y" and marker and k not in data else _number(data.get(k), -1e6, 1e6)
           for k in "xyz"]
    if marker:
        xyz.append(_number(data["radius"], 0, 1e6) if "radius" in data else None)
    return xyz


def post_ia_death(doc):
    """Return only the observed sequence from the last incident in a save.

    The last IA can be unfinished. Frame times order these points within
    one UI session only. Never match them to a reward or infer damage.
    """
    record = doc.get("recovery")
    if not isinstance(record, dict) or "afterIA" not in record:
        return None
    if doc.get("version") != 2 or "quest" in record or "slot" in record:
        raise ValueError("Inconsistent death context.")
    end = _number(doc.get("at"))
    recent = record["afterIA"]
    if not isinstance(recent, dict):
        raise ValueError("Invalid prior IA.")
    quest, zone = _keys({"id": recent.get("quest"), "zone": recent.get("zone")})
    fields = {}
    last = 0
    for key in ("afterIA", "returnedHurt", "down", "alive", "home"):
        if key not in record and key in ("returnedHurt", "alive", "home"):
            continue
        row = record.get(key)
        if not isinstance(row, dict) or not re.fullmatch(r"z[0-9a-fA-F]{16}", str(row.get("zone"))):
            raise ValueError("Invalid recovery sample.")
        last = _number(row.get("at"), last, end)
        maximum = _number(row.get("healthMax"), 1)
        health = _number(row.get("health"))
        if ((key == "down") != (health == 0)
                or key == "returnedHurt" and (row["zone"] == zone or health >= maximum)
                or key == "home" and "alive" not in fields):
            raise ValueError("Inconsistent recovery sequence.")
        point = dict(at=last, health=health, healthMax=maximum, zone=row["zone"])
        if any(axis in row for axis in "xyz"):
            point["feet"] = _point(row)
        if "location" in row:
            point["location"] = _text(row["location"], 128)
        fields[key] = point
    if fields["down"]["at"]-fields["afterIA"]["at"] > 30:
        raise ValueError("Death outside the recent IA window.")
    fields["afterIA"]["quest"] = quest
    if "slot" in recent:
        slot = recent["slot"]
        fields["afterIA"]["slot"] = _text(slot, 64) if isinstance(slot, str) else _number(slot, 0, 65534, integer=True)
    return fields


def _stage(row, *, change=False):
    """Extract only bounded factual fields. Never interpret feet as a target."""
    if row is None:
        return None
    if not isinstance(row, dict):
        raise ValueError("Invalid journal endpoint.")
    if change and (row.get("index") is None or not row.get("label")):
        return None
    index = row.get("index")
    if isinstance(index, str):
        index = _text(index, 64)
    else:
        index = _number(index, 0, 65534, integer=True)
    total = _number(row["total"], 0 if change else 1, 65534, integer=True) if "total" in row else None
    done = _number(row["done"], 0, total if total is not None else 65534, integer=True) if "done" in row else None
    if total == 0:
        # No counted step is available. Preserve the stage and location
        # without turning a 0/0 sentinel into proof of a zero start.
        total = done = None
    feet = (row if all(k in row for k in "xyz") else None) if change else row.get("feet")
    out = dict(index=index, label=_text(row.get("label"), 1024), total=total, done=done,
               marker=_point(row.get("marker"), marker=True), feet=_point(feet), unit=None)
    if "unit" in row:
        unit = row["unit"]
        xyz = _point(unit)
        if not xyz or unit.get("role") not in ("attacker", "objective", "assist"):
            raise ValueError("Invalid journal role.")
        out["unit"] = dict(role=unit["role"], xyz=xyz)
    return out


def identity(*values):
    """Join key only. A digest does not authenticate a user or a game."""
    import hashlib
    return hashlib.sha256(json.dumps(values, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _keys(row):
    q, z = row.get("id"), row.get("zone")
    if (not isinstance(q, str) or not re.fullmatch("q[0-9a-fA-F]{16}", q)
            or not isinstance(z, str) or not re.fullmatch("z[0-9a-fA-F]{16}", z)):
        raise ValueError("Missing full quest or zone key.")
    return q, z


def evidence(data: bytes):
    """Return confirmed IAs and independent, unconfirmed objective descriptions.

    Version 1 predates personal quests. Version 2 separates turn-ins and
    marks restored entries as historical. An older snapshot can supply
    missing endpoints only if it contains the actual confirmation with
    matching quest, zone and frame time. Unknown objective damage remains
    unknown. The event's absolute server timestamp is optional.
    """
    return evidence_from_document(literal(data))


def evidence_from_document(doc):
    """Validate the same bounded literal once when also indexing a saved survey."""
    from .discovery import Stage
    from .link import fingerprint
    p, version = doc.get("player"), doc.get("version")
    if type(version) is not int or version not in (1, 2) or not isinstance(p, dict):
        raise ValueError("Unsupported character journal.")
    owner = tuple(_text(p.get(k)) for k in ("id", "name", "shard"))
    actor, character = fingerprint(owner[0]), fingerprint(owner[1]+"@"+owner[2])

    def scope(q, z):
        return identity(character, actor, fingerprint(z), fingerprint(q))

    changes = [c for c in _rows(doc.get("changes", {}), 192)
               if c.get("domain") == "instant" or (version == 1 and "domain" not in c)]
    labels, events = [], []
    for c in changes:
        if not c.get("label") or c.get("index") is None or not c.get("quest"):
            continue
        q, z = _keys(c)
        stage = _stage(c, change=True)
        key = Stage(z, q, stage["index"], stage["label"], stage["total"])
        tag = fingerprint(f"{key.slot}/{key.label}")
        labels.append((scope(q, z), tag, q, z, _text(c["quest"]), key.label, key.total, stage["marker"]))
    for r in _rows(doc.get("completions", {}), 128):
        if r.get("source") != "Event.Quest.Complete" or r.get("domain", "instant") != "instant":
            raise ValueError("Expected an IA completion event.")
        q, z = _keys(r)
        at = _number(r.get("at"))
        start = _number(r.get("started"), 0, at)
        stamp = _number(r["serverTime"], 1, 253402300799) if "serverTime" in r else None
        hits = _number(r.get("hits"), integer=True)
        damage = _number(r.get("damage"))
        entry = dict(quest=q, zone=z, name=_text(r.get("name")), serverTime=stamp,
                     observedSeconds=round(at-start, 4), hits=hits, damage=damage,
                     firstStage=_stage(r.get("firstStage")), lastStage=_stage(r.get("lastStage")),
                     finishFeet=_point(r.get("finishFeet")), addonVersion=None)
        if "addonVersion" in r:
            v = _text(r["addonVersion"], 32)
            if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v):
                raise ValueError("Invalid add-on version.")
            entry["addonVersion"] = v
        if "experience" in r:
            entry["experience"] = _experience(r["experience"], start, at)
        for key, limit in (("objectiveHits", hits), ("objectiveDamage", damage),
                           ("learnedHits", hits), ("learnedDamage", damage)):
            entry[key] = (_number(r[key], 0, limit, integer=key.endswith("Hits"))
                          if key in r else None)
        if r.get("historical", False) is False:
            matching = [c for c in changes if c.get("id") == q and c.get("zone") == z
                        and c.get("kind") == "confirmed" and c.get("at") == at]
            if len(matching) == 1:
                first = [c for c in changes if c.get("id") == q and c.get("zone") == z
                         and c.get("kind") == "observed" and c.get("at") == start]
                if entry["firstStage"] is None and len(first) == 1:
                    entry["firstStage"] = _stage(first[0], change=True)
                if entry["lastStage"] is None:
                    entry["lastStage"] = _stage(matching[0], change=True)
        # The 24-bit clock can wrap. Its residue is useful only for an
        # independent same-owner, same-stage field correlation. Keep it
        # out of the primary key, along with paths and mutable counters.
        epoch = _number(r["linkEpoch"], 0, (1<<24)-1, integer=True) if "linkEpoch" in r else None
        key = identity(*owner, q, z, float(start), float(at), stamp, epoch)
        session = None if epoch is None else identity(epoch)
        events.append((key, scope(q, z), math.floor(at*100) % (1<<24), session, entry))
    return events, labels
