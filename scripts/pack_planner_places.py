"""Pack static EnKai place markers for one private Taxi world map.

From the Taxi root run python -B scripts/pack_planner_places.py ADDONS
with the directory containing the nkDebug and nkTextureViewer addon copies.
Only their pinned Libs/EnKai/map/zone.lua files are read, as text. No Lua
runs and no client is required. Writes only a new ignored places.json in
artifacts/route-planner. Markers support map search, never route admission.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
from statistics import median


OUTPUT = Path(__file__).resolve().parents[1] / "artifacts/route-planner/places.json"
SOURCES = {
    "nkDebug": "f244ff436bc9ba9c2ecbd2e43394f7013e7900965fe00f100b6308511b1c3af1",
    "nkTextureViewer": "0643f5db5de8adff868c791e24f63994a0b1593f1d50fad46bddce3d37621bf3",
}

# These narrow patterns target the two reviewed literal tables only.
# The same numeric coordinates recur on other maps and in instances.
ZONE = re.compile(
    r"\['(z[0-9A-F]{16})'\]\s*=\s*\{.*?\bEN\s*=\s*'([^']+)',"
    r".*?\btype\s*=\s*'world',\s*map\s*=\s*'world1'"
)
GROUP = re.compile(r"^\s*(z[0-9A-F]{16})\s*=\s*\{")
POINT = re.compile(
    r'\["(z[0-9A-F]{16})poi(\d+)"\]\s*=\s*\{\s*coordX\s*=\s*(\d+),'
    r'\s*coordZ\s*=\s*(\d+),.*?\bEN\s*=\s*"([^"]*)",'
    r'.*?\btype\s*=\s*"POI\.([A-Z]+)"'
)


def markers(text: str):
    """Extract directly labeled X/Z source units with their map and role.

    Ignore keys without English labels. A reused marker ID or an entry
    filed under a different zone would make the search result ambiguous.
    """
    zones = dict(ZONE.findall(text))
    group = None
    result = {}
    for line in text.splitlines():
        if header := GROUP.match(line):
            group = header[1]
        if group not in zones or not (point := POINT.search(line)):
            continue
        zone_id, key, x, z, name, kind = point.groups()
        if zone_id != group or (zone_id, key) in result:
            raise ValueError("inconsistent place identity")
        if name.strip():
            result[zone_id, key] = (zones[zone_id], name, int(x), int(z), kind.lower())
    return result


def places(first, second):
    """Cross-check both copies and compute approximate search centers.

    Calculate each zone's coordinate-wise median before removing markers
    shared between a city and its neighboring zone. A center is a viewport
    hint, with no assertion about zone boundaries or a suitable landing.
    """
    if not first or first != second:
        raise ValueError("place sources disagree or have no world markers")
    groups = defaultdict(list)
    unique = {}
    for (zone_id, _), (zone, name, x, z, kind) in first.items():
        groups[zone, zone_id].append((x, z))
        # Retain separate portal and settlement markers with the same name.
        # For an identical city pin the city's own zone label takes priority.
        key = name, x, z, kind
        if key not in unique or zone == name:
            unique[key] = dict(name=name, x=x, z=z, zone=zone, zoneId=zone_id, kind=kind)

    output = list(unique.values())
    for (zone, zone_id), points in groups.items():
        x, z = map(median, zip(*points))
        output.append(dict(name=zone, x=x, z=z, zone=zone, zoneId=zone_id,
                           kind="zone", approximate=True))
    return sorted(output, key=lambda p: (p["name"].casefold(), p["kind"], p["x"], p["z"]))


def pack(addons: Path):
    """Verify each source prior to text parsing and require the reviewed counts."""
    sources = []
    for addon, expected in SOURCES.items():
        path = addons / addon / "Libs/EnKai/map/zone.lua"
        with path.open("rb") as stream:
            data = stream.read(256 * 1024)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"unexpected {addon} place file")
        sources.append(markers(data.decode("utf-8-sig")))
    result = places(*sources)
    if len(sources[0]) != 231 or len(result) != 243 or sum(p["kind"] == "zone" for p in result) != 14:
        raise ValueError("incomplete place inventory")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addons", type=Path)
    args = parser.parse_args()
    try:
        if OUTPUT.parent.resolve() != OUTPUT.parent or OUTPUT.is_symlink():
            raise ValueError("redirected planner output")
        rows = pack(args.addons)
        data = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        with OUTPUT.open("xb") as stream:
            stream.write(data)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Planner places refused: {exc}\n")
    print(OUTPUT, len(rows), hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
