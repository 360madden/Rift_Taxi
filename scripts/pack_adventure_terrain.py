"""Prepare private build 1182 terrain beneath the offline adventure examples.

From Taxi with Python and the .NET host available, run
python -B -m scripts.pack_adventure_terrain WORLD INSTALL
where WORLD is the RiftWorld checkout with its existing RiftAssetDumper
build, and INSTALL contains assets64.manifest and Assets. Append --verify
to regenerate and compare the existing pack. Only the new ignored
artifacts/route-planner/adventure/terrain/terrain.json persists.

This is an authoring adapter for RiftWorld's retained terrain workflow
(TOOLS-WORKFLOW.md). It stages exact reader copies in private scratch space.
The planner needs only JSON. No builds, sibling writes, network, live process
or game input. Render triangles describe ground, including submerged ground.
They cannot establish walkability, collision, structure decks or water levels.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace

from rift_taxi.contracts import _read_bounded, _strict_json
from scripts import adventure_targets
from scripts.pack_planner_geometry import diagonal_counts, terrain_grid, terrain_mesh


LAYERS = Path(__file__).resolve().parents[1] / "artifacts/route-planner"
OUTPUT = LAYERS / "adventure/terrain/terrain.json"
SCHEMA = "taxi.adventure-terrain/1"
PLACES = "d71079292f6fc58534cf4de331971b74f04dac620a6ae5f25c6044b95c97d21a"
MANIFEST = "972b5765ec2228a1040ff06001b81d8f2be5577319c9c0ace481f4e629f6e66a"
# Ordered [xMin, zMin, unpacked SHA-256] rows bind the exact 48 NIFs, including
# source selection and order. A changed archive cannot silently change a pack.
PAYLOADS = "97dbbab7912d3cb14ddac1228c0eb379ecd0d8c743a8fd2aca85cc5832c05c3c"
GRIDS = "85359751e34a4818443848e4b014aff227a40c3e874c7587914c1e5664f7dde7"

# Include transitive imports and the .NET host configuration. Never put the
# original checkout or its package caches on the authoring process search path.
READERS = {
    "tools/audit_silverwood_hkx_payloads.py": "0b4cb02f76d45acd84cd5aa6ad87d1ec4751499440c0602dc1408c7dc3877bfd",
    "tools/retained_archive_asset.py": "9ed48800506d24093badd8936129f7495aaf05f269235e5733d7bdd47829ab2d",
    "tools/retained_terrain_nif.py": "91c8f4f6a621dc2b2f6e1d5127a6b2cdae652c2783306f60c644ec9a0ab592dc",
    "tools/probe_silverwood_terrain.py": "7c03583150453433e3ea6879e8dcb086ccd8d73333d07e4b2f1ef4b71af3ce80",
    "tools/nav_patch.py": "ad8dd13cd028a326f39f66933d26c244fca59d90fd3ab950ed7d51b9c8977b59",
    "RiftAssetDumper.dll": "e204d61a74ea7e7fafe82f41ad1c80b1b3f68ce581b629ab54f651a3e6679239",
    "SharpCompress.dll": "1fd27d0e5f5fc2bedbd04c26760210030486755825b88f62e40da21f347f9744",
    "RiftAssetDumper.runtimeconfig.json": "3c0bf772b95c93363a0a14e5df78e4ec408c90f04cb7103205af97b2d276fab0",
    "RiftAssetDumper.deps.json": "01d2d65449ca99822edd501633f722536b15316f279ba757c27a7397fe7b6f4e",
}


def _raw(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()


def _digest(value):
    return hashlib.sha256(_raw(value)).hexdigest()


def _pinned(path, expected):
    """Hash and consume the same bounded snapshot of a reader or place layer."""
    raw = _read_bounded(path, 8 * 1024 * 1024, path.name)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed source {path.name}")
    return raw


@contextmanager
def _readers(world, scratch):
    """Load only staged upstream files, confined to a temporary tools package."""
    if any(k == "tools" or k.startswith("tools.") for k in sys.modules):
        raise ValueError("use a fresh Python process for terrain authoring")
    (scratch / "tools").mkdir()
    for name, pin in READERS.items():
        base = world if name.startswith("tools/") else world / "cache/RiftAssetDumper-build"
        with (scratch / name).open("xb") as stream:
            stream.write(_pinned(base / name, pin))
    package = ModuleType("tools")
    package.__path__ = [str(scratch / "tools")]
    sys.modules["tools"] = package
    try:
        from tools import audit_silverwood_hkx_payloads, retained_archive_asset
        from tools import probe_silverwood_terrain, retained_terrain_nif

        # Some tiles store both streams with cloning=0. The upstream stream
        # reader accepts that profile explicitly. Use a second module instance
        # so mainland workers retain cloning=1. No byte edits or loose fallback.
        spec = retained_terrain_nif.__spec__
        ember = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ember)
        ember._stream = partial(ember._stream, cloning=0)
        yield SimpleNamespace(
            manifest=audit_silverwood_hkx_payloads.read_manifest,
            asset=retained_archive_asset, crop=probe_silverwood_terrain.crop_cell,
            mainland=retained_terrain_nif.decode_terrain_nif, ember=ember.decode_terrain_nif)
    finally:
        for name in list(sys.modules):
            if name == "tools" or name.startswith("tools."):
                del sys.modules[name]


def _grid(origin, vertices, faces, degenerate):
    """Pack a cropped upstream mesh without inferring faces at missing slots.

    Use the same OBJ interface as the planner's original Watch exports.
    The upstream crop excludes zero-area faces and unreferenced vertices.
    Keep adjacent tiles independent even if their shared heights differ.
    """
    x, z = origin
    if (not faces or len(faces) + degenerate != 2 * 128**2
            or any(not (x <= a <= x+256 and z <= c <= z+256) for a, _, c in vertices)):
        raise ValueError(f"incomplete or misplaced source at {origin}")
    obj = "".join(f"v {a} {b} {c}\n" for a, b, c in vertices)
    obj += "".join(f"f {a+1} {b+1} {c+1}\n" for a, b, c in faces)
    heights, cells = terrain_mesh(obj.encode())
    grid = terrain_grid(heights, cells, x, z, 129, 129)
    counts = diagonal_counts(grid, cells)
    if counts["partial"] + 2 * counts["empty"] != degenerate:
        raise ValueError(f"inconsistent masked cell count at {origin}")
    return grid, counts


def _tile(origin, *, reader, install, manifest, table, scratch, dotnet):
    """Select the original mainland logical name and reviewed stream profile."""
    x, z = origin
    name = f"world_terrain_{x}_{z}.nif"
    # Farhall, Scarwood Lift Summit and Moonrise Hollow use the same
    # cloning=0 descriptor as the original Ember Isle tiles. Select only
    # reviewed origins. Do not retry failed decoding with another profile.
    alternate = (12288 <= x <= 13312 and 2816 <= z <= 4096) or origin in (
        (13312, 2560), (4096, 4096), (7168, 7424))
    return _read_grid(origin, name, alternate, reader=reader, install=install, manifest=manifest,
                      table=table, scratch=scratch, dotnet=dotnet)


def _read_grid(origin, name, alternate, *, reader, install, manifest, table, scratch, dotnet):
    """Run the two bounded static commands for one author-selected tile.

    The world prefix and stream profile belong to the pinned survey. The
    same XZ values on a different map must never silently select this mesh.
    """
    x, z = origin
    row = reader.asset.find_manifest_entry(name, table)
    # The extraction and header probe have independent source selectors.
    # RiftWorld validates both against the manifest and actual payload bytes.
    with TemporaryDirectory(dir=scratch) as temp:
        work = Path(temp)
        probe_path = work / "probe.json"
        for verb, args in (("probe-nif", ["--out", probe_path]),
                           ("extract-archives", ["--max-total", "1", "--out", work / "raw"])):
            subprocess.run([dotnet, "--roll-forward", "Major", scratch / "RiftAssetDumper.dll",
                            verb, "--root", install, "--id", row["idPrefix"], *args],
                           cwd=work, stdout=subprocess.DEVNULL, check=True, timeout=60)
        payload, source = reader.asset.read_retained_asset(
            name, manifest, table, work / "raw/extract-report.json")
        probe, _ = reader.asset.read_bound_nif_probe(probe_path, source)
    decode = reader.ember if alternate else reader.mainland
    local, triangles, decoded = decode(payload, probe, x, z)
    vertices, faces = reader.crop(local, triangles, x, z, x, z, 256)
    degenerate = decoded["grid"]["degenerateTriangleCount"]
    grid, counts = _grid(origin, vertices, faces, degenerate)
    receipt = dict(xMin=x, zMin=z, logicalName=name, manifestIndex=row["index"],
                   archive=source["archive"], archiveEntry=source["archiveEntry"],
                   payloadSha256=source["payloadSha256"].lower(), gridSha256=_digest(grid),
                   triangles=len(faces), degenerate=degenerate, partial=counts["partial"],
                   empty=counts["empty"], streamCloning=0 if alternate else 1)
    return grid, receipt


def _package(results, zones, schema, payloads_sha, grids_sha, *, omissions=None):
    """Admit only the complete reviewed survey and preserve its limits."""
    grids, receipts = zip(*results)
    sources = [[r["xMin"], r["zMin"], r["payloadSha256"]] for r in receipts]
    if _digest(sources) != payloads_sha or _digest(grids) != grids_sha:
        raise ValueError("tile source set or packed terrain changed")
    provenance = dict(
        source="RiftWorld", frame="rift-source-xyz", yUp=True, zFlipped=False,
        build="STABLE-1-1182-a-1256710", manifestSha256=MANIFEST, placesSha256=PLACES,
        readerSha256=READERS, payloadsSha256=payloads_sha, gridsSha256=grids_sha,
        tileSize=256, margin=24, terrainHeightDecimals=4, zones=zones, tiles=receipts,
        limits=["Render surface only. Missing or partial cells are unknown.",
                "No water, structure floor, clearance or physical traversal qualification."],
        offlineOnly=True, worldCollisionVerified=False, navigationQualified=False,
        executionEligible=False, STOP=True)
    if omissions:
        if any((x, z) in omissions for x, z, _ in sources):
            raise ValueError("omitted tile cannot supply terrain")
        provenance["omittedTiles"] = [dict(tileXZ=list(tile), reason=reason)
                                      for tile, reason in sorted(omissions.items())]
    return _raw(dict(schema=schema, terrain=grids, provenance=provenance))


def pack_survey(world, install, scratch, targets, schema, payloads_sha, grids_sha, *, omissions=None):
    """Build one pinned survey in a fresh scratch directory.

    Each entry point supplies its own place selector, schema and digests.
    All must pass the same reader, build and triangle checks.
    """
    places = _strict_json(_pinned(LAYERS / "places.json", PLACES), "private places")
    origins = targets.tiles(places, margin=24)
    if omissions and sorted([*origins, *omissions]) != targets.requested_tiles(places, margin=24):
        raise ValueError("survey exclusions differ from requested tiles")
    zones = {zone: rows[0]["zoneId"] for zone, rows in targets.hubs(places).items()}
    dotnet = shutil.which("dotnet")
    if not dotnet:
        raise ValueError("the .NET host is required for static archive reading")
    with _readers(world, scratch) as reader:
        manifest, table = reader.manifest(install / "assets64.manifest")
        if manifest["sha256"].lower() != MANIFEST:
            raise ValueError("expected the build 1182 manifest")
        load = partial(_tile, reader=reader, install=install.resolve(), manifest=manifest,
                       table=table, scratch=scratch, dotnet=dotnet)
        # Each independent worker gets a new private folder. Preserve the
        # selector's reviewed order regardless of completion time.
        with ThreadPoolExecutor(max_workers=2) as pool:
            return _package(pool.map(load, origins), zones, schema, payloads_sha, grids_sha,
                            omissions=omissions)


def pack(world, install, scratch):
    """Build only the adventure survey. Its original bytes must stay stable."""
    return pack_survey(world, install, scratch, adventure_targets, SCHEMA, PAYLOADS, GRIDS)


def run_cli(description, output, build):
    """Create or recheck one fixed private destination without replacing any layer."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("world", type=Path)
    parser.add_argument("install", type=Path)
    parser.add_argument("--verify", action="store_true", help="rebuild and compare without replacing")
    args = parser.parse_args()
    try:
        if output.resolve() != output or output.is_symlink():
            raise ValueError("redirected terrain output")
        if output.exists() != args.verify:
            raise ValueError("use --verify for an existing terrain pack only")
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as temp:
            raw = build(args.world, args.install, Path(temp))
        if args.verify:
            if _read_bounded(output, 16 * 1024 * 1024, "terrain pack") != raw:
                raise ValueError("existing terrain pack differs")
        else:
            with output.open("xb") as stream:
                stream.write(raw)
    except (OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Terrain refused: {exc}\n")
    print(output, len(raw), hashlib.sha256(raw).hexdigest())


def main():
    run_cli(__doc__, OUTPUT, pack)


if __name__ == "__main__":
    main()
