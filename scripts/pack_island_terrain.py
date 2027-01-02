"""Export private Ember Isle terrain beside the existing world surveys.

Use python -B -m scripts.pack_island_terrain WORLD INSTALL with the
build-1182 inputs used by pack_adventure_terrain. Add --verify to rebuild
and compare. This layer contains ground only. It cannot supply a deck or
establish collision, passability or current adventure objectives.
"""
from scripts import island_targets, pack_adventure_terrain as terrain


OUTPUT = terrain.LAYERS / "islands/terrain/terrain.json"
SCHEMA = "taxi.island-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
PAYLOADS = "585b91fc37cb35d8388cfa0af37d43c55d850e5f06cffd4786d1b0079b34fb5f"
GRIDS = "45b4a10a860e01e0314418bd63e88792b9c12d78730665e692289f985264ee5f"


def pack(world, install, scratch):
    """Recheck the ordered payloads and masked grids with the pinned reader."""
    return terrain.pack_survey(world, install, scratch, island_targets, SCHEMA, PAYLOADS, GRIDS)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
