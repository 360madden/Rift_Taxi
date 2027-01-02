"""Build the supplemental private region terrain pack on build 1182.

Run python -B -m scripts.pack_region_terrain WORLD INSTALL from Taxi, with
the same RiftWorld and installation inputs as pack_adventure_terrain. Use
--verify to re-read the static assets and compare the saved bytes. The
shared authoring adapter stages only pinned readers and writes one new file
under the ignored artifacts/route-planner/regions/terrain directory.

The six place groups include Sanctum. Its four terrain tiles already reside
in geometry-extended.json, so this pack adds only the 23 new tiles. No live
game access. Mesh heights alone cannot determine floors or collision.
"""
from scripts import pack_adventure_terrain as terrain, region_targets


OUTPUT = terrain.LAYERS / "regions/terrain/terrain.json"
SCHEMA = "taxi.region-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
# Ordered [xMin,zMin,payload SHA-256] rows and compact terrain array,
# independently pinned to the additional survey. Never extend the original
# adventure pack in place or combine grids by copying shared edge heights.
PAYLOADS = "948779ddd61be44efb868f3f4849bc050776c7bea9906064f1570a4ac931f618"
GRIDS = "611be658adbbcdd5eea5a5acc269fac5e29133d8df3a6cfaf3bf8729fa5338eb"


def pack(world, install, scratch):
    """Admit the complete region survey through the original triangle checks."""
    return terrain.pack_survey(world, install, scratch, region_targets, SCHEMA, PAYLOADS, GRIDS)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
