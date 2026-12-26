"""Repack a private Taxi PNG export for the offline browser planner.

From the Taxi root with Pillow available, run
python -B scripts/pack_planner_tiles.py --out artifacts/route-planner/tiles-replay.json
The default inputs are tiles-world-lossless.json and tiles-silverwood.json in
artifacts/route-planner. Only a new file is written. No game access, network,
archive extraction or sibling code. Keep imagery private and outside Git.

The reference export used Pillow 13.0.0. Encoder versions can change output
bytes. Per-tile hashes identify original DDS sources, not reencoded PNG/JPEG
bytes. The overview hash identifies its own PNG. No collision claims.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from rift_taxi.contracts import _read_bounded, _strict_json


WORLD = "d010031b101e5b65530643276310a49fbc0ea4ba24766a05f448e0af671c950a"
SILVERWOOD = "b068adfc2b18007996e8095a1aa1b2f33da1d4a821c67795792e8c4d9d1659ed"
SCHEMA = "taxi.planner-tiles/1"
PNG = "data:image/png;base64,"


def _grid(path: Path, expected: str) -> dict:
    """Require a pinned, complete 256-unit grid with increasing Z downwards."""
    raw = _read_bounded(path, 128 * 1024 * 1024, "PNG layer")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed layer {path.name}")
    doc = _strict_json(raw, "PNG layer")
    if (not isinstance(doc, dict) or doc.get("schema") != SCHEMA
            or not isinstance(doc.get("tiles"), list) or not 1 <= len(doc["tiles"]) <= 5000):
        raise ValueError("expected one bounded planner tile layer")
    grid = {}
    for row in doc["tiles"]:
        if not isinstance(row, dict) or set(row) != {"xMin", "zMin", "xMax", "zMax", "top", "src", "sha256"}:
            raise ValueError("invalid tile fields")
        x, z = row["xMin"], row["zMin"]
        if (any(type(n) is not int or n % 256 for n in (x, z, row["xMax"], row["zMax"]))
                or row["xMax"] != x + 256 or row["zMax"] != z + 256 or row["top"] != "minZ"
                or not isinstance(row["sha256"], str) or not re.fullmatch("[a-f0-9]{64}", row["sha256"])
                or (x, z) in grid):
            raise ValueError("invalid or duplicate tile")
        grid[x, z] = row
    xs, zs = zip(*grid)
    if (max(xs) - min(xs) + 256) * (max(zs) - min(zs) + 256) != len(grid) * 256**2:
        raise ValueError("missing tile inside grid")
    return grid


def _decode(row):
    from PIL import Image

    # Data URLs only. Never dereference an external resource in an export.
    src = row["src"]
    if not isinstance(src, str) or not src.startswith(PNG) or len(src) > 512 * 1024:
        raise ValueError("expected embedded lossless PNG")
    raw = base64.b64decode(src[len(PNG):], validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
        if image.size != (256, 256) or image.is_animated:
            raise ValueError("expected one 256-square PNG")
        return image.convert("RGBA"), len(raw)


def pack(folder: Path, *, world_sha256=WORLD, detail_sha256=SILVERWOOD) -> bytes:
    """Build the browser bytes in memory. Pillow is a packaging dependency only."""
    world = _grid(folder / "tiles-world-lossless.json", world_sha256)
    detail = _grid(folder / "tiles-silverwood.json", detail_sha256)
    if not detail.keys() <= world.keys():
        raise ValueError("detail extends outside world")
    from PIL import Image

    xs, zs = zip(*world)
    left, top = min(xs), min(zs)
    right, bottom = max(xs) + 256, max(zs) + 256
    overview = Image.new("RGB", ((right - left) // 8, (bottom - top) // 8))
    for (x, z), row in world.items():
        image, size = _decode(row)
        rgb = image.convert("RGB")
        # Derive the 1:8 overview directly from the lossless source.
        overview.paste(rgb.reduce(8), ((x - left) // 8, (z - top) // 8))
        if (x, z) in detail:
            other = detail[x, z]
            if other["sha256"] != row["sha256"] or _decode(other)[0].tobytes() != image.tobytes():
                raise ValueError("detail does not match world")
            row["src"] = other["src"]
        elif size > 4800 and image.getextrema()[3] == (255, 255):
            # Keep alpha, simple PNGs and the whole Silverwood area lossless.
            stream = io.BytesIO()
            rgb.save(stream, format="JPEG", quality=88, subsampling=0)
            if stream.tell() < size:
                row["src"] = "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")

    stream = io.BytesIO()
    overview.save(stream, format="PNG", compress_level=5)
    raw = stream.getvalue()
    preview = dict(xMin=left, zMin=top, xMax=right, zMax=bottom, top="minZ",
                   src=PNG + base64.b64encode(raw).decode("ascii"), sha256=hashlib.sha256(raw).hexdigest())
    output = dict(schema=SCHEMA, tiles=list(world.values()), overview=preview)
    return json.dumps(output, separators=(",", ":")).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layers", type=Path, default=ROOT / "artifacts/route-planner")
    parser.add_argument("--out", type=Path, required=True, help="new private browser tile package")
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError("choose a new output file")
        raw = pack(args.layers)
        with args.out.open("xb") as stream:
            stream.write(raw)
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(2, f"Cannot pack planner tiles: {exc}\n")
    print(args.out, len(raw), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
