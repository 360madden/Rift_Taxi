# RIFT Taxi — December 5 patch recovery handoff

The [December 6 recovery handoff](PATCH_RECOVERY_HANDOFF_2026-12-06.md) records the newer shared LEGION comparison. It found zero changes across all 266 files and provides the verified cycle pins and replay command. The formal Taxi postcheck documented below belongs to the December 5 capture pair.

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

## Verified current-install recovery (23:54 PHT)

Tested source HEAD `b39bfeb10ad885f95dfa1f60e6a116fab6cb306e` matched origin. Hosted exact-head CI run 47537300081 attempt 1 passed all three jobs in 116 s; Windows 793/793 and both Linux lanes 777 passes plus 16 platform skips each. Installed wheel and configured CLI checks passed. Local CI checkpoint receipt: `artifacts/dec05-ci-b39bfeb.json`. Clean preflight verified 27 evidence files and 793 tests; receipt SHA-256 `a45a74a7d124399ce6b6110ea3cae70e0793031f8e6bfd72d0cf117a07b83dc3`.

LEGION RIFT process 21752 was present at 15:49 UTC. Desktop observation returned DESKTOP_TREE_UNSETTLED; foreground session and live compatibility not qualified. Update Helper 38/38 tests passed. Two fresh installation captures (15:49–15:51 UTC) agreed: 266 unchanged, zero added/removed/modified, executable unchanged. Independent verify_cycle exit 0. Prefix `taxi-20261205-current-01`; after-a SHA `40de8845c5b8fb91604831f23f698f399d896935cc32c67b3ec7ac85daf0703b`, after-b SHA `fae7b93a96ba6d9e1a2ad71edc9078c122a7a108a7ef0c5a9cfeedc05fa4cba2`, consistency SHA `9a3e7c302a2c2f0b51324ac269d5e26eab4316357c07131964ddd8f0ec936a41`, changes SHA `067d5d4333c3f2b535b0e4edecaf7eae20a0d1c888bdb89e81f25b0bcd170861`. This is a current-install comparison, not confirmation of publisher patch delivery or updater completion.

Formal Taxi postcheck exit 0, 793 tests, no-content-change, independent verifier confirmed 29 evidence files. Receipt `artifacts/patch-check-post-20261205-current-01/receipt.json`, SHA-256 `b9fe36467469d1f6835bc1d6cc72dc2dd4dc483b3a5d14489103f6ba6dcf0753`. Original pinned source-world catalog re-opened with both route scopes separately: accepted 35 edges/26.105297766896133 source units, leg-2 15 edges/15.293361390774125 units; blocking the first edge correctly refused both routes. Reports retained at `artifacts/dec05-world-review-smoke-01/`. No production input, physical route clearance, game restart, sibling source modification or new-build compatibility claim. No Taxi source changes warranted by the current file comparison. Keep live qualification pending; repeat the capture cycle if a new client is delivered.
