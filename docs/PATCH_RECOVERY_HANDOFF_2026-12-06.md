# December 6 patch recovery handoff

**LEGION · December 6, 2026 · 01:31 SGT.** The shared December 6 disk comparison found **266 unchanged files and zero additions, removals or modifications**. Each of the two inventories covered 26,754,214,661 bytes. Both agreed with each other and with the pinned December 5 baseline. The installed `manifest64.txt` reports `STABLE-1-1179-a-1256672`. The executable SHA-256 remains `df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01`.

## Evidence and ownership

- Update Helper independently reproduced the two comparisons and verified their links. This handoff re-ran `verify_cycle.py` successfully against the same saved files. The capture window was 01:31:10–01:31:57 SGT. The private originals are in `C:\work\Update Helper` with prefix `patch-20261206-legion-01`.
- RiftWorld commit `f91d0099b81c377099f6c5c4309a0a5be5006f11` added a dated profile and `--cycle-prefix` for replaying the shared receipts. Its planner verified five private backup files and reported zero affected RiftWorld dependencies. The exact committed source passed 335/335 portable tests. The retained Watch geometry reopened and the historical pillar replay passed 22/22. Local upstream record is `C:\work\RiftWorld\PRE-UPDATE-RIFT-2026-12-05-LEGION.md`.
- The latest formal Taxi postcheck recorded for this recovery remains the [December 5 Taxi receipt](PATCH_RECOVERY_2026-12-05.md#verified-current-install-recovery-2354-pht). It passed 793 tests and independently verified 29 evidence files against its earlier capture pair. The December 6 shared comparison is a separate disk checkpoint. Taxi did not run another postcheck or live qualification for this handoff.

| Evidence file in Update Helper | SHA-256 |
| --- | --- |
| `before-20261205-legion-01.json` | `1c1e4333f54e3b82c1c2498aa1e1a973ed655ed456b1a51aa008cc8aa3f5d93c` |
| `patch-20261206-legion-01-after-a.json` | `23ccb21dcc5c78881200182ccd5667482f495fe837ebce36f03850fdd0ac275f` |
| `patch-20261206-legion-01-after-b.json` | `1b0e60571237551f66520c3908de7a1c02036bd43ea1e5380ae94b3a56184fa8` |
| `patch-20261206-legion-01-consistency.json` | `d4e6e2dba3cf8bbf54ea37dd4c5f055a294233042b75d1cfb021606624d6dcbd` |
| `patch-20261206-legion-01-changes.json` | `fe10334a3fc33e7dcce7b7c82c4c39d111bfe2d562a2178e7c1a7adb006303b1` |
| `patch-20261206-legion-01-summary.md` | `e7116898c4fad4f01a1490e20a9c1b2c7f8d0c64512162011961d7b9319b7d2b` |

## Resume on LEGION

To recheck the saved cycle without scanning the installation, run from Update Helper on LEGION.

```powershell
Set-Location -LiteralPath 'C:\work\Update Helper'
python -B verify_cycle.py --before before-20261205-legion-01.json `
  --prefix patch-20261206-legion-01 --expected-evidence-host LEGION `
  --expected-before-sha256 1c1e4333f54e3b82c1c2498aa1e1a973ed655ed456b1a51aa008cc8aa3f5d93c
```

The unchanged files call for no patch-driven Taxi source or route-package rebuild. Continue from the [current Taxi handoff](HANDOFF_CURRENT.md) with fresh identity for any new live observation. **Production navigation remains disarmed.** The disk evidence leaves server update status, current live movement, route clearance and M1 admission open.

If a later update changes the installation, use one new shared capture pair and the [Taxi recovery sequence](PATCH_RECOVERY_2026-12-05.md#recovery-sequence-after-updater-completion). Keep raw receipts and game files local. Review changed asset provenance before reusing route packages and requalify any affected build-specific reader before live use.
