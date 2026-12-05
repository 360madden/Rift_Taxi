# RIFT Taxi — December 5 patch recovery handoff

## Pre-recovery checkpoint (2026-12-05 23:30 PHT)

Host verified by socket hostname: LEGION. Branch `research/journey-automation-reporting`; local HEAD and independently queried origin branch both `dc22fe5f41b9213516d77b1a6bf0b0bc8ceecda2`. Working tree contains pre-existing modifications to `pyproject.toml`, `rift_taxi/local_taxi.py` and untracked `rift_taxi/world_route_graph.py`, `tests/test_world_route_graph.py`. All four byte-for-byte copies and SHA-256 inventory preserved under ignored `artifacts/dec05-prepatch-wip-01/`. Do not reset, overwrite or treat as reviewed/published code. `git diff --check` exited zero.

Update Helper manifest `../Update Helper/before-20261205-legion-01.json`, SHA-256 `1c1e4333f54e3b82c1c2498aa1e1a973ed655ed456b1a51aa008cc8aa3f5d93c`, verified exit 0; LEGION, phase before, complete, 266 files / 26754214661 bytes, capture 15:15:37–15:16:46 UTC. Executable SHA-256 `df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01`. Fresh individual executable hash at approximately 15:30 UTC matched with unchanged file size and mtime during read. This is not a full post-patch capture or proof the updater has completed.

Full working-tree regression: Python 3.14.10, `python -B -m unittest discover -s tests -v`, 793 tests, 85.780 s, OK, exit 0 (job `taxi-dec05-offline-regression-01`). Doctor exit 0, offline-replay-ready, gameInputEnabled=false, nativeCandidateQualifiedForMovement=false, publicZoneIdAndWorldInstanceQualified=false. No live input or live actor qualification. No exact-head hosted CI claim for the dirty working tree.

## Recovery sequence after updater completion

1. Confirm updater completion; do not infer it from one executable hash. Use existing Update Helper `post_patch.py` with the new pinned before manifest, `--expected-host LEGION`, unique `--prefix patch-20261205-legion-01`, and `--expected-before-sha256` set to the manifest hash above. Independently verify the resulting bundle with `verify_cycle.py` and the corresponding expected evidence host and before hash. Consult `PATCH_RECOVERY_2026-11-24.md` for established command contracts; use a fresh prefix if any attempt fails.
2. Preserve original reports. Review existing WIP and reconcile/commit only after review, or validate an isolated clean checkout; do not bypass the clean-checkout gate in `rift_taxi.patch_check`. Run that gate using the same before pin and two after manifests, unique run ID, expected host LEGION and minimum test floor 793 if the new graph work is included. Verify the resulting saved receipt independently.
3. If executable changed, invalidate previous build-specific physical qualification. If assets changed, review route-package provenance with RiftWorld as a read-only reference. If no content changed, still require new session qualification. Never reuse old process/actor/zone identity or assume live readiness from offline checks.
4. Preserve production navigation disarmed until existing M1 acceptance gates have been met. No game restart, sibling source changes, or live input performed in this checkpoint.

Status: preparation verified; full post-patch capture pending actual updater completion; clean-checkout receipt and hosted validation pending. No new game build compatibility claim.

## Local source reconciliation (23:36 PHT)

Committed all four preserved source files unchanged as `18fa2dca2bb133fb21f08dd4a96b806664541016`. Rechecked all four SHA-256 hashes against the regression backup; five focused graph tests passed, module CLI help and entry-point configuration verified. Graph remains offline review only. Local packaging build dependencies (setuptools/wheel) are absent; installed-wheel and hosted validation remain pending. The documentation checkpoint is separate. The clean-checkout recovery gate must still be run after independently verified post-patch captures.
