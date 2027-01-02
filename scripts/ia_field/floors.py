"""Compare recorded IA observer heights with terrain and optional object surfaces.

Private, offline analysis only. No journal execution, installation, navigation,
NPC association or adjustment of recorded XYZ. A close face may be scenery.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

from rift_taxi.contracts import _read_bounded, _strict_json
from rift_taxi.ia import journal, locations, sight as geometry, sight_map
from rift_taxi.ia.link import fingerprint
from scripts.ia_field import arrivals, terrain_study


# An offline sample of object bins. No runtime catalog or terrain cells.
FACES_SHA256 = "4eac65896e2faf2fb6d3770011707f8f55d77ac3509aa8a5e524a956e43f9141"


def nearby(faces, feet):
    """Use the existing downward test, with no change to runtime footing.

    The 16 cm interval starts 3 cm above observed feet. This only compares
    heights. It does not test a connected floor, a stance or a movement lane.
    """
    x, y, z = feet
    hits = set()
    for face in faces:
        if not geometry._shallow(face):
            continue
        depth = geometry._intersection((x, y+.03, z), (0., -.16, 0.), face)
        if depth is not None and depth >= 0.:
            hits.add((round(.16*depth-.03, 6), face.label))
    return [dict(label=name, offset=gap) for gap, name in sorted(hits, key=lambda t: (abs(t[0]), t))]


def _faces(path, needed):
    raw = _read_bounded(path, 4*1024*1024, "IA observer faces")
    # Verify the complete compressed file before opening the directory.
    if hashlib.sha256(raw).hexdigest() != FACES_SHA256:
        raise ValueError("Unrecognized IA observer faces.")
    bins = defaultdict(dict)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        doc = _strict_json(archive.read("index.json"), "IA observer faces")
        if (doc["schema"] != "taxi.ia-observer-faces/1" or doc["frame"] != "rift-source-xyz"
                or doc["build"] != terrain_study.BUILD or doc["manifest"] != terrain_study.MANIFEST
                or doc["templates"] != sight_map.BUILD or doc["executionEligible"] is not False
                or doc["worldCollisionVerified"] is not False):
            raise ValueError("Unsupported IA observer faces.")
        for tile in doc["tiles"]:
            zone, basis = tile["zone"], tile["basis"]
            origin = tile["x"], tile["z"]
            if (zone, origin) not in needed:
                continue
            tiles = bins[zone, basis]
            info = archive.getinfo(tile["name"])
            if (basis not in {"stock", "candidate"} or origin in tiles
                    or not sight_map.REFS <= info.file_size == tile["size"] <= 32*1024*1024):
                raise ValueError("Invalid IA face bin.")
            tiles[origin] = archive.read(info)
    return {(zone, basis): sight_map.SightMap(fingerprint(zone), tiles)
            for (zone, basis), tiles in bins.items()}


def _positions(paths):
    seen = set()
    books = set()
    counts = Counter()
    for path in paths:
        raw = _read_bounded(path, journal.MAX_BYTES, "IA journal")
        digest = hashlib.sha256(raw).hexdigest()
        if digest in books:
            continue
        doc = journal.literal(raw)
        journal.evidence_from_document(doc)
        books.add(digest)
        for _, _, stage, token, row in locations.changes(doc, digest):
            if token in seen:
                continue
            seen.add(token)
            if row["feet"]:
                counts[stage["zone"], tuple(row["feet"])] += 1
    return counts, len(books), len(seen)-sum(counts.values())


def _legacy(root, layers):
    # The earlier sight catalog uses zone tags. Restrict them to an
    # unambiguous assignment among the full keys of the reviewed ground.
    tags = defaultdict(list)
    for zone in layers:
        tags[fingerprint(zone)].append(zone)
    tiles = {}
    for record in sight_map.catalog(root)["tiles"]:
        for tag in record["zones"]:
            if len(tags[tag]) == 1:
                tiles[tags[tag][0], tuple(record["tile"])] = record
    return tiles


def review(journals, *, ground, sight=None, faces=None, extensions=()):
    """Check each distinct location once and keep repeated sample counts."""
    counts, sources, absent = _positions(journals)
    used = []
    layers = arrivals._layers(ground, extensions=extensions, used=used)
    positions = []
    requested = defaultdict(list)
    for (zone, feet), samples in counts.items():
        model = layers.get(zone)
        state = arrivals._support(model, feet)
        floor = model.floor(feet[::2]) if model is not None else None
        row = dict(zone=zone, feet=list(feet), samples=samples, status=state, candidates=[],
                   terrainOffset=feet[1]-sum(floor)/2 if floor else None)
        positions.append(row)
        if state != "observer_mismatch":
            continue
        origin = tuple(math.floor(n/256)*256 for n in feet[::2])
        requested[zone, origin].append(row)

    # Withhold object hypotheses for an unavailable zone or missing ground.
    # Never search neighboring cells to manufacture a nearby surface.
    extra = _faces(faces, requested) if faces is not None else {}
    old = _legacy(sight, layers) if sight is not None else {}
    for (zone, origin), rows in requested.items():
        checks = {kind: scene for (owner, kind), scene in extra.items() if owner == zone}
        if record := old.get((zone, origin)):
            tile = sight_map._tile(sight, record)
            checks["legacy"] = sight_map.SightMap(fingerprint(zone), {origin: tile})
        for row in rows:
            cell = tuple(math.floor(n/2)*2 for n in row["feet"][::2])
            for basis, model in checks.items():
                for hit in nearby(model.faces(*cell), row["feet"]):
                    row["candidates"].append(dict(basis=basis, **hit))

    matched = sum(r["samples"] for r in positions if r["status"] == "matched")
    close = sum(r["samples"] for r in positions if r["candidates"])
    total = sum(counts.values())
    summary = dict(terrainMatched=matched, withCandidate=close, unexplained=total-matched-close)
    result = dict(journals=sources, samples=total, uniquePositions=len(positions), withoutFeet=absent,
                  summary=summary, positions=positions, executionEligible=False,
                  groundSHA256=arrivals.GROUND_SHA256, sightSHA256=sight_map.PIN if sight else None,
                  facesSHA256=FACES_SHA256 if faces else None)
    if used:
        result["terrainExtensions"] = used
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", nargs="+", type=Path)
    parser.add_argument("--ground", type=Path, required=True, help="Pinned 1185 terrain survey.")
    parser.add_argument("--extension", type=Path, action="append", default=[],
                        help="Additional pinned terrain. May be repeated.")
    parser.add_argument("--sight", type=Path, help="Optional 1182 private sight directory.")
    parser.add_argument("--faces", type=Path, help="Optional supplementary 1185 object bins.")
    args = parser.parse_args()
    try:
        report = review(args.journals, ground=args.ground, sight=args.sight, faces=args.faces,
                        extensions=args.extension)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
