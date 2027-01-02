"""Build the private offline terrain extensions for five earlier surveys.

Run python -B -m scripts.pack_link_terrain WORLD INSTALL from Taxi with the
same pinned build-1182 inputs as pack_adventure_terrain. The shared static
readers write a new pack under artifacts/route-planner/links/terrain. Use
--verify to re-read and compare instead. No edits to the earlier packages,
live game access, collision qualification or promises of connected routes.
"""
from scripts import link_targets, pack_adventure_terrain as terrain


OUTPUT = terrain.LAYERS / "links/terrain/terrain.json"
SCHEMA = "taxi.link-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
# Pin both the ordered source tile payloads and unblended 2-unit grids.
PAYLOADS = "23fadfb3bd71dde19004c553c46ebcd566b5a8d0131f89a0e1d38831604aab97"
GRIDS = "d7fee99885f750323be424c1ebb6c71f243debdb02471e49d2f03b7b75798535"


def pack(world, install, scratch):
    """Apply the same source, parity and missing-cell checks to the new tiles."""
    return terrain.pack_survey(world, install, scratch, link_targets, SCHEMA, PAYLOADS, GRIDS)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
