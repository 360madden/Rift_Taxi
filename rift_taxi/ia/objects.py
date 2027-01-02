"""Read pinned IA placement indexes for offline map research.

`ia objects` looks up a position or an archived observer point and that
observation's highlights. Public zone keys select an instance or an outdoor
world. Coordinates are X, height Y, Z in metres. The two R-trees are broad
phase indexes over static model origins and projected triangle bounds.
No asset decoding, sibling repositories, network services, add-on changes,
live observations, controller hooks or game input. A box may contain air.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
import math
from pathlib import Path
import re
import sqlite3

from . import installation, locations, research, runs
from .sight_map import local_path


# These digests cover the reviewed read-only SQLite snapshots, including
# their build 1185 source manifests, coordinate transforms and omissions.
# v1 uses the outdoor world namespace. v2 uses exact Intrepid zone keys.
# Do not accept a replacement digest from the same file or the command line.
PACKS = {
    "9c742809cb127dfd48be33debcb677034d23a3a5371c12776b00b960bf37e31e": "1",
    "fb1b0f3157c9f4f5f61f22e6f0980a60208515819eba28a3da41597bb31a088c": "2",
}
_MAX_BYTES = 8*1024**2
_MAX_RADIUS = 1000
_MAX_ROWS = 128


def options(parser):
    """Keep both modes explicit. A point ID is local to one history archive."""
    parser.add_argument("--catalog", required=True, type=Path, metavar="FILE",
                        help="reviewed outdoor or Intrepid objects.sqlite")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--zone", help="full z-prefixed key, requires --xyz")
    which.add_argument("--stage", type=int, help="saved stage ID, requires --point")
    parser.add_argument("--xyz", type=float, nargs=3, metavar=("X", "Y", "Z"), help="Y is elevation")
    parser.add_argument("--point", type=int, help="one observer sample ID from ia research --stage")
    parser.add_argument("--archive", type=Path, help="read a saved research archive instead of the default")
    parser.add_argument("--radius", type=float, default=12, help="horizontal metres around a point (default 12)")
    parser.add_argument("--vertical", type=float, default=2, help="metres above and below the observer (default 2)")
    parser.add_argument("--offset", type=int, default=0, help="skip this many matches per search")
    parser.add_argument("--match", default="", help="literal substring of a static model label")
    parser.add_argument("--limit", type=int, default=20, help="1 to 128 results per search (default 20)")


@contextmanager
def catalog(path: Path):
    """Hash once before SQLite sees the content. Never reopen an unverified path.

    Deserializing into a private connection also excludes adjacent journals.
    The file and query outputs are bounded. An explicit request cannot fall
    back to current game data or another build if the snapshot is unavailable.
    """
    try:
        path = local_path(path)
        if not runs._plain(path):
            raise ValueError("Choose a regular IA catalog file.")
        with path.open("rb") as stream:
            raw = stream.read(_MAX_BYTES+1)
    except OSError as exc:
        raise ValueError("Could not read the private IA object catalog.") from exc
    digest = sha256(raw).hexdigest()
    version = PACKS.get(digest)
    if len(raw) > _MAX_BYTES or version is None:
        raise ValueError("Unrecognized IA object catalog. Check the build and original bytes.")
    if not hasattr(sqlite3.Connection, "deserialize"):
        raise ValueError("This offline command needs Python with SQLite deserialize support.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        meta = dict(db.execute("SELECT field,value FROM meta"))
        if (meta.get("version") != version or
                any(meta.get(k) != "false" for k in ("executionEligible", "livePropIdentity",
                                                      "worldCollisionVerified"))):
            raise ValueError("Unsupported IA object catalog version or classification.")
        db.row_factory = sqlite3.Row
        yield db, digest, version


def namespace(db, version, zone):
    """Resolve the full observer key, never a title, prefix or coordinate.

    Outdoor areas share a world mesh. A placement there has no independent
    zone membership. Preserve both identities in the result. Neither the
    generic world name nor the instance of another observer is a zone key.
    """
    if isinstance(zone, str) and re.fullmatch("z[0-9a-fA-F]{16}", zone):
        key = "z"+zone[1:].upper()
        if version == "1":
            matches = db.execute("SELECT DISTINCT world FROM stages WHERE zone=?", (key,)).fetchall()
            key = matches[0][0] if len(matches) == 1 else None
        if key and db.execute("SELECT 1 FROM placements WHERE zone=? LIMIT 1", (key,)).fetchone():
            return key
    raise ValueError("No unique zone in this catalog. Check the full observer zone and map.")


def _number(value, limit):
    return type(value) in (int, float) and -limit <= value <= limit


def search(db, world, kind, center, radius, vertical, term, limit, skip=0):
    """Return the nearest distinct models in one closed horizontal disk.

    The R-trees enclose coordinates rounded outward to 32-bit floats. Retest
    both height and horizontal distance on the original double values. An
    origin cannot lend its elevation to a horizontally closer box or vice
    versa. Filter by label before ranking and keep both reasons for a hit.
    """
    x, y, z = center
    if (not all(_number(v, 1e6) for v in (x, z))
            or not (_number(y, 1e6) or y is None and vertical is None)
            or not _number(radius, _MAX_RADIUS) or radius < 0
            or vertical is not None and (not _number(vertical, _MAX_RADIUS) or vertical < 0)
            or type(limit) is not int or not 1 <= limit <= _MAX_ROWS
            or not isinstance(term, str) or len(term) > 128):
        raise ValueError("Check XYZ, radius and height (0 to 1000 m), label and limit (1 to 128).")
    if type(skip) is not int or not 0 <= skip < 2**63:
        raise ValueError("Choose an offset of zero or greater.")
    matches = {}
    needle = term.casefold()
    for table, reason in (("origins", "origin"), ("bounds", "bounds")):
        # CROSS JOIN fixes the spatial index as the outer loop. The inner
        # placement fetch is by primary key, even in a world with many tiles.
        sql = f"""SELECT p.* FROM {table} q CROSS JOIN placements p ON q.id=p.id
                  WHERE q.loX<=? AND q.hiX>=? AND q.loZ<=? AND q.hiZ>=? AND p.zone=?"""
        args = (x+radius, x-radius, z+radius, z-radius, world)
        if vertical is not None:
            sql += " AND q.loY<=? AND q.hiY>=?"
            args += (y+vertical, y-vertical)
        for row in db.execute(sql, args):
            if needle and needle not in row["label"].casefold():
                continue
            if table == "origins":
                dx, dz = abs(row["x"]-x), abs(row["z"]-z)
                dy = None if y is None else abs(row["y"]-y)
            else:
                dx = max(0., row["loX"]-x, x-row["hiX"])
                dz = max(0., row["loZ"]-z, z-row["hiZ"])
                dy = None if y is None else max(0., row["loY"]-y, y-row["hiY"])
            offset = math.hypot(dx, dz)
            if offset > radius or vertical is not None and dy > vertical:
                continue
            key = row["id"]
            if key in matches:
                hit = matches[key]
                hit["matched"] = "both"
                hit["horizontal"] = min(offset, hit["horizontal"])
            else:
                bounds = ([[row[prefix+c] for c in "XYZ"] for prefix in ("lo", "hi")]
                          if row["faces"] else None)
                matches[key] = dict(id=key, tile=row["tile"], ordinal=row["ordinal"], label=row["label"],
                                    origin=[row[c] for c in "xyz"], bounds=bounds, faces=row["faces"],
                                    matched=reason, horizontal=offset)
    ordered = sorted(matches.values(), key=lambda item: (item["horizontal"], item["id"]))
    return dict(kind=kind, center=center, radius=radius, vertical=vertical, total=len(ordered),
                boundsOnly=sum(r["matched"] == "bounds" for r in ordered),
                offset=skip, nextOffset=skip+limit if skip+limit < len(ordered) else None,
                truncated=len(ordered) > limit or bool(skip and ordered), objects=ordered[skip:skip+limit])


def _observation(args):
    """Read one archived observation, including the unselected map areas.

    A marker can be visible in town before a transfer. Check shared geometry
    for this exact sample in the same archived saves. Do not borrow player
    Y for a circle, infer a point marker's missing radius, or treat the
    program's historical lead as a separate quest marker.
    """
    if args.zone is not None:
        if args.xyz is None or args.point is not None or args.archive is not None:
            raise ValueError("Use --zone with --xyz only, or --stage with --point.")
        return dict(zone=args.zone), args.xyz, []
    if (args.xyz is not None or args.point is None or not 0 < args.point < 2**63
            or not 0 < args.stage < 2**63):
        raise ValueError("Choose a saved --stage and --point together without --xyz.")
    path = (local_path(args.archive) if args.archive is not None else
            installation.run_directory().parent/"ia-research.sqlite3")
    with research._archive(path, False) as db:
        stage, point, markers, shared = locations.observation(db, args.stage, args.point)
    if not point["feet"]:
        raise ValueError("This sample lacks an observer position.")
    # A separate point, 32 highlights and two retained advisory markers
    # can coexist when the original list was incomplete.
    if len(markers) > 35:
        raise ValueError("Too many saved IA markers.")
    info = dict(stage=args.stage, point=args.point, zone=stage["zone"], quest=stage["quest"],
                slot=stage["slot"], sharedMarkersWithheld=len(shared), copies=point["copies"],
                sourceSHA256=point["sourceSHA256"], areasLimited=bool(point.get("map", {}).get("limited")))
    return info, point["feet"], [m for m in markers if m not in shared]


def _metres(v):
    """Preserve missing elevation and keep display precision separate from query precision."""
    return "?" if v is None else format(v, ".3f").rstrip("0").rstrip(".")


def _xyz(point):
    return "("+", ".join(map(_metres, point))+")"


def review(args, term):
    """CLI dispatch for an explicitly requested offline study only."""
    try:
        context, feet, markers = _observation(args)
        with catalog(args.catalog) as (db, digest, version):
            world = namespace(db, version, context["zone"])
            kind = "observer" if "point" in context else "position"
            results = [search(db, world, kind, feet, args.radius, args.vertical,
                              args.match, args.limit, args.offset)]
            for x, y, z, r in markers:
                # Use the recorded footprint on all floors. For an exact
                # marker only, the query disk is the user's inspection range.
                results.append(search(db, world, "point" if r is None else "circle", (x, y, z),
                                      args.radius if r is None else r, None, args.match, args.limit, args.offset))
    except (OSError, sqlite3.Error, TypeError, AttributeError, KeyError, IndexError,
            ArithmeticError, RecursionError) as exc:
        raise ValueError("Could not read IA positions. Check the private sources and SQLite support.") from exc
    if not args.json:
        term.line(f"Static IA objects   /   {context['zone']}   /   {world}   /   XYZ in metres")
        for q in results:
            band = "all elevations" if q["vertical"] is None else f"Y within {q['vertical']:g} m"
            term.line(f"{q['kind'].title()}   {_xyz(q['center'])}   radius {q['radius']:g} m   {band}")
            term.line(f"{q['total']} matches   {q['boundsOnly']} by bounds alone")
            for item in q["objects"]:
                term.line(f"#{item['id']}   {item['horizontal']:.2f} m   {item['matched']}   {item['label']}")
                origin = f"origin {_xyz(item['origin'])}"
                if item["bounds"]:
                    lo, hi = item["bounds"]
                    origin += f"   box Y from {_metres(lo[1])} to {_metres(hi[1])}"
                term.line(origin, indent=4)
            if q["nextOffset"] is not None:
                term.line(f"More results with --offset {q['nextOffset']}. Narrow by label with --match.")
        if context.get("sharedMarkersWithheld"):
            term.line("Shared markers withheld because these saves show them in another zone.")
        if context.get("areasLimited"):
            term.line("The original highlight list was incomplete.")
        term.line("Partial map coverage. No live prop, collision or route confirmation.")
    return dict(context, build=1185, namespace=world, catalogVersion=version, catalogSHA256=digest,
                match=args.match, searches=results, executionEligible=False, livePropIdentity=False,
                worldCollisionVerified=False, completeCoverage=False)
