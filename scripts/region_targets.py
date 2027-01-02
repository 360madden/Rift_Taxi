"""Select a second private survey from the offline planner's real place rows.

hubs(places) keeps exact source identity and XZ. tiles(places) selects new
terrain for four regions and Meridian. city_tiles(places) lists the existing
Watch terrain underneath Sanctum for separate object review. No files are
read or written here. These lines select areas, never gameplay objectives,
guaranteed connections or certified paths between the named pins.
"""
from scripts.adventure_targets import resolve_places, tiles_for_hubs


# Short chains of distinct hubs minimize the footprint of each survey. In
# Iron Pine Peak this chain keeps the 24-unit margin within three tiles.
# Both cities have separate questhub and portal rows with the same name.
REGIONS = {
    "Iron Pine Peak": ("Defender's Stand", "Whitefall", "Oathbound Pass"),
    "Droughtlands": ("Brigand's Bluff", "Hunter's Camp", "Fallback"),
    "Scarlet Gorge": ("Crimson Wash", "Grove Lift", "Rocklift"),
    "Moonshade Highlands": ("Reclaimer's Hold", "Stonemason's Watch", "Seersage Camp"),
}


def hubs(places):
    """Return the original three hub rows per region and two rows per city."""
    wanted = {zone: [("questhub", name) for name in names] for zone, names in REGIONS.items()}
    for zone in ("Meridian", "Sanctum"):
        wanted[zone] = [("questhub", zone), ("portal", zone)]
    sites = resolve_places(places, wanted)
    known = set()
    for zone, rows in sites.items():
        key = rows[0].get("zoneId")
        if (not isinstance(key, str) or not key.strip() or key in known
                or any(p.get("zoneId") != key for p in rows)):
            raise ValueError(f"ambiguous region identity for {zone}")
        known.add(key)
    return sites


def tiles(places, margin=24):
    """Return hub-first XZ minima for new terrain only. Sanctum already has a grid."""
    selected = hubs(places)
    del selected["Sanctum"]
    return tiles_for_hubs(selected, margin)


def city_tiles(places):
    """Return the original Watch tiles touched by the Sanctum hub and portal."""
    return tiles_for_hubs({"Sanctum": hubs(places)["Sanctum"]}, margin=24)
