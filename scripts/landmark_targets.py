"""Select outdoor landmarks in the pinned world place table.

Each pair preserves the original quest hub and the original "other" row.
These are survey references only. A marker never establishes an objective,
instance floor, loading transition or traversable connection.
"""
from scripts.adventure_targets import SIZE
from scripts.hub_targets import all_hubs


# Zone, nearby quest hub, outdoor landmark, owning 256-unit tile. Both
# Hillcrests are real, distinct rows. The eastern one already has terrain.
LANDMARKS = (
    ("Moonshade Highlands", "Reclaimer's Hold", "Hammerknell Fortress", (6400, 1024)),
    ("Moonshade Highlands", "Reclaimer's Hold", "The Stone Key", (5888, 1280)),
    ("Stillmoor", "Broken Vale", "Briarcliff", (2304, 2560)),
    ("Stillmoor", "Wolfsbane", "Edgewood", (2048, 2560)),
    ("Stillmoor", "Wolfsbane", "Crown Hill", (1792, 3072)),
    ("Stillmoor", "Ruston", "Hillcrest", (1536, 3072)),
    ("Stillmoor", "Wolfsbane", "Hillcrest", (2048, 2816)),
    ("Stillmoor", "Ruston", "Blood Grove", (1536, 3328)),
    ("Stillmoor", "Warden's Descent", "Burlingham", (2048, 2048)),
    ("Stillmoor", "Trial of the Sentinel", "Ravenna", (2048, 2048)),
    ("Freemarch", "Ark of the Ascended", "Reagent's Cove", (6144, 4096)),
    ("Freemarch", "Ark of the Ascended", "Founder's Threshold", (6144, 4096)),
    ("Freemarch", "Eliam Fields", "Seastone Bluff", (6656, 4608)),
    ("Stonefield", "Camp Fergos", "Titan's Well", (4352, 5120)),
    ("Shimmersand", "Veiled Bastion", "The Flatyard", (6656, 6144)),
    ("Gloamwood", "Tearfall Run", "Deepwood Cottage", (4096, 2816)),
    ("Droughtlands", "Fallback", "Mordant Knolls", (8192, 7168)),
    ("Droughtlands", "Fallback", "Splitmouth Ponds", (8192, 7168)),
    ("Droughtlands", "Fallback", "Splitmouth Arena", (8448, 7168)),
)

# Additional origins beside and between the selected points. The margin
# is incomplete at Ravenna, Founder's Threshold and Deepwood Cottage.
_ADJACENT = {(6144, 1024), (6144, 1280), (6400, 1280), (6400, 6144), (8192, 6912)}
_EXISTING = {(2048, 2816)}

# Keep rejected static object sources out of both layers, even where a
# terrain mesh was independently readable. Auld Warden loses its endpoint.
OMITTED = {
    (2816, 3840): "Auld Warden. Static placement reader rejected CDR wire type 3.",
    (4352, 2816): "Deepwood Cottage east margin. Static placement reader rejected CDR wire type 3.",
}


def pairs(places):
    """Resolve each endpoint by role, zone and tile without moving the pin."""
    sites = {(zone, p["name"]): p for zone, rows in all_hubs(places).items() for p in rows}
    markers = {}
    for p in places:
        if p.get("kind") != "other" or p.get("approximate"):
            continue
        if (p.get("mapId", "telara-world") != "telara-world"
                or not all(type(p.get(k)) is str and p[k].strip() for k in ("zone", "zoneId", "name"))
                or not all(type(p.get(k)) in (int, float) and 0 <= p[k] < 16384 for k in ("x", "z"))):
            raise ValueError("invalid world landmark")
        tile = tuple(int(p[k] // SIZE) * SIZE for k in ("x", "z"))
        markers.setdefault((p["zone"], p["name"], tile), []).append(p)
    result = []
    for zone, hub, name, tile in LANDMARKS:
        start = sites.get((zone, hub))
        matches = markers.get((zone, name, tile), ())
        if start is None or len(matches) != 1 or start["zoneId"] != matches[0]["zoneId"]:
            raise ValueError(f"missing or ambiguous landmark pair in {zone} / {name}")
        result.append((start, matches[0]))
    return result


def _group(places, index):
    result = {}
    for pair in pairs(places):
        p = pair[index]
        group = result.setdefault(p["zone"], [])
        if p not in group:
            group.append(p)
    return result


def hubs(places):
    """Group only the existing quest hubs for the terrain receipt."""
    return _group(places, 0)


def landmarks(places):
    """Keep both source locations for names shared by multiple markers."""
    return _group(places, 1)


def tiles(places, margin=24):
    """Return the reviewed new tile origins only, in stable X/Z order."""
    if type(margin) is not int or margin != 24:
        raise ValueError("landmark survey requires the reviewed 24-unit margin")
    pairs(places)
    return sorted(({tile for _, _, _, tile in LANDMARKS} | _ADJACENT) - _EXISTING)


def requested_tiles(places, margin=24):
    """Account for withheld origins alongside the paired terrain and objects."""
    return sorted([*tiles(places, margin), *OMITTED])
