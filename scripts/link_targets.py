"""Select the extra private tiles between and beside earlier offline surveys.

hubs(places) returns the original questhub rows by zone. tiles(places) gives
new XZ minima in the order shared by the terrain and object receipts. The
planner must still check each leg in both directions. A continuous terrain
survey does not establish collision clearance or a change of zone. No game
access, third-party imports, file reads or writes.
"""
from scripts.adventure_targets import resolve_places


# "Meridian" here is specifically the quest hub listed in Freemarch. The
# capital's identically named hub and portal belong to the regions survey.
LINKS = {
    "Silverwood": ("Marsh House", "Silver Landing"),
    "Shimmersand": ("Fortune's Shore", "Nomad's Furnace"),
    "Freemarch": ("King's Retreat", "Eliam Fields", "Meridian"),
    "Stonefield": ("Quarrystone Base Camp", "Coterie Camp"),
    "Gloamwood": ("Silkweb Outpost", "Gnarlwood Post"),
}

# These surveyed extensions include alternatives outside a straight line
# between pins. Existing support remains with its original terrain owner.
# Keep order stable because each independently pinned package uses it.
_NEW = {
    # Fill the east-west gap to the Watch and include the southern shore.
    "Silverwood": ((6656, 3072), (6656, 3328), (6912, 3328)),
    # Both southern tiles are needed to get around the Great Lake slopes.
    "Shimmersand": ((6400, 7168), (6656, 7168)),
    # Include the approach to Meridian and both sides of Eliam Fields.
    "Freemarch": ((6144, 4608), (6144, 4864), (5888, 4864), (6400, 4608), (6400, 4864)),
    # The 24-unit margin at Coterie Camp reaches the next tile boundary.
    "Stonefield": ((5632, 4864), (5632, 5120)),
    # The eastern detour reaches the bank near Quicksilver College. Keep
    # both named ends in Gloamwood, even when probing this wider corridor.
    "Gloamwood": ((5632, 2560), (5632, 2816)),
}


def hubs(places):
    """Resolve only exact quest hubs and require one distinct ID per zone."""
    sites = resolve_places(places, {zone: [("questhub", name) for name in names]
                                    for zone, names in LINKS.items()})
    known = set()
    for zone, rows in sites.items():
        key = rows[0].get("zoneId")
        if (not isinstance(key, str) or not key.strip() or key in known
                or any(row.get("zoneId") != key for row in rows)):
            raise ValueError(f"ambiguous link zone identity for {zone}")
        known.add(key)
    return sites


def tiles(places, margin=24):
    """Return the reviewed additions only. Other margins need a new survey."""
    if type(margin) is not int or margin != 24:
        raise ValueError("link survey requires the reviewed 24-unit margin")
    return [tile for zone in hubs(places) for tile in _NEW[zone]]
