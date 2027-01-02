"""Select uncovered markers in the planner's pinned Telara world place list.

all_hubs(places) keeps every exact quest hub, hubs(places) only those with
an origin outside the earlier surveys. tiles(places) returns new 256-unit
tile minima for nearby terrain and object review. These are independent
neighborhoods, never inferred links between alphabetically adjacent pins.
No assets, network, game access or writes. The earlier adventure selection
reads the packaged example names as text.
"""
from scripts import adventure_targets, link_targets, region_targets
from scripts.adventure_targets import SIZE


# The original reader rejected this tile before exporting a mesh. It
# overlaps only the northern margin at Radiant Guard (Iron Pine Peak).
# Leave the entire tile unknown, including its object coverage.
OMITTED = {
    (2816, 1792): "Radiant Guard north margin. Source terrain XZ grid failed validation.",
}


def all_hubs(places):
    """Keep original rows and order, requiring unique names and group IDs."""
    sites, names, groups, owners = {}, set(), {}, {}
    for row in places:
        if not isinstance(row, dict):
            raise ValueError("invalid place row")
        if row.get("kind") != "questhub" or row.get("approximate"):
            continue
        zone, key, name = (row.get(k) for k in ("zone", "zoneId", "name"))
        if (not all(type(t) is str and t.strip() for t in (zone, key, name))
                or row.get("mapId", "telara-world") != "telara-world"
                or not all(type(row.get(k)) in (float, int) and 0 <= row[k] < 16384
                           for k in ("x", "z"))):
            raise ValueError("invalid world quest hub")
        if (groups.setdefault(zone, key) != key or owners.setdefault(key, zone) != zone
                or (zone, name) in names):
            raise ValueError("invalid or ambiguous world quest hub")
        names.add((zone, name))
        sites.setdefault(zone, []).append(row)
    return sites


def _prior(places):
    """Union the original Watch, adventure, region and link terrain owners."""
    # geometry-extended.json supplies eight original tiles in three grids.
    # The two northern tiles do not intersect the Sanctum pin pair. Count
    # them too so a new pad cannot replace an existing terrain owner.
    watch = {(x, z) for x in (6912, 7168, 7424) for z in (2816, 3072)}
    watch.update(((7168, 2560), (7424, 2560)))
    return watch.union(adventure_targets.tiles(places), region_targets.tiles(places),
                       link_targets.tiles(places))


def _origin(x, z):
    """Map shared boundaries to the tile beginning at that coordinate."""
    return int(x // SIZE) * SIZE, int(z // SIZE) * SIZE


def _remaining(places, prior):
    """Exclude existing hub origins while retaining every new marker."""
    selected = {}
    for zone, rows in all_hubs(places).items():
        for row in rows:
            if _origin(row["x"], row["z"]) not in prior:
                selected.setdefault(zone, []).append(row)
    return selected


def hubs(places):
    """Group the 48 additional named hubs by their exact source zone."""
    return _remaining(places, _prior(places))


def requested_tiles(places, margin=24):
    """Order requested origins by X then Z, retaining every corner of each pad."""
    if type(margin) is not int or not 0 <= margin <= SIZE // 2:
        raise ValueError("expected a whole margin no larger than half a tile")
    # A 2*margin square no wider than one tile can intersect at most two
    # owners per axis. Reuse shared and previously surveyed corners.
    prior = _prior(places)
    selected = _remaining(places, prior)
    return sorted({_origin(row["x"] + dx, row["z"] + dz)
                   for rows in selected.values() for row in rows
                   for dx in (-margin, margin) for dz in (-margin, margin)
                   if 0 <= row["x"] + dx < 16384 and 0 <= row["z"] + dz < 16384} - prior)


def tiles(places, margin=24):
    """Return only the 64 supported additions, without substituting other tiles."""
    return [tile for tile in requested_tiles(places, margin) if tile not in OMITTED]
