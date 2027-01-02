"""Pack the 18 private terrain tiles between existing quest hub surveys.

Run python -B -m scripts.pack_passage_terrain WORLD INSTALL using the same
build-1182 inputs as pack_adventure_terrain. Writes one new ignored file
under artifacts/route-planner/passages/terrain. Use --verify to compare
an independent replay. No game access, collision or traversal claims.
"""
from scripts import pack_adventure_terrain as terrain, passage_targets


OUTPUT = terrain.LAYERS / "passages/terrain/terrain.json"
SCHEMA = "taxi.passage-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
# Ordered original payload digests and the resulting unblended grid array.
PAYLOADS = "63917b2fdeadefd0565998b755e79ba83a59c1487053477a1d502573ed654131"
GRIDS = "20dbf909e85c7c7074a7172ba9126b73f874cbad2b186eb4e6017804256f3a12"


def pack(world, install, scratch):
    """Apply the existing build, stream, triangle and masked-cell checks."""
    return terrain.pack_survey(world, install, scratch, passage_targets, SCHEMA, PAYLOADS, GRIDS)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
