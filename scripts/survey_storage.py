"""Account for the planner's large, generated survey JSON on local disk.

Run python -B -m scripts.survey_storage for a read-only report. --compact
uses standard, transparent NTFS compression. Files stay at their existing
paths, independently readable and byte-identical. No game, deletion, moves,
profile changes, source-archive scans, draft access or folder compression.

Only fixed names and exact complete byte digests from a trusted Taxi atlas
are considered, including matching leftover object candidates. Existing
route files, user imports, private raw inventories and captures are outside
this inventory. Reuse the simulator report command's verified file handles.
"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import time

from rift_taxi import adventure_layers as atlas
from rift_taxi.contracts import TraceError
from scripts import planner_storage as disk


LAYERS = Path(__file__).absolute().parents[1] / "artifacts/route-planner"


def _groups():
    """Enumerate from fixed pins only. Never accept source filenames."""
    for name, expected, *_ in atlas.surveys():
        folder = LAYERS / name
        index = folder / "atlas.json"
        if not index.exists() and not index.is_symlink():
            continue
        doc = atlas._read(index, 1 << 20, expected, atlas.SCHEMA)
        objects = {}
        for row in doc["tiles"]:
            x, z = atlas._tile(row)
            objects[f"{x}_{z}.json"] = row["objectsSha256"]
        yield folder / "terrain", {"terrain.json": doc["terrainSha256"]}
        yield folder / "objects", objects
        # Only staging copies matching the final pinned bytes qualify.
        candidate = folder / "objects/candidate"
        if candidate.is_dir():
            yield candidate, objects
    extras = {name+"-outlines.json": row[0] for name,row in atlas.outlines().items() if row[0]}
    extras.update((name, digest) for name, digest, *_ in atlas.seam_trunks.layers() if digest)
    extras[atlas.DECK_NAME] = atlas.DECK_SHA256
    extras[atlas.APPROACH_NAME] = atlas.APPROACH_SHA256
    yield LAYERS, extras


def inventory(*, compact=False):
    """Pin ancestors before each group and verify every individual file.

    All candidates must predate the start of this scan. They are immutable,
    digest-bound exports. The simulator's one-hour grace applies separately
    to in-progress reports which are identified by name and header only.
    """
    if compact and os.name != "nt":
        raise RuntimeError("NTFS compression requires Windows")
    disk._check_volume(LAYERS)
    cutoff = time.time_ns()
    totals = disk._totals(compact)
    # Resolve all parent atlas receipts before modifying the first file.
    # A changed installed index aborts the complete operation.
    for directory, entries in list(_groups()):
        with ExitStack() as pins:
            for path in (*reversed(directory.parents), directory):
                if path != Path(directory.anchor):
                    disk._plain_directory(pins, path)
            for name, digest in entries.items():
                path = directory / name
                try:
                    info = path.lstat()
                    if not disk._plain(info, cutoff) or info.st_size > 48 << 20:
                        totals["skipped"] += 1
                        continue
                    with disk._handle(path, compact=compact) as stream:
                        disk._inspect(stream, path, info, cutoff, compact, totals, approved_sha=digest)
                except OSError:
                    # A missing or busy installation may still be in use.
                    # Never retry with a weaker lock or a rewritten copy.
                    totals["skipped"] += 1
    return dict(mode="compact" if compact else "dry-run", **totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--compact", action="store_true", help="compress pinned JSON on local NTFS")
    try:
        report = inventory(compact=parser.parse_args().compact)
    except (OSError, RuntimeError, ValueError, TraceError) as exc:
        parser.exit(2, f"Survey storage check failed. {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
