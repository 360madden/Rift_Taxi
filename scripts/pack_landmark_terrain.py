"""Pack the 20 private terrain tiles around named outdoor landmarks.

Run python -B -m scripts.pack_landmark_terrain WORLD INSTALL with the
build-1182 inputs used by pack_adventure_terrain. The single output stays
under artifacts/route-planner/landmarks/terrain. Pass --verify to rebuild
and compare. No instance, objective, obstacle or traversal claims.
"""
from scripts import landmark_targets, pack_adventure_terrain as terrain


OUTPUT = terrain.LAYERS / "landmarks/terrain/terrain.json"
SCHEMA = "taxi.landmark-terrain/1"
MANIFEST = terrain.MANIFEST
PLACES = terrain.PLACES
PAYLOADS = "9a6144c586b3cd2d8b88a394a78ba7476dbaea99adf007bd938f4a7fcf151f0d"
GRIDS = "f5d09522eea3eb3f6f4864c6ceab365a2574f105f943cda2fa978b6946266418"


def pack(world, install, scratch):
    """Use the same pinned source and geometry checks for the new cells."""
    return terrain.pack_survey(world, install, scratch, landmark_targets, SCHEMA, PAYLOADS, GRIDS,
                               omissions=landmark_targets.OMITTED)


def main():
    terrain.run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
