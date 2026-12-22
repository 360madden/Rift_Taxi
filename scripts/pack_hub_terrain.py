"""Build the private terrain around the remaining main-world quest hubs.

Run python -B -m scripts.pack_hub_terrain WORLD INSTALL with the same pinned
build-1182 readers and assets as pack_adventure_terrain. Writes one new file
under artifacts/route-planner/hubs/terrain, or checks it with --verify.
The source reader rejects the terrain north of Radiant Guard. Its whole
margin tile is explicitly excluded from this pack. No live game access,
changes to previous data, collision or connected-route guarantees.
"""
from scripts import hub_targets, pack_adventure_terrain as terrain


OUTPUT = terrain.LAYERS / "hubs/terrain/terrain.json"
SCHEMA = "taxi.hub-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
# These hashes bind only accepted source payloads and grids in sorted XZ
# order. The separate list of omissions identifies the unsupported area.
PAYLOADS = "0bcb2613947cb5243143bdefb10290191e30bb4ac9891b4670d8fc7c77c7fb4f"
GRIDS = "ca21cc4cf501e593fc0c0e4b179fce25139d03d15d771b059479c3bb236db678"


def pack(world, install, scratch):
    """Require all reviewed terrain and account for every omitted tile."""
    return terrain.pack_survey(world, install, scratch, hub_targets, SCHEMA, PAYLOADS, GRIDS,
                               omissions=hub_targets.OMITTED)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
