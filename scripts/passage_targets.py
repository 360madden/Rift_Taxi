"""Select main-world terrain gaps between explicitly named quest hubs.

pairs(places) preserves both original place identities, including each
endpoint's own zone. hubs(places) groups distinct pins for the survey
receipt, and tiles(places) supplies ordered XZ minima for terrain and
objects. These offline selectors never infer traversable links, portals
or changes of map. No client, asset reads, network or writes.
"""
from scripts.hub_targets import all_hubs


# Two endpoints followed by the additional 256-unit tile or tiles to
# inspect. Existing support reached opposite sides in a two-unit lattice
# search. The proposed gap itself still needs independent swept motion
# checks. An offset approach does not move the named marker.
PASSAGES = (
    (("Gloamwood", "Loggerman's Lift"), ("Gloamwood", "Tearfall Run"), (4096, 2560)),
    (("Gloamwood", "Tearfall Run"), ("Gloamwood", "Gnarlwood Post"), (4864, 2560)),
    (("Gloamwood", "Gloamwood Pines"), ("Gloamwood", "Gnarlwood Post"), (5120, 2816)),
    (("Gloamwood", "Gnarlwood Post"), ("Moonshade Highlands", "Timbervell"), (5376, 2304)),
    (("Moonshade Highlands", "Timbervell"), ("Moonshade Highlands", "Seersage Camp"), (5632, 2048)),
    (("Shimmersand", "Windfury Post"), ("Shimmersand", "Wyrmbane Spire"), (6144, 7168)),
    (("Shimmersand", "Glimmering Light"), ("Shimmersand", "Sandaxle Pit"), (6656, 6656)),
    (("Shimmersand", "Sandaxle Pit"), ("Droughtlands", "Broodwatch Post"), (7168, 6656)),
    (("Shimmersand", "Khaliti Refuge"), ("Shimmersand", "Moonrise Hollow"), (7168, 7168)),
    (("Freemarch", "Eliam Fields"), ("Freemarch", "Knight's Stand"), (6656, 4864)),
    (("Freemarch", "Knight's Stand"), ("Freemarch", "Denegar's Stand"), (6912, 5120), (7168, 5120)),
    (("Freemarch", "Denegar's Stand"), ("Freemarch", "Savage Hill"), (6912, 5376)),
    (("Stillmoor", "Wolfsbane"), ("Stillmoor", "Zareph's Return"), (1792, 2560)),
    (("Scarwood Reach", "Portage Camp"), ("Scarwood Reach", "The Sagespire"), (2816, 3584)),
    (("Iron Pine Peak", "Breaker's Camp"), ("Iron Pine Peak", "Pilgrin's Crossing"), (4096, 1536)),
    (("Iron Pine Peak", "Oathbound Pass"), ("Iron Pine Peak", "Breaker's Camp"), (3840, 1792)),
    (("Scarlet Gorge", "Rocklift"), ("Scarlet Gorge", "Scarwood Lift Base"), (4352, 4096)),
)


def pairs(places):
    """Resolve exact source quest hubs. A missing endpoint blocks the survey."""
    index = {(zone, p["name"]): p for zone, rows in all_hubs(places).items() for p in rows}
    try:
        return [(index[a], index[b]) for a, b, *_ in PASSAGES]
    except KeyError as exc:
        raise ValueError(f"missing passage hub {exc.args[0]}") from exc


def hubs(places):
    """Preserve first encounter order without double-counting a shared end."""
    result = {}
    for pair in pairs(places):
        for p in pair:
            group = result.setdefault(p["zone"], [])
            if p not in group:
                group.append(p)
    return result


def tiles(places, margin=24):
    """Return only the reviewed additions to the existing 24-unit hub survey."""
    if type(margin) is not int or margin != 24:
        raise ValueError("passage survey requires the reviewed 24-unit margin")
    pairs(places)
    return sorted({tile for _, _, *gap in PASSAGES for tile in gap})
