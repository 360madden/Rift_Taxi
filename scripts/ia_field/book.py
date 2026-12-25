"""Optional data-only import of a retained RiftTaxiJournal for offline IA practice.

read_book accepts bounded bytes in the literal subset written by the
add-on. Never load the source as Lua. Keep only non-ambiguous abilities, a
calling, the main resource name and a digest. Targets, IDs of characters,
quests, stored confirmations, paths and account details are not returned.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
import re

MAX_BYTES = 2_000_000
_TOKEN = re.compile(r'\s*("(?:[^"\\\r\n]|\\.)*"|[a-zA-Z_][a-zA-Z0-9_]*|'
                    r'-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?|[{},=])')
_RESOURCES = {"rogue": "energy", "warrior": "power", "mage": "mana",
              "cleric": "mana", "primalist": "energy"}


@dataclass(frozen=True)
class Book:
    calling: str
    resource: str
    sha256: str
    abilities: dict


def _literal(data: bytes):
    """Parse the assignment, including nested sequences. Reject all expressions."""
    if len(data) > MAX_BYTES:
        raise ValueError("oversized journal")
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\\\n", "\\n").strip()
    parts = []
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or len(parts) >= 150_000:
            raise ValueError("unexpected journal token")
        parts.append(m[1])
        pos = m.end()
    if parts[:2] != ["RiftTaxiJournal", "="]:
        raise ValueError("not a Taxi journal")
    i = 2

    def value(depth):
        nonlocal i
        if depth > 16:
            raise ValueError("too many nested tables")
        token = parts[i]
        i += 1
        if token != "{":
            if token not in ("true", "false") and token[0].isalpha():
                raise ValueError("unexpected name in literal")
            item = json.loads(token)
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError("nonfinite journal number")
            return item
        row, number = {}, 1
        while parts[i] != "}":
            if parts[i+1] == "=":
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
        result = value(0)
    except IndexError as exc:
        raise ValueError("truncated journal") from exc
    if i != len(parts) or not isinstance(result, dict):
        raise ValueError("expected a single journal table")
    return result


def _attributes(entry):
    """Transfer inert facts. The simulated client owns targets and cooldown state."""
    for key in ("id", "name", "description"):
        if key in entry:
            if not isinstance(entry[key], str) or not entry[key].strip():
                raise ValueError("invalid ability text")
            yield key, entry[key]
    for key in ("castingTime", "cooldown", "rangeMax", "rangeMin", "costEnergy",
                "costMana", "costPower", "costCharge", "costSpirit", "costPlanarCharge",
                "focusMin", "focusMax"):
        if key in entry:
            # A resource threshold may be signed. A negative cost,
            # distance or timer would instead create model readiness.
            minimum = -1e9 if key.startswith("focus") else 0
            if type(entry[key]) not in (int, float) or not minimum <= entry[key] <= 1e9:
                raise ValueError("invalid numeric ability attribute")
            yield key, entry[key]
    for axis in ("range", "focus"):
        if entry.get(axis+"Min", -math.inf) > entry.get(axis+"Max", math.inf):
            raise ValueError("inverted ability limits")
    for key in ("channeled", "unusable", "stealthRequired", "passive", "autoattack",
                "continuous", "positioned", "ambiguous"):
        if key in entry:
            if not isinstance(entry[key], bool):
                raise ValueError("invalid ability flag")
            yield key, entry[key]


def read_book(data: bytes) -> Book:
    """Only a supported saved format and an unambiguous active book can participate."""
    record = _literal(data)
    player, skills = record.get("player"), record.get("abilities")
    if (record.get("version") != 2 or not isinstance(player, dict)
            or not isinstance(skills, dict) or not isinstance(player.get("calling"), str)
            or player["calling"] not in _RESOURCES):
        raise ValueError("unsupported journal format or calling")
    candidates, counts = {}, Counter()
    for key, entry in skills.items():
        if (not isinstance(entry, dict) or not isinstance(key, str)
                or entry.get("id") != key or "name" not in entry):
            raise ValueError("invalid ability entry")
        facts = dict(_attributes(entry))
        counts[facts["name"].casefold()] += 1
        # The snapshot can omit a passive ability with the same name.
        # Preserve that earlier ambiguity even if only one entry remains.
        # Also count every present name before dropping any duplicate.
        if not facts.pop("ambiguous", False):
            candidates[key] = facts
    result = {key: a for key, a in candidates.items() if counts[a["name"].casefold()] == 1}
    if not result:
        raise ValueError("no unambiguous abilities")
    calling = player["calling"]
    return Book(calling, _RESOURCES[calling], hashlib.sha256(data).hexdigest(), result)
