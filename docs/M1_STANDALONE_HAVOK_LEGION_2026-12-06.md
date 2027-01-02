# Standalone player Havok observation on LEGION

December 6, 2026, 16:59 SGT. The installed Taxi wheel captured the current player's complete 64-byte Havok transform on build 1179. The same two read-only commands can report cached XYZ and the client-facing direction in the same observation. Production navigation remains disarmed.

## Acquisition

Pass `--include-owned-havok-candidate` to `inspect-native-candidate` or `observe-native-series` with the normal exact host, PID, process start, executable, SHA-256 and foreground window pins. Add `--include-matrix-candidate` for the [client-facing direction](M1_CLIENT_FACING_LEGION_2026-12-06.md). The new option requires executable SHA-256 `df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01`. It remains off by default.

Taxi resolves the movement component from the current self entity. It checks the character, entity and proxy backlinks, the character's inline listener, the phantom's reciprocal proxy property, the active world and the inline transform link. It checks membership in the active world's bounded phantom array on both sides of acquisition. A changing unrelated member between those two checks is permitted. A missing player phantom, contradictory identity, unsupported build or invalid transform aborts the read.

The receipt keeps all 16 float32 words and the session-local addresses used to establish ownership. Series acquisition and saved-series replay both refuse a binding change within one run. New observations re-resolve the graph. Addresses in a receipt are for verification within its epoch and ownership bracket.

## Physical verification

The first attempt encountered a real server disconnect. RIFT still had the same PID and HWND. Both the reference collector and installed Taxi reported the missing player key, and Taxi published no pose. The client was reconnected through its own UI and the same character, Atank on Deepwood, was selected. No movement keys were sent.

The PID, process start, player key and Havok world address survived the reconnect. The self entity, character, proxy and phantom addresses all changed. Taxi acquired the new objects. This is a physical example of why the world address and OS epoch alone cannot establish continuous player ownership.

In the reconnected session, one installed-wheel capture and all 12 series samples matched **every transform word** from the stationary reference captures that bracketed the trial. The cached and Havok positions were `(7129.20166015625, 871.7440185546875, 3076.054443359375)`. The independent comparison rehashed all 128 original acquisition files in the reference brackets. The stored-series verifier reproduced the binding, and all 24 polls per key found W/A/D released. Median observed gap was 99.97 ms; the maximum capture bracket was 14.87 ms rounded up.

The research collector ran separately before and after the installed reader. The installed CLI runs were isolated from the source checkout. A Python audit hook rejected subprocess creation, socket connection or binding, and sibling file/library opens. All wheel package modules matched the checkout byte-for-byte. The full repository suite passed 810 tests on LEGION. Hosted CI is pending.

This establishes independent acquisition and successful reacquisition after a disconnect. The stationary bracket leaves the age and timing of the game's writes unmeasured. The Havok basis does not qualify body orientation. Gameplay-instance identity, source freshness and release under faults remain open.

## Private originals

The wheel and runtime receipts are under `artifacts/m1-standalone-havok-20261206T085033Z/` on LEGION. Raw physical data stay out of version control.

| Receipt | SHA-256 |
|---|---|
| Locally installed wheel | `b232534b6a974355beaeec2f109ba91bd26aae87fb54c43ac2afbf27a3ae6ece` |
| Reconnected standalone series | `b488d97f6eed31350e799c257138775b76ec6b4a0a7a950a5e789f2df10f8b86` |
| Multi-source comparison | `1992703ca7e9c4120800d110854004f58f5eed0d1986f4fd5a0bb85d38f0f4ae` |
