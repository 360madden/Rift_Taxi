"""Read a private, versioned visibility layer before an IA or its replay.

load() selects a window by zone and observed XYZ. Only the fixed local
index and the covered tiles within the trial envelope are opened. Each
tile is read once into immutable bytes before the first decision. Neither
click handling nor held movement needs disk, a decoder or a game query.
This is partial static geometry. It cannot identify a live instance,
dynamic cover, legal input, a walkable route or a confirmed ability.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import struct

from .geometry import Surface, XYZ
from .sight import Cell, Scene


SCHEMA = "taxi.ia-sight/1"
BUILD = "STABLE-1-1182-a-1256710"
PIN = "f9501e3c34c959c8ed1f85ee60d46137639328ec0364bddfaf689821ce1c6182"
LABELS = ("bound", "mesh", "building", "rock", "tree", "bridge")

# One tile contains 128 x 128 two-unit cells. A zero tag marks a
# hole. Other tags are the cell's diagonal plus two. Each bin has a
# byte range of offsets into the triangle bank. All data is little
# endian, with no native padding or deserialization of executable data.
CELL = struct.Struct("<B4f")
FACE = struct.Struct("<B9f")
OFFSET = struct.Struct("<I")
COUNT = 128*128
BINS = COUNT*CELL.size
REFS = BINS+(COUNT+1)*OFFSET.size


def location() -> Path:
    """Shared by wheels and source checkouts. Always outside the game."""
    return Path.home()/".rift-taxi"/"sight-v1"


def local_path(path: Path) -> Path:
    """Return a canonical location without following a directory redirect.

    Resolving expands Windows 8.3 names, including those in a runner's
    TEMP. Accept that spelling only on the same path of ordinary entries.
    A not-yet-created installation can have missing trailing components.
    The installer must compare the returned long names for overlap.
    """
    absolute = path.absolute()
    resolved = absolute.resolve()
    if absolute.is_symlink():
        raise ValueError("redirected IA sight data")
    if absolute == resolved:
        return resolved
    if (os.name != "nt" or len(absolute.parts) != len(resolved.parts)
            or absolute.anchor.lower() != resolved.anchor.lower()):
        raise ValueError("redirected IA sight data")
    for entry, real in zip((absolute, *absolute.parents), (resolved, *resolved.parents)):
        alias = entry.name.lower() != real.name.lower()
        try:
            info = entry.lstat()
        except FileNotFoundError:
            if alias:
                raise ValueError("redirected IA sight data") from None
            continue
        if (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (alias and ("~" not in entry.name or not entry.samefile(real)))):
            raise ValueError("redirected IA sight data")
    return resolved


def _pinned(path: Path, digest: str, limit: int) -> bytes:
    """Never fall back to a partial or changed pack on an explicit request."""
    try:
        with local_path(path).open("rb") as stream:
            raw = stream.read(limit+1)
    except OSError as error:
        raise ValueError("Local IA sight data unavailable. Check the private sight installation.") from error
    if len(raw) > limit or sha256(raw).hexdigest() != digest:
        raise ValueError("changed or oversized IA sight data")
    return raw


def catalog(root: Path) -> dict:
    """The code pin covers all tile coordinates, zones, sizes and digests."""
    data = json.loads(_pinned(root/"index.json", PIN, 1_000_000))
    if (data["schema"] != SCHEMA or data["build"] != BUILD or data["frame"] != "rift-source-xyz"
            or data["worldCollisionVerified"] is not False or data["navigationQualified"] is not False
            or not 1 <= len(data["tiles"]) <= 512):
        raise ValueError("unsupported IA sight catalog")
    return data


def check_installation() -> None:
    """Check every candidate tile before accepting an unknown destination.

    Do this without a worker or any held input. The arrival scene still
    checks each actual byte snapshot independently before using it.
    """
    root = location()
    for record in catalog(root)["tiles"]:
        _tile(root, record)


def _tile(root: Path, record: dict) -> bytes:
    x, z = record["tile"]
    # The pinned index gives us an exact bound. Request only that much
    # plus the overflow byte in _pinned, even during full travel checks.
    size = record["bytes"]
    if type(size) is not int or not REFS <= size <= 32*1024*1024:
        raise ValueError("invalid IA sight tile length")
    raw = _pinned(root/f"{x}_{z}.bin", record["sha256"], size)
    if len(raw) != size:
        raise ValueError("invalid IA sight tile length")
    return raw


def _index(x: int, z: int) -> int:
    return (z % 256)//2*128+(x % 256)//2


class SightMap(Scene):
    """One immutable snapshot. A zone mismatch always removes coverage."""
    def __init__(self, zone: int, tiles: dict):
        self.zone = zone
        self.pin = PIN

        def cell(x, z):
            tile = tiles.get((x-x%256, z-z%256))
            if tile:
                values = CELL.unpack_from(tile, _index(x, z)*CELL.size)
                if values[0]:
                    return Cell(*values[1:], values[0]-2)
            return None

        def faces(x, z):
            tile = tiles.get((x-x%256, z-z%256))
            if not tile:
                return
            start, end = struct.unpack_from("<II", tile, BINS+_index(x, z)*OFFSET.size)
            for pos in range(start, end, OFFSET.size):
                offset, = OFFSET.unpack_from(tile, pos)
                row = FACE.unpack_from(tile, offset)
                yield (Surface(LABELS[row[0]], (row[1:4], row[4:7], row[7:10])) if row[0]
                       else Surface.box(LABELS[0], row[1:4], row[4:7]))

        super().__init__(cell, faces)


def load(zone: int, position: XYZ, *, root: Path | None = None) -> SightMap:
    """Admit a neighborhood once, including possible firing lines at its rim.

    The IA controller limits travel to a 210-unit radius. Add the 96-unit
    ray limit and room for one observation. An absent region stays unknown.
    No directory, filename or data from a saved trial selects a file.
    """
    root = location() if root is None else root
    x, _, z = position
    tiles = {}
    for record in catalog(root)["tiles"]:
        u, v = record["tile"]
        if (zone not in record["zones"] or max(u-x, x-u-256, v-z, z-v-256) > 310):
            continue
        tiles[u, v] = _tile(root, record)
    return SightMap(zone, tiles)
