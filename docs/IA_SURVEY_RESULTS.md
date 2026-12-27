# IA discovery performance on LEGION

27 December 2026 UTC · [Evidence, build matrix and limitations](IA_DISCOVERY.md) · [Reproduction](../scripts/ia_field/README.md#compare-the-scanners)

**Recommendation** · Keep active decisions unchanged. Use the opt-in eight-row observer for a separately authorized passive study. At 48 rows per second this configuration met both provisional timing percentiles in 10 of 11 workloads. It can obtain a second reading of a distant candidate within 350 ms. It also has an important weakness. An unknown unit late in a large initial list can miss a 30-second search window.

This is a synthetic comparison. No RIFT process, field input, user data or network participated. The measurements include Lua, local API doubles and the Python/Lua call boundary. They exclude the actual game engine, its event delivery, rendering, the rest of the add-on, the OS input path and any future communication bridge. **No live FPS, useful detection distance or gameplay success follows.** The 20.283 ms historical native position acquisition is a different operation on an older build.

## Time spent per slice

A slice here is a modeled frame containing a unit list or batch detail request. Per-method percentiles pool only those slices. The current scanner's many single-winner rechecks would obscure the cost of full searches. The final column separately includes every measured tick, including event delivery, snapshot iteration, rechecks and idle calls, averaged over the modeled time. A shorter slice can come with more calls.

| Method | Slices | p50 ms | p95 ms | p99 ms | Worst ms | Within both / 11 | ms / modeled s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 5832 | 0.660 | 2.478 | 2.750 | 3.964 | 1 | 1.344 |
| 8 | 18060 | 0.024 | 0.129 | 0.236 | 1.008 | 10 | 0.352 |
| 16 | 9087 | 0.043 | 0.248 | 0.420 | 1.127 | 8 | 0.349 |
| 24 | 6066 | 0.061 | 0.327 | 0.546 | 1.204 | 8 | 0.339 |
| 8 + map | 18060 | 0.024 | 0.159 | 0.292 | 1.702 | 9 | 0.370 |
| 8 at 96/s | 25896 | 0.023 | 0.109 | 0.184 | 1.353 | 11 | 0.382 |

- The provisional limits are **0.250 ms p95 and 0.500 ms p99**. The eight-row sparse case missed p95 at 0.259 ms across 54 slices. Its p99 was 0.362 ms. The 16- and 24-row settings missed one or both limits in sparse, crowd and hunt tests. Mapped preparation missed in sparse and loading cases. Worst stalls are reported even when the pooled percentiles pass.
- Across all frames with optional work, including event handling and cursor advances, eight-row p95 and p99 were 0.097 and 0.144 ms. For the current scanner including its single rechecks and assist lookups, the corresponding figures were 0.725 and 2.434 ms. Each method has its own mix of work. No idle tick contributes to those percentiles.
- The real add-on checks elapsed time within a list slice and defers a pending batch to the next frame after 0.150 ms. A separate deterministic test injects a slow list and verifies the deferral. The timing harness omits this early exit to charge both calls together and preserve identical decisions between repetitions.
- Nine 60-second trials per method and workload used three different target ID positions, repeated three times with rotated method order. The separate 96-row rate is a sensitivity check with batches of eight. No panel command enables it. It doubles potential traffic. In the crowd test it requested 3,840 rows in 480 batches compared with 2,880 rows in 360 batches at 48/s. The better pooled percentiles include more small calls. They do not establish enough headroom on the real client.

## Time to a valid nearby match

Seconds from the target entering the synthetic population. Values are medians, with the worst eight-row result at right. A zero means detection in the same modeled frame. A dash means no valid nearby match. A candidate meets the observer's unit-level eligibility checks. It is not a selection, action, verified interaction or clear.

| Workload | Current | 8 | 16 | 24 | 8 + map | 8 at 96/s | 8 worst |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse | 0.00 | 0.17 | 0.00 | 0.00 | 0.17 | 0.08 | 0.33 |
| Crowd | 19.00 | 31.17 | 31.00 | 31.00 | 31.17 | 15.58 | 39.83 |
| Burst | 4.00 | 3.33 | 3.33 | 3.00 | 3.33 | 1.67 | 4.83 |
| Churn | 6.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Missed event | 4.00 | 2.33 | 2.33 | 2.50 | 2.33 | 2.18 | 2.33 |
| Loading | 6.00 | 9.67 | 9.67 | 9.50 | 9.67 | 5.83 | 10.67 |
| Combat | 8.00 | 11.67 | 11.67 | 11.50 | 11.67 | 7.83 | 12.67 |
| Absent | — | — | — | — | — | — | — |
| Distant | — | — | — | — | — | — | — |
| Hunt | 4.00 | 3.17 | 3.00 | 3.00 | 3.17 | 1.58 | 5.33 |
| Overload | 18.00 | 1.17 | 1.00 | 1.00 | 1.17 | 1.08 | 1.17 |

- The basic membership sweep has a hard arithmetic limit. At 48 rows/s, 1,920 unknown IDs need 40 s to inspect even with no other work. Changing batch size alone does little. The observer's iteration order was worse than the sorted current order for these crowd IDs. Loading and combat also penalized it. Three deterministic ID placements do not estimate a live probability.
- In the missed-event test the old 30-second recovery alone first saw the middle-ID target at 37.67 s, 33.67 s after arrival. The new membership comparison found it 2.33 s after arrival. It cost one extra batch row for that run. An ID absent from every list and event remains undiscoverable.
- The distant fixture placed an exact subject 180 world units away. Eight-row median time to a distant result was 3.17 s. Eight- and sixteen-row observers each recorded 18 qualifying repeat pairs over nine trials. The 24-row observer recorded none because a half-second between slices exceeds 350 ms. No method promoted that unit to a nearby match.
- The mapped experiment made a real SQLite stage query, then checked fresh positions and templates against reviewed hints. It never injected an ID into the queue. The identical first-match times are expected. Across 108 preparations, the cold median was 0.562 ms and p95 was 0.772 ms. Preparing one exact stage and recomputing distances on a repeat query took 0.040 and 0.061 ms respectively. The absent scene deliberately returned stale map hints and zero validated matches. Do the cold preparation outside the frame loop.

## Calls, memory and fairness

Each cell below gives the **current scanner / eight-row observer** median per 60-second trial. Current batch rows may include one cached winner in addition to the 48 rotating rows. Singles are separate winner detail requests. Lookups include specifier, owner and group-assist checks. The unlinked observer never offers group assistance. The mapped variant used the same unit API requests as the eight-row observer.

| Workload | Lists | IDs listed | Batches | Batch rows | Singles | Lookups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse | 60 / 2 | 1440 / 48 | 60 / 6 | 1440 / 48 | 540 / 0 | 60 / 2 |
| Crowd | 60 / 10 | 115200 / 19200 | 60 / 360 | 2919 / 2880 | 369 / 0 | 1002 / 2 |
| Burst | 60 / 4 | 39492 / 2492 | 60 / 168 | 2928 / 1342 | 468 / 0 | 345 / 2 |
| Churn | 60 / 3 | 32504 / 1568 | 60 / 360 | 2925 / 2161 | 450 / 0 | 466 / 2 |
| Missed event | 60 / 4 | 28796 / 1919 | 60 / 120 | 2926 / 960 | 468 / 0 | 346 / 2 |
| Loading | 55 / 5 | 26398 / 2399 | 55 / 132 | 2684 / 1056 | 441 / 0 | 327 / 2 |
| Combat | 53 / 5 | 25438 / 2399 | 53 / 132 | 2586 / 1056 | 423 / 0 | 347 / 2 |
| Absent | 60 / 10 | 28800 / 4800 | 60 / 120 | 2880 / 960 | 0 / 0 | 2906 / 2 |
| Distant | 60 / 2 | 28800 / 960 | 60 / 122 | 2880 / 962 | 0 / 0 | 2906 / 2 |
| Hunt | 60 / 2 | 28800 / 960 | 60 / 120 | 2930 / 960 | 504 / 0 | 186 / 2 |
| Overload | 60 / 1 | 122744 / 1921 | 60 / 360 | 2917 / 2880 | 342 / 0 | 1183 / 1 |

Queue age is measured from a snapshot or event to service, using the oldest item in each batch. The urgent column measures admission to the urgent queue separately. Peak IDs counts pending FIFO entries, excluding the API snapshot tables, bounded change sets and a possible single pending repeat. The paired memory columns give **current / observer** Lua heap growth from the initial loaded fixture, in KiB. Retained memory is measured after full collection. Peak is sampled every 100 ms of modeled time and can miss shorter peaks. Growth includes changes to the simulated population. It excludes Python, SQLite, game memory and any other add-on.

| Workload | Peak IDs | Queue p95 s | Max s | Max urgent s | Retained KiB | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse | 24 | 0.33 | 0.33 | — | 2 / 21 | 457 / 278 |
| Crowd | 128 | 37.00 | 39.83 | — | 2 / 151 | 2845 / 2545 |
| Burst | 320 | 13.17 | 13.83 | 7.83 | 180 / 204 | 1490 / 1099 |
| Churn | 133 | 15.67 | 17.17 | 0.17 | 89 / 113 | 1370 / 1499 |
| Missed event | 129 | 9.33 | 9.83 | 0.33 | 2 / 26 | 1031 / 810 |
| Loading | 128 | 9.33 | 9.83 | — | 2 / 27 | 1033 / 937 |
| Combat | 128 | 9.33 | 9.83 | — | 2 / 27 | 1031 / 937 |
| Absent | 128 | 9.33 | 9.83 | — | 1 / 41 | 1029 / 929 |
| Distant | 128 | 9.50 | 10.00 | — | 1 / 27 | 1028 / 774 |
| Hunt | 128 | 9.33 | 9.83 | — | 1 / 22 | 1073 / 857 |
| Overload | 257 | 56.83 | 59.83 | 1.17 | 96 / 292 | 3394 / 3892 |

### Six-minute stress runs

Each of four workloads ran three times for each method. The table shows the eight-row observer. Cancelled means a queued ID lost availability before service. A short-lived arrival can disappear without being read. An overload of 120 arrivals/s cannot be completely serviced at 48 rows/s.

| Workload | Urgent | Baseline | Cancelled | Pairs | Max urgent s | Max age s | Retained KiB | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overload | 8637 | 8643 | 34434 | 0 | 1.17 | 79.98 | 322.0 | 4049.3 |
| Churn | 7197 | 5804 | 214 | 0 | 0.17 | 17.33 | 184.4 | 1817.8 |
| Absent | 0 | 5760 | 0 | 0 | — | 9.83 | 94.9 | 1622.1 |
| Distant | 0 | 5760 | 0 | 12 | — | 10.00 | 96.2 | 1620.1 |

Both queues made progress under overload. In the 360-second runs the largest eight-row list or batch stall was 1.303 ms. The simulated rolling row cap held across gaps. The Lua tests also inject oversized callbacks, repeated changes within one frame, removals during both kinds of snapshot, interrupted player samples and dropped events. Across all **594 short and 72 long** trials there were no false nearby matches or detail calls during simulated loading or combat. This is evidence for the tested cases only.

## Experiment details

The [driver](../scripts/ia_field/bench_discovery.lua) constructs a fresh Lua environment for each trial's Taxi modules and subjects both strategies to the same population changes. The current strategy runs the unchanged linked `findNearby` at a nominal 10 Hz. The passive observer receives a 5 Hz player sample, a 60 Hz synthetic update opportunity and the relevant availability events. Detail requests allocate a return table with prebuilt rows. List calls copy the available ID/specifier map. Generating new world events happens outside timed calls. The benchmark includes name, role and ownership decoys, partial availability and a changing specifier. API arguments, unsupported subjects and verified gameplay remain separate matters.

Sparse starts with 24 IDs. The ordinary population is 480 and the crowd is 1,920. Burst delivers 192 IDs in three callbacks. Churn rotates 20 IDs/s and overload rotates 120/s against the crowd. Missed event adds an ID silently at 4 s. Loading spans 2–7 s and combat spans 2–9 s, both with the subject arriving at 5 s. The hunt uses distinct unrelated creature names. Each trial starts with a fresh observer and fake client state. The ID permutations cover early, middle and late positions in lexicographic order. The numeric times are specific to these fixtures and this host.

The [measurement tool](../scripts/ia_field/bench_discovery.py) records full counters, workload timing distributions, rolling budgets, API ages, memory and source digests in private JSON. Python 3.14, Lupa 2.9 and Lua 5.1 were used on Windows. Results were collected without server traffic. Hosted CI checks logical invariants with the installed add-on and does not assert host-specific elapsed times.
