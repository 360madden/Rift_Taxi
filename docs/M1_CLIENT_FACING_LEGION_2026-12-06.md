# M1 client-facing direction on LEGION

December 6, 2026, 16:33 SGT. The tested RIFT executable is build 1179, SHA-256 `df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01`.

## What the client uses for facing

The build-1179 client resolves the selected entity's position component using selector RVA `0x2F698A0`. Its forward-vector getter reads floats at component offsets `+0x68`, `+0x74` and `+0x80`, the third column of the primary matrix starting at `+0x60`. The target-facing check at RVA `0x4A3A00` uses this vector in a dot product with the target-to-caster displacement. Its branches reject the wrong half-space for a front or behind requirement. The caster-facing checks use the corresponding caster-to-target direction. The selected error codes resolve to client messages for caster facing, target facing and behind-target requirements. This establishes a client-side meaning for the vector without relying on camera direction or inferring it from avatar travel.

In Taxi's XZ convention the projected bearing is `degrees(atan2(-forwardX, forwardZ))`. A near-vertical vector has no reliable planar bearing. The source establishes directional semantics; update age, server-side decisions, and carryover to other executable builds require separate evidence.

## Read-only and replay evidence

| Observations | Finding |
|---|---|
| On-disk instruction and message check | Independently re-read 22 instruction windows and three error strings at their mapped RVAs from the SHA-pinned installed executable. |
| Fresh same-player read on LEGION | The primary basis gave 77.932905°. The separately read actor matrix gave 77.933300°. Component ownership and foreground process were checked by the existing Taxi acquisition. |
| 18 saved same-read position-component comparisons, nine owner-joined captures | Primary and secondary matrices covered three headings. Maximum angular difference was 0.000395°. These records alone do not include the actor read. |
| Three W trials, 12 primary-vector endpoint reads | Pre-pulse actor angles differed from the primary references by at most 0.000395°. Havok displacement bearings differed from primary references by at most 0.030°. The two distinct pre-pulse headings were separated by 42.073°. All retained forward vectors in these trials had zero Y. The first trial has gaps around the pulse; the next two include overlapping sampled traces. |

The new work sent no input. The W results come from previously recorded pulses. The agreement observed on level orientation does not establish equivalence through pitch, animation transitions, teleports or every update. Passive XYZ freshness, game-consumed release and M1 admission remain open. Production navigation stays disarmed.

## Standalone read-only acquisition

On the pinned 1179 executable, `inspect-native-candidate`, `inspect-native-burst`, and `observe-native-series` include `matrixEvidence.abilityFacingCandidate` when invoked with the existing `--include-matrix-candidate` flag. Each record includes all nine original primary matrix words, the forward vector, and the projected bearing when the matrix and projection are valid. The acquisition reuses the existing owner-checked component read. Installed Taxi needs no RiftWorld or RR2 process for this field. Earlier reports remain readable; other builds do not inherit the 1179 interpretation.

The first normal CLI attempt refused because RIFT had lost foreground. After restoring the exact window, the single read, four-read burst and twelve-read series succeeded. Independent recomputation of all 17 bearings from their raw words gave 77.932905°. The stored-series audit verified the process, owner, evidence and original SHA. Its 24 key polls per key all found W/A/D released.

## Private originals

Paths are relative to Taxi's ignored `artifacts/` on LEGION. Digests apply to exact file bytes.

| File | SHA-256 |
|---|---|
| `facing-semantics-1179-20261206/verified-evidence.json` | `2b7dec3ac48da3bfb4e064527284e0371136bffb4fc615160b7955c545c87ae8` |
| `m1-rebind-20261206T082336Z/primary-facing.json` | `646ce0bbc7747e1a53872d0759df69b857a39909b606bdc4f9636cb7309c51d5` |
| `facing-semantics-1179-20261206/saved-position-matrices.json` | `466231b297cb29c0ec648ce6a431b62635349c2627a01e14ed45e082d7b8b1c6` |
| `offline-heading-20261206T082226Z/column.json` | `d5ad8adb4001899132d487f863517b8eb4c0255332c539c22d2487fbc050b2eb` |
| `m1-rebind-20261206T082336Z/ability-observe-native-series.json` | `b9fa8636a889910610cd4ef7b2f40f3f6211fe42094bb9fa0ade3096f4add1e3` |

## Local verification

All 800 repository tests passed on LEGION. A clean virtual environment installed a locally built wheel from the same package sources without network access or runtime dependencies. An isolated Python invocation loaded the installed module from site-packages, read the foreground player, and reproduced the bearing with navigation authorization false. Every packaged Python module was compared byte-for-byte against the checkout. Local wheel SHA-256: `80e963baf162e5d061b900e6bf8600c8645b6407be834715c0ae8b3f127501e4`. Hosted CI is pending.
