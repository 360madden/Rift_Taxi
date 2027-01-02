# IA discovery performance on LEGION

1 January 2027 UTC · [Evidence, build matrix and limitations](IA_DISCOVERY.md) · [Reproduction](../scripts/ia_field/README.md#compare-the-scanners)

**Recommendation** · Keep the passive budget at eight rows per batch and 48 rows per second. Check whether the API supplies usable names and positions before changing the 120 cutoff. A visible nameplate alone did not establish that coverage.

## Intrepid vessel study and 0.7.23

### What the client showed

The 0.7.22 companion on build 1185 used the private 54-journal profile. Of 29 Intrepid assignments, eight involved travel. Twenty of the 21 groups left from town were exited within 20 seconds. An interruption while reviewing one assignment left the player grouped for 150 seconds and triggered a nonparticipation warning. Rewards can arrive in town. Complete long reviews between groups. A prior Great Hall visit ended in a fatal Energy Beam and verified recovery before any timer started.

In the Mason's Corridor, a hand cursor and a tooltip identified a **Corrupted Rune Vessel** near a stone bench. The tooltip stayed at 8/15 as the tracker advanced. The journal's first reading was 10/15, 131 ms old. The first visible tracker check after starting showed 11/15. Party progress continued to 14/15 in the survey.

| Saved evidence | Result |
| --- | --- |
| Vessel stage | 129 fresh readings through 25.958 s. A 100 m highlight. No personal interaction. |
| Soulrender Zilas | 139 readings from 26.372 s. Initially no marker, then a 20 m circle. Boss damage reached the player about 37 m beyond the edge. |
| Single observation | Combat stopped it at 54.721 s of 60. The player had already lost HP. The group was left and recovery verified in Sanctum. |
| Ten lists and five batches | 18 detail rows. Ten players and eight named replies without a unit zone. No qualifying nearby or distant target. |
| Live timing | Two of 13 measured slices exceeded both 250 and 500 µs. The maximum was 976.5625 µs. This small, coarse sample cannot establish FPS impact. |

The task used **Smash** without **open**. It stayed on the destructible path and bypassed the specialized cursor check. This leaves cursor availability unknown. See the [room comparison](IA_MAP_DISCOVERY.md#intrepid-rooms-in-0723) for the bench, overlapping stages, terrain exclusions and model-name false leads.

### Offline follow-up

The 0.7.23 candidate keeps the destructible checks and adds a passive clue for a matching neutral, healthless object inside a broad current highlight. It separates [cursor outcomes](IA_DEVELOPMENT_HISTORY.md#interpreting-cursor-checks-and-early-stops). The first measured comparable fall in positive HP stops a survey using the existing player reads. A zero reading or combat in the same sample takes priority. The historical endpoints cannot establish exactly when the new guard would have fired.

A replay used both recorded stage endpoints and circles, interpolated intermediate samples and synthetic unit responses. The 52 combinations covered two wheels, two clock offsets and 13 cursor conditions. With no cursor ID, 0.7.23 made five checks during the vessel task and zero during the boss task. The ten roster calls stayed unchanged. The synthetic matching prop could appear as a private clue. A blocked, wrong-zone, rebound or healthy namesake did not qualify. The earlier Standard replay retained both Ashora searches and suppressed searches at all 37 departure observations.

A separate stress test crossed 27 synthetic cases with nine roster loads. An early trial lost a brief hover when the single zone retry waited behind 192 arrivals. Moving every new cursor to the front lost six late-zone results. Giving only a matching unlisted clue's retry the next urgent slot preserved all 55 previous Harvest recoveries and gained one. Initial checks retain their place in the queue.

| 243 timed trials per path | Zoned examples | Total requested rows | List calls |
| --- | ---: | ---: | ---: |
| 0.7.22 Harvest | 55 | 436,389 | 2,512 |
| 0.7.23 Harvest or Smash open, each | 56 | 436,054 | 2,457 |
| 0.7.22 plain Smash | 0 | 435,834 | 2,511 |
| 0.7.23 plain Smash | 56 | 436,054 | 2,457 |

Plain Smash added at most three rows in a trial. None of the unlisted objects became targets. The burst combined with steady arrivals and the deliberate overload still exceeded event or queue capacity. At 64 new IDs/s, the added Smash work displaced 34 other admissions across 27 saturated trials. Keep these records incomplete. No rate or queue cap was raised.

### Timed panel comparison

[Run the clocked benchmark](../scripts/ia_field/README.md#compare-the-timed-panel-path) with the 0.7.22 and 0.7.23 staged add-ons. The panel defers Detail after a List even if the clock has not advanced. It rechecks eligibility on the next frame. The timing unit below is a frame with either request, including model, map, Lua and Python boundary work and simulated API calls. Separating two requests changes the number of timed frames.

| Paired simulated minutes | 0.7.22 frames | 0.7.23 frames | 0.7.22 p95 / p99, µs | 0.7.23 p95 / p99, µs |
| ---: | ---: | ---: | ---: | ---: |
| 198 | 36,108 | 36,768 | 153.9 / 371.9 | 143.5 / 310.0 |
| 396 | 72,216 | 73,536 | 149.5 / 345.7 | 137.5 / 296.8 |

The repeat retained all 72 repeat matches and the same list and batch counts in each pair. First detection could move up to one frame later at 60 Hz. Peak batch size was eight and peak rolling rate was 48 rows/s. These eleven workloads recorded zero unsafe reads, errors, overflows or false matches. The sparse p95 fell from 447.8 to 204.3 µs. **Crowd p99 still exceeded 500 µs** at 525.9 µs, down from 602.6 µs. Individual candidate frames reached 2.37 ms. An additional instrumented check found the synthetic roster copy alone could exceed the budget. No live cost for 0.7.23 is established.

A separate profile comparison used the 15 added stages and an unknown quest. Over 491,520 lookups per profile, p95 of 128-call batch means changed from 2.62 to 2.70 µs while stationary, 8.65 to 8.72 µs with 15 cm motion and 29.58 to 32.27 µs when rebuilding geometry. Retained Lua memory for map code and data rose from 639.7 to 652.8 KiB. The compiled profile stays private.

## Standard and Intrepid in 0.7.22

| Client 1185 | Evidence | Supported conclusion |
| --- | --- | --- |
| Standard IA, 0.7.21 | 22 checks, 20 with journal evidence and two on screen only. 37 of 39 samples at departure. Two in Ashora. | Destination circles and party progress can appear before travel. One event completed in Sanctum at zero hits. No direct Harvest assignment appeared. |
| Intrepid IA, 0.7.21 | Hammerknell Fortress, 45 screen observations including the pre-travel baseline, 203 player positions, 11 observed stages. | The display reached ten group events. One explicit denial and one participation message at zero hits show why damage alone cannot establish personal credit. No timed survey ran. |
| Standard IA, 0.7.22 offline | Replayed each of the 39 saved changes independently with a fresh empty roster and the corresponding private profile. | At departure, list calls fell from 21 to zero and ready-to-start survey states from 26 to zero. Both Ashora list checks and both ready states survived. |
| Intrepid IA, 0.7.22 offline | Replayed observed wording with synthetic units, real height differences and synthetic panel updates. | The keg instruction requests a prop. The Warblade yields a tooltip check. A second bounty retains its row. A 48 s stationary defense with repeated hits produces no activity reminder. |

The live observations mixed earlier movement and later player-controlled combat. Screen, player and journal records remain separate. The last available character save preceded Hammerknell. No unit coordinate was derived from a player coordinate. No group event was promoted to an automated completion.

The private profile comparison used 54 journals. [Reviewed departure points](IA_MAP_DISCOVERY.md#stairs-and-departure-points) removed seven stages and nine circles from the provisional profile. All 46 existing leads survived. Compared with the deployed profile, the new one has 55 versus 52 areas and 9,464 versus 8,703 terrain cells. The original journals keep their complete observations.

### Replay costs

Two alternating 0.7.21 and 0.7.22 wheel comparisons ran the same 11 synthetic Lua 5.1 workloads at 60 frames/s for one simulated minute per trial. Model, map, Python boundary and API doubles were included. Each pair returned identical workload counters. Peak batch size was eight, peak rolling rate 48 detail rows/s, with zero unsafe reads, overflows, false matches or errors. The largest per-workload median increase in retained Lua memory was 0.156 KiB.

| Comparison | Paired minutes | List or batch slices per build | 0.7.21 p95 / p99, µs | 0.7.22 p95 / p99, µs |
| --- | ---: | ---: | ---: | ---: |
| First | 198 | 36,108 | 72.5 / 189.1 | 74.0 / 186.9 |
| Independent repeat | 396 | 72,216 | 76.5 / 187.6 | 76.6 / 189.7 |

The repeat's highest workload p95 was 172.4 µs on sparse lists and highest p99 was 345.7 µs in crowds. Individual slices reached 1.33 ms in the repeat and 1.40 ms in the first test. The 250 and 500 µs goals apply to percentiles. These host timings cannot establish live frame cost. Compare builds within a test, since machine load varies.

The private map test ran 184,320 lookups per profile in interleaved 128-call batches. The p95 of batch means rose from 1.43 to 1.53 µs when stationary, 5.27 to 5.55 µs with 15 cm movement and 14.23 to 16.09 µs when rebuilding geometry. Map code and profile memory after collection rose from 594.4 to 639.7 KiB. This comparison includes the additional field coverage.

The separate cursor stress test crossed nine roster loads with 27 synthetic cases, including deliberate negatives. Confirmed zones for Harvest rose from 29 to 55 of 243 trials, with no losses. The new prop path matched the new Harvest results. Total detail rows rose from 436,361 to 436,389 for Harvest, at most two extra per trial. List counts were unchanged. A partial or missing mouseover gets one additional opportunity at an already scheduled list check. Neither a corpse nor an unrelated hostile selection can confirm a prop.

Reproduce the [map and discovery checks](../scripts/ia_field/README.md) with staged builds and the Lua fixtures in `tests/check_live_addon.py`. The private inputs, recorded coordinates and full timing receipts stay outside Git. For live verification, check the departure hint first. After arriving, compare actual objective text, indicator set, name, height, zone and timing in one safe passive observation. Do not infer a personal clear from the display.

## Passive harvest checks in 0.7.21

The 0.7.20 field minute on client build 1185 had ten complete lists. Two sweeps returned six detail rows. Two were players, two had no detail and two described one named non-player without a zone. Both positions lay inside the highlight union beyond 120 m horizontally. Neither reading yielded a name hint. Group progress changed once. There was no evidence of a harvest node. Four archived surveys explicitly counted 16 named omissions in total. The old counts cannot recover missing zones or identify the objects.

The [observer](../scripts/ia_field/README.md#passive-zone-recovery-and-harvest-checks) can recheck an omitted zone once per tracked ID per scene, up to eight requests per minute. Only a new complete matching detail can confirm a zone. A matching healthless object in a broad highlight remains a private location clue even when its zone is confirmed. The scanner leaves targeting unchanged.

### Replay with two highlights

Each row below represents 32 paired simulated minutes per version. The reconstruction used the recorded quest, highlights, observer position and sampling pattern. The unit names, positions and responses were synthetic. The exact object in the last three cases was in the second highlight. All cases used ten lists and produced zero targets.

| Case | Detail rows 0.7.20 → 0.7.21 | 0.7.21 saved locations | Confirmed zones | 0.7.21 bulk p95 / p99 (µs) |
| --- | ---: | ---: | ---: | ---: |
| Unrelated name, silent zone | 6 → 6 | 0 | 0 | 153.8 / 230.4 |
| Harvest name, still unknown | 6 → 7 | 1 | 0 | 176.7 / 245.2 |
| Harvest name, zone arrives | 6 → 7 | 1 | 1 | 154.6 / 222.1 |
| Unlisted mouseover, zone arrives | 4 → 6 | 1 | 1 | 162.9 / 246.4 |

The first case added ten mouseover lookups to the two existing batches. The other cases used three batches. Both packaged versions reproduced all nine historical survey results across 44 journals. Real mouseover availability and delayed zone delivery for harvest objects remain unverified.

### Performance on LEGION

In 132 pairs of 60 Hz simulated minutes across 11 standard workloads, all workload counters matched. Peak detail work stayed at eight per batch and 48 per rolling second. No errors, unsafe reads, overflows or false matches. The largest per-workload median increase in retained Lua memory was 0.203 KiB. With local regression finished, bulk p95 / p99 across 24,072 frames per version measured 153.0 / 351.4 µs on 0.7.20 and 154.6 / 350.7 µs on 0.7.21. Both versions missed the 250 µs p95 goal on sparse lists and the 500 µs p99 goal in crowds. During concurrent regression the pooled figures were 185.8 / 381.6 and 189.4 / 413.4 µs. These host timings include the Lua harness and simulated calls. They cannot establish game FPS.

## Roster diagnostics in 0.7.20

**Offline only on LEGION.** Each of these synthetic minutes yielded 298 observer samples, two sweeps, eight comparisons, zero detail requests, zero errors and no target. The aggregate result remains `no_rows`. The [new counters](../scripts/ia_field/README.md#roster-diagnostics) distinguish the ten individual list replies in each trial.

| Simulated list, repeated ten times | Observer key per list | Numeric keys per list | Most visits in one frame |
| --- | ---: | ---: | ---: |
| Empty | 0 | 0 | 0 |
| Player only | 1 | 0 | 1 |
| One numeric key | 0 | 1 | 1 |
| Player and one numeric key | 1 | 1 | 2 |
| 130 numeric keys | 0 | 130 | 64 |

All five cases had zero other strings or remaining key types. The original nine synthetic trials also reproduced with and without an independent iterator counter. The four additional controls covered a false specifier on a string key, a late arrival, API failure and 200 other string keys. The last case requested 400 rows across two sweeps. The historical comparison across 40 private journals reproduced all eight saved surveys exactly, including the absent list evidence. **The cause of the 0.7.19 Ashora result is still unknown.**

### Work and timing

The staged 0.7.19 and 0.7.20 wheels used Lua 5.1 under Lupa 2.9. In 66 pairs of one-minute simulations at 60 Hz, the ordered requests, lookups, list calls, cursor visits and termination checks matched on every frame. This covered 191,882 visits per version across 11 workloads with and without a moving map observer. Peak visits were 64 in a frame. A comparison could use at most 32 of those. Detail work stayed within eight rows per batch and 48 per rolling second. No extra calls on partial or failed walks.

Independent timing runs alternated order, varied subject placement and omitted the iterator hooks. Each pair had identical scanner counters and decisions. The following percentiles pool frames with a list or detail batch, including synthetic API and host overhead. Timing units are microseconds.

| Workload | Pairs | Frames timed per version | 0.7.19 p95 / p99 | 0.7.20 p95 / p99 |
| --- | ---: | ---: | ---: | ---: |
| Scanner only | 264 | 48,144 | 117.0 / 239.7 | 114.1 / 240.8 |
| Moving observer with two areas and eight sites each | 132 | 24,072 | 148.2 / 304.4 | 143.2 / 311.0 |

The pooled values hide individual misses of the provisional 250 µs p95 and 500 µs p99 targets. In the 24-unit scanner case only six frames per minute contained bulk work. Its p95 rose from 272.4 to 293.6 µs. A separate 96-pair check located the slowest median at the opening frame, 232.0 and 238.0 µs respectively. With the moving map both versions missed the sparse p95 and the 1,920-unit crowd p99. The largest per-case median increase in retained Lua memory with the map was 4.06 KiB. These fixtures do not measure engine latency or live FPS. Keep the existing deferral threshold and scan limits.

The staged survey Lua SHA-256 was `c578765b6d2147373757cf08e3c888993afef30875dd74753af45492b9ee8034` on the original and `908bd23c152f8e51d708b290a614fb3c0d31c66fc1d35e3914587006a320dd9d` on the candidate. The local frame comparison receipt SHA-256 is `18df308244b8c733c4f96059e0efeb8b9cca94735fb7c8c65e5f10d6af088b1c`. The hosted [installed-wheel checks](../tests/check_live_addon.py) run the five [synthetic Lua cases](../tests/live_discovery.lua) and import their saved data through both offline readers.

## Scourer Scattering on 0.7.19

The [29 December Ashora record and offline terrain comparison](IA_MAP_DISCOVERY.md#ashora-and-cape-jule) cover three quest highlights. The minute produced 298 observer samples and ten successful lists. No ID was queued. Zero detail batches ran. The largest timed list slice measured 61.04 µs with no detail load. No loaded-scene performance or detection-range conclusion follows. Earlier observations below retain their original versions and limitations.

## Observer positions on 0.7.18

**Offline only.** The passive survey records the player at the first and last distinct fresh samples in each retained scene. The two positions can differ from the location at save. The new data also survives a transfer, a disappearing quest or a search with zero rows. The recorder adds no requests to the unit API. The six archived studies predate this measurement and retain their original outcomes.

On LEGION, 24 alternating pairs per case across 11 synthetic membership cases gave 950,400 simulated frames per version. API calls, list membership counts, classifications, work schedules and results agreed throughout. These are the highest work-tick percentiles across the cases in microseconds. Each percentile can come from a different case.

| Packaged add-on | p95 | p99 | Slowest tick |
| --- | ---: | ---: | ---: |
| 0.7.17 | 163.4 | 381.6 | 1,220.5 |
| 0.7.18 | 172.9 | 408.7 | 1,428.7 |

The largest increase in a case's median retained Lua memory was 2.56 KiB. A separate churn test replaced the scene up to 3,600 times per simulated minute with 40 indicators. The ring held at most 16 scenes, 32 observer positions and 128 entry indicators. The nearest marker was retained even outside those eight indicators per scene. Journal size depends on the actual text and unit records.

Three passes of the scanner comparison each exercised 594 one-minute trials and 72 six-minute stress trials. The test clock keeps exercising the recorder during stress. The actual passive timer remains 60 seconds. All 1,998 trials preserved the earlier decisions, work limits and queue measurements, with zero false matches, unsafe reads or errors. Pooled bulk work in the one-minute tests varied across passes.

| Rows per batch | p95 range in µs | p99 range in µs | Every scenario under 250 µs p95 and 500 µs p99 in all passes |
| --- | ---: | ---: | --- |
| 8 | 88.9–111.6 | 219.9–222.7 | Yes |
| 16 | 173.0–239.0 | 341.2–369.8 | No |
| 24 | 262.9–350.2 | 443.7–488.4 | No |

Keep eight per batch and 48 per second. Under sustained saturation the oldest queued entry could still be about 80 seconds old. The synthetic 180 m case supplied a distant unit to the matcher, which kept it out of nearby results. This says nothing about the live client's publication range or frame rate.

## Halcyon Gates

On build 1185, installed 0.7.16 ran one stationary 60.0 s observation of **Clearing the Road** in Kingsward. The live recovery readout confirmed full health in Sanctum both before and after. The character defended against a Regal Cloudstalker on the approach. Manual play brought the character to camp with an Awakened Devotee selected. The 29 defensive hits gave zero objective hits. The character was back at full health before the start. No directed inputs, changes of objective progress or observed damage occurred in the timed window. The party was left after saving. The return offer led back to Sanctum. No graveyard sequence was needed.

| Source | Evidence | Limit |
| --- | --- | --- |
| Client display | A Devotee, two Corruptors and a Patrolman near the second of two circles | Four nameplates cannot establish what the unit API returned. |
| Passive journal | 10 lists, two sweeps, two batches, two full named rows for one ID, both XYZ inside the nearer circle | Both lacked a unit zone and neither matched a spelling. No retained examples, no positive or negative site. |
| Separate selection at save | Full-health level 59 hostile Devotee about 20 m away, in projection inside circle 2 | The save followed the window. No unit zone and no way to identify the earlier anonymous row. |
| Offline replay of installed rules | All three role names rejected even with a matching zone. Exact control accepted. | This reproduces a name gap independently of list membership. |
| Timing | Automatic time limit, zero errors and overflows | No measurable clock advance in ten slices. No conclusion about frame rate or maximum useful range. |

Use the full stage and indicator set. All five same-title [Kingsward entries](https://rift.magelo.com/en/zone/1300766935/Kingsward) share the instruction on [quest −97319998](https://rift.magelo.com/en/quest/-97319998/Clearing-the-Road). None directly identifies a required NPC. In an offline comparison seven of eight distinct [Devotee map points](https://rift.magelo.com/en/npc/-5648964/Awakened-Devotee) projected into the second circle, zero into the first. The differently spelled [Corrupter](https://rift.magelo.com/en/npc/-98521119/Awakened-Corrupter) had zero points inside either. Treat the second area as a search lead. The quest stayed at 0/8, so no role was proved to grant credit. Keep the exposed ridge and the later observation position separate.

### Selection replay on 0.7.17

The private replay uses the recorded instruction, marker pair, observer and selected position. Availability, IDs, events, timing and list membership are invented. Both packaged versions went through the same Lua player sampling, hidden panel, timer, saved journal and inert importer. Each of the four pairs had identical API counts. No example was promoted into a sighting, interaction or action.

| Simulated response to 10 lists | New selection evidence | Import result |
| --- | --- | --- |
| Selected ID listed with false specifier, zone missing | 10 present, two requested and two exact names without zones | `unverified_zone` |
| Different ID with identical text, zone missing | Zero present, zero requested. Separate positions survive. | `unverified_zone` |
| Empty | Zero present and zero requested | `no_rows` |
| Same-zone bystander only | Zero present despite ten selected name hints | `selection_hint` prevents the earlier false negative |

Reimporting the six original journals preserved every classification and database count. The historical **Anima Deconstructed** replay still has 295 marker frames, 59 attacker frames, eight defensive hits and zero objective hits or interactions. No reviewed entry or ground coverage was added by these changes.

### Selection costs

Two passes each compared the 0.7.16 and 0.7.17 staged wheels in 12 alternating pairs per workload. Each trial delivered 60 simulated seconds at 60 ticks per second. The table measures ticks containing List or Detail work, including fixture time and Lua host crossings. The synthetic List copies its entire roster. These numbers do not predict game FPS.

| Scenario | Rows per minute | First p95 in µs, old → new | First p99 in µs, old → new | Repeat p99 in µs, old → new |
| --- | ---: | ---: | ---: | ---: |
| One selected ID, no zone | 2 | 176.1 → 165.2 | 260.8 → 259.8 | 273.3 → 242.5 |
| Selected ID absent from a one-unit list | 2 | 169.2 → 173.7 | 212.5 → 236.1 | 198.6 → 218.8 |
| 1,920 units, one role match | 2,832 | 132.8 → 134.9 | 409.4 → 419.3 | 511.3 → 509.7 |
| 1,920 role names without zones | 2,832 | 119.0 → 80.3 | 357.6 → 331.5 | 380.4 → 298.9 |
| 1,920 role names with string references | 2,832 | 130.0 → 95.7 | 437.6 → 410.4 | 380.1 → 333.1 |
| Sustained arrivals in a crowded scene | 2,878 | 225.6 → 209.4 | 679.3 → 605.0 | 484.9 → 499.6 |

Across all 11 paired workloads the list count, detail schedule, oldest queue age and peak batch remained unchanged. Neither version exceeded eight rows in a batch or 48 in any rolling second. Only the two string-reference cases added lookups. One spelling cost two, three spellings cost six. An uncapped prototype used 5,664 in the latter case. The revised survey counted 2,829 skipped references without storing them. The shared limit is eight attempts, at most 16 lookups even if all checks fail. This limit applies only to speculative role references.

The provisional 250 µs p95 and 500 µs p99 targets were missed in some stress trials. With a mismatched name the first p95 reached 257.9 µs, falling to 164.9 µs on repeat. The worst new work tick reached 2.19 ms during sustained arrivals. A separate paired test isolated the list copy in the synthetic client. With a fixed roster returned directly, checking three known spellings before generic normalization reduced p99 from 181.9 to 105.2 µs for the repeated string-reference case. The baseline list copy alone reached 481.3 µs at p99. Keep this distinction when interpreting long tails.

The [standard comparison](../scripts/ia_field/README.md#compare-the-scanners) used nine repetitions of 11 scenes. The pooled active-work p95 / p99 in µs was 767.8 / 1,944.2 for the stock search, 68.4 / 107.1 for batches of eight, 72.5 / 197.0 for 16, 76.5 / 255.6 for 24 and 67.8 / 124.2 for the map-assisted eight. The standard mix includes inexpensive cursor work. Compare those values within that workload. The eight-row p99 for list or batch ticks alone was 229.1 µs. Synthetic far matches arrived in 0.83 to 5.33 seconds across all nine permutations. No false matches or unsafe reads were recorded.

Three repetitions of four 360-second **offline** cases exercised queue stability. Under sustained overload the eight-row version serviced 8,637 urgent and 8,643 ordinary rows in a median trial. The oldest queued item reached 79.98 seconds. A 60-second observation cannot guarantee exhaustive coverage. These checks model the scheduler and do not authorize more scanner work, longer live studies or a different interaction radius.

## Morban and recovery

One 60.0-second passive observation used installed 0.7.15 on build 1185 for **The Meat Drudgery of It All**. The character landed at 0/12 and moved into sight of Meat Drudges in the Forest of Flesh before timing. The player remained stationary, with the panel hidden and IA link off. An approaching patrol reached the observer. The client selected a Meat Drudge with no directed input. Health was 48% at 31.34 s, 13% at 47.12 s and zero by 58.85 s. A separate trace placed the player at the same XYZ on secure entry and exit 47.07 s apart. The group counter remained 0/12. There were no player hits.

One list, two availability events, one invalidation and **zero detail rows**. The survey clock continued through combat and death. There is no test of name or position coverage here. A later unit position came from another source after death and lacked a unit zone. Retain the exposed observation position separately from that target, the marker and the return location. Never use this visit as an empty-site result.

The operator declined the standard angel confirmation and attempted to reach the body. The user recovered the character. Independent live health and location checks confirmed the original character alive in Sanctum while the last saved journal still showed zero HP. The client also showed a redundant return offer. The exact recovery actions were not observed. See [Guardian recovery](LIVE_ADVENTURES.md#guardian-death-and-return-to-sanctum).

The later reload preserved another player change 19.40 seconds after the zero-health save on the add-on clock. It retained the marker about 368 m away, 0/12, no target and no hits. The position coincides with a mapped respawn pad, with a candidate surface about 0.04 m below the player. The timing agrees with the recorded graveyard sequence. Keep this point as recovery context. It gives no NPC site, personal progress, action, proof of resurrection or negative evidence for the hunt. See [height review](IA_DISCOVERY.md#where-the-recorded-feet-were-above-terrain).

### Recovery checks in 0.7.16

Measured offline on LEGION using the two staged wheels, a synthetic Lua 5.1 client and the same six visible units. Each version ran 12 repetitions of each 60 s case in alternating order, 60 update callbacks per simulated second, two repeated availability notifications per second. The full update cost below includes only ticks that sampled the player. The timing includes the Lua host boundary and differs from the optional scanner slices below. It cannot predict live FPS.

| Synthetic case | Detail rows in 0.7.15 → 0.7.16 | 0.7.16 elapsed and stop | p95 in µs, old → new | p99 in µs, old → new |
| --- | --- | --- | --- | --- |
| Quiet | 250 → 250 | 60.00 s, time limit | 194.2 → 196.2 | 285.5 → 296.3 |
| Combat from 10 s until death | 44 → 44 | 10.08 s, combat | 167.6 → 168.4 | 269.6 → 266.1 |
| Lethal first sample at 10 s | 46 → 46 | 10.08 s, player down | 152.1 → 167.6 | 239.0 → 248.5 |
| One second of combat at 10 s | 250 → 44 | 10.07 s, combat | 212.6 → 189.0 | 304.3 → 279.1 |

The earlier companion used all 60 seconds in every case. Quiet runs had identical lookup, list, single-unit, batch and row counts. When combat cleared, the candidate skipped two lists, two lookups and 99 batches. It does not resume or command an escape. Detection times are specific to this simulated schedule. The [packaged tests](../tests/live_addon.lua) also cover missing books, death without combat, stale frames, home confirmation, changing actors and an unavailable or differently bound Soul Recall. The later Kingsward visit verified the guide while alive in Sanctum. No live death, angel interaction or in-combat cutoff occurred with 0.7.16.

## Restoring Sanity in Wayward Thicket

One stationary 60.0-second observation on build 1185 used installed 0.7.14. The preview recognized `faeries` for [Restoring Sanity](https://rift.magelo.com/en/quest/1968818743/Restoring-Sanity). A Faerie Deviant was visible at the start, midpoint and close. Setup movement and defense ended before the timer started. There was no directed input during the minute. Shared progress changed from 2/10 to 3/10 with zero personal hits. This does not establish which creature advanced the task.

| Signal | What the minute established |
| --- | --- |
| Two sweeps, eight list comparisons, seven detail batches | Ten detail samples split evenly between the regular and urgent queues. The observer counted 22 availability notifications. No errors, duplicates or overflows. |
| Two player samples and eight full named non-player samples | All eight non-player responses had the requested ID and lacked a unit zone. No conflicting zone or incomplete detail was reported. IDs can repeat. |
| Zero same-zone names and zero measured NPC positions | The zone guard ran before text and distance checks. The saved data cannot link the visible nameplate to any particular reply. The importer records no failed site. |
| Observer inside the indicator | The center was 79.60 away horizontally and 10.18 higher, with radius 120. These are client coordinates relative to the marker. No distance to a live NPC was measured. |
| Fifteen timed slices, zero measured peak | The clock did not resolve work cost. The wall timer and stop reason still confirm the observation length. |

The [unit detail reference](https://www.seebs.net/rift/pts/inspect_unit_detail.html) lists the zone separately. The cause of its absence here is unknown. A nearby [Satyr Carouser](https://rift.magelo.com/en/npc/1325694601/Satyr-Carouser) illustrates a second risk. Historical positions for this bystander were inside the indicator and another quest concerned satyrs. A nearby historical point cannot substitute for the active quest and a current identity check.

## Missing unit zones in 0.7.15

The [0.7.15 observer](IA_DISCOVERY.md#passive-ia-survey) distinguishes five synthetic populations that reproduce the same 19 recorded scheduling counters, 15 work slices, detail counts and empty sighting history from 0.7.14. This tests the information retained by each version. None of the synthetic positions or names below identifies a live response.

| Synthetic input for eight replies | Distinct keys | Name hints | Full positions | Beyond 120 in 3D by coordinates |
| --- | ---: | ---: | ---: | ---: |
| Faerie with a role, nearby | 7 | 8 | 8 | 0 |
| Same label, repeated replies | 2 | 8 | 8 | 0 |
| Bystander without coordinates | 7 | 0 | 0 | 0 |
| Singular Faerie, farther away | 7 | 8 | 8 | 8 |
| Nearby unrelated creature | 7 | 0 | 8 | 0 |

All five produced zero eligible sightings and zero follow-ups. Only one of fifteen controls changed when comparing versions. A hostile Faerie Deviant inside the circle with the correct zone went from `unrelated` to a rejected `name_variant`. A missing or different zone still blocked every name. The earlier live rows never reached that spelling check.

The four archived survey imports reproduced their previous results. In a separate synthetic test of all retention limits together, the importer preserved 128 completions, 192 changes and their locations. The 16 scenes held 64 examples without unit zones alongside the ordinary ring of 64 eligible sightings. Only the latter entered the catalog. The compact test literal used 153,535 bytes and 53,071 tokens. This test used a longer scheduler trace to fill each ring, with no change to the 60-second UI limit.

### Cost of the 0.7.15 candidate

On LEGION, three passes compared the two packaged versions on the same 11 scenarios, six methods and three repetitions of 60 modeled seconds. All 594 paired trials agreed on behavior, first-match timing, API calls and queue measurements. There were zero false matches and zero reads in suspended conditions. Times below are measured on the host in milliseconds per modeled update with a list or detail call. The last column counts scenarios within both provisional limits, 0.25 ms p95 and 0.50 ms p99, in each pass.

| Method | p95 | p99 | Slowest | Within both limits |
| --- | ---: | ---: | ---: | --- |
| Active scanner with 0.7.15 | 1.253–1.339 | 1.537–1.785 | 2.935 | 1 / 1 / 1 |
| 0.7.14 passive, 8 at 48/s | 0.077–0.081 | 0.160–0.172 | 0.775 | 11 / 11 / 11 |
| 0.7.15 passive, 8 at 48/s | 0.061–0.066 | 0.151–0.153 | 0.437 | 11 / 11 / 11 |
| 0.7.15 passive, 16 at 48/s | 0.121–0.129 | 0.255–0.262 | 0.464 | 11 / 11 / 10 |
| 0.7.15 passive, 24 at 48/s | 0.177–0.185 | 0.320–0.334 | 0.994 | 9 / 9 / 9 |
| 0.7.15 passive, 8 plus map | 0.064–0.068 | 0.208–0.221 | 1.292 | 10 / 9 / 10 |

The two eight-row passive versions each issued 420 lists and 17,982 detail batches for 137,241 rows. The highest rolling count was 48. Median retained Lua memory rose from 30.26 to 30.93 KiB. The shared text normalizer now trims at most one collapsed separator per end. The survey reuses the resolved group and compares each hunt label once. The previous and current functions agreed on 81,925 normalization inputs and 17,440 name pairs.

A separate stress test used 1,920 full non-player records without unit zones. Three repetitions with ordinary names, role names, churn or long skipped names gave p95 up to 0.099 ms and p99 up to 0.313 ms. Queue profiles matched the previous version in every case. No extra specifier or owner request was made. A 60-case text stress test varied label shape, length and instruction. All 60 met both percentile targets in this pass, with the slowest single update at 1.954 ms.

**Timing varies across passes.** In a separate boundary test with a different matching 64-byte role label for every unit, p95 was 0.260 ms and p99 was 0.416 ms. That exceeds the p95 target. These measurements include the Lua 5.1 test double and Python call overhead. They do not include the actual game engine. Keep eight rows per batch and measure in the client before considering a larger budget.

## Visible NPCs in Scarwood Reach

One separate 60.0-second 0.7.13 window on build 1185 tested [Everything Is Better With Bacon](https://rift.magelo.com/en/quest/1360625360/Everything-Is-Better-With-Bacon). The preview resolved `rooteater boars` and four named bystanders were visible in Perspice. The last preview showed 6/9. The first image after the automatic stop showed 7/9 and the same four names. These observations bracket the window. They establish neither the time of the shared change nor continuous visibility. The controller and link stayed off. There were no directed inputs during the minute and no recorded personal hits.

| Evidence | Result |
| --- | --- |
| Two full sweeps and eight comparisons | Seven newly listed IDs relative to the comparison baselines. Zero observed availability events. |
| Seven detail batches, 19 requested rows | Eleven missing or invalid details or IDs, six player rows and two absent or unequal zone values. Rows can repeat. |
| Same-zone non-player details available for name comparison | Zero. No match, range estimate or failed site. No mapping between screen names and requested IDs. |
| Ten timed updates with list or batch work | Peak 244.14 µs, zero errors or overflows. Too sparse for a sustained timing claim. |

The indicator center was 187.40 away horizontally with radius 100. Of 64 distinct historical [Rooteater Boar](https://rift.magelo.com/en/npc/894235608/Rooteater-Boar) XZ pairs inside that indicator, four were within 120 of the earlier Spice Road position and none within 120 at the final stop. Their nearest horizontal distances were 92.20 and 121.03 respectively. These integer map points lack verified heights, timing and current occupancy. The 120 comparison is in uncalibrated client coordinates. The passive observer can already record farther results. This window lost coverage before distance could be tested.

## Detail diagnostics in 0.7.14

Four synthetic response patterns reproduced the same 0.7.13 outcome and 14 scheduling counters. The [new scene counts](../scripts/ia_field/README.md#retained-observation-study) distinguish all four in an offline wheel replay. They cannot recover the original responses. In separate positive controls, a fully available, unowned, hostile singular boar was detected at both modeled distances. The four bystander names remained unrelated. Those controls use invented unit details.

Three passes per version used 11 scenarios, six methods and three repetitions of 60 simulated seconds, yielding 594 paired trials. All per-trial results agreed except time cost and memory measurements. Match timing, request counts and queue behavior were identical. The table shows the range of pooled percentiles across passes and the worst individual list or batch slice on LEGION. All times are milliseconds.

| Method | p95 | p99 | Worst | Cases within both limits by pass |
| --- | ---: | ---: | ---: | --- |
| Active scanner, unchanged, measured with 0.7.14 | 1.654–1.690 | 1.797–2.064 | 3.550 | 1 / 1 / 1 |
| 0.7.13 passive, 8 at 48/s | 0.076–0.078 | 0.161–0.164 | 0.546 | 11 / 11 / 11 |
| 0.7.14 passive, 8 at 48/s | 0.075–0.076 | 0.161–0.171 | 0.572 | 11 / 11 / 11 |
| 0.7.14 passive, 16 at 48/s | 0.145–0.152 | 0.270–0.294 | 0.791 | 11 / 11 / 11 |
| 0.7.14 passive, 24 at 48/s | 0.222–0.229 | 0.380–0.393 | 0.677 | 9 / 9 / 9 |
| 0.7.14 passive, 8 plus map | 0.076–0.077 | 0.219–0.224 | 1.565 | 10 / 9 / 9 |

Each eight-row passive version issued 420 lists and 17,982 detail batches covering 137,241 rows. Median retained Lua memory across trials rose from 28.85 to 30.26 KiB. No rolling modeled second exceeded 48 rows. No tested method produced a false match or a suspended read. Host variation affects small timing differences. These simulations neither measure game FPS nor verify live behavior on 0.7.14.

## Live observation on 0.7.13

On build 1185 the observer declined a stage with no searchable subject during setup. After a transfer to Vengeful Sky it accepted the hunt term on [Deregulation](https://rift.magelo.com/en/quest/-93123605/Deregulation). A single stationary window ran for 60.0 seconds and ended automatically. The counter stayed at 0/6. No movement, targeting, combat or interaction was directed during the window.

| Recorded signal | Interpretation |
| --- | --- |
| Two sweeps and eight membership comparisons | Ten unit lists with zero new IDs from comparisons |
| Two detail batches, one player row each | No named unit exposure, no eligible near or far sample and no site failure |
| Zero errors and overflows | No observed queue loss in this sparse scene |
| Eleven timed list or batch slices, maximum zero microseconds | The clock did not resolve a cost. Both percentile checks remain unknown. |
| Marker center 247.10 horizontally away, radius 150 | The closest edge was 97.10 away. Neither distance identifies an NPC. |

The [Steppes of Infinity index](https://rift.magelo.com/en/zone/798793247/Steppes-of-Infinity) suggests several Stormgrafted names. Of the four mapped names compared, only [Stormgrafted Keeper](https://rift.magelo.com/en/npc/730623284/Stormgrafted-Keeper) had historical positions inside this indicator. The closest such pair was 207.75 horizontally from the landing. The quest page supplied no direct NPC link. A synthetic replay of the same stage classified the bare subject as a match and all five tested role names as unrelated. The live observer received no NPC to test. Keep role names as hypotheses until independently verified.

The local render mesh agreed with the landing height. At the indicator center it was roughly 64 lower than the marker. None of 25 sampled approaches passed the existing terrain checks. Elevated structures, alternate paths and actual credit remain unresolved. Distances here use client coordinates, with XZ horizontal and Y vertical.

## How much fits in a minute

In a separate 48-case simulation with a fixed roster and the test subject last, at 60 frames per second a 1,920-ID list yielded the first sighting at 39.83 seconds and a repeat at 40.00. Eight seconds of simulated combat split the scene and left 192 of those IDs unseen. A steady 2,880-ID list yielded one sighting and no repeat. A steady 3,600-ID list never finished. These checks exercise scheduling with a deliberately visible subject. For a field decision, record completion of each sweep, names exposed, first and repeat matches, interruptions and changes of position or stage.

## Synthetic performance comparison

At 48 rows per second the eight-row configuration met both provisional timing percentiles in 10 workloads on all three passes of the original comparison. The eleventh, a sparse scene, passed once in three tries. It can obtain a second reading of a distant candidate within 350 ms. An unknown unit late in a large initial list can miss a 30-second search window.

This is a synthetic comparison. No RIFT process, field input, user data or network participated. The measurements include Lua, local API doubles and the Python/Lua call boundary. They exclude the actual game engine, its event delivery, rendering, the rest of the add-on, the OS input path and any future communication bridge. **No live FPS, useful detection distance or gameplay success follows.** The 20.283 ms historical native position acquisition is a different operation on an older build.

## Follow-up with 0.7.13 source

After the 0.7.12 marker-only observation, the 0.7.13 source passed a shorter offline repeat. Each of three passes ran the full 11-case benchmark with six methods, `--repeat 3 --seconds 60`, for 594 synthetic trials in total. These figures cover modeled list or batch slices. The deployed 0.7.12 window produced no such slices.

| Method | p95 range, ms | p99 range, ms | Worst, ms | Workloads within both by pass |
| --- | ---: | ---: | ---: | --- |
| Existing active scan | 1.697–1.706 | 1.964–2.048 | 2.839 | 1 / 1 / 1 |
| Passive, 8 at 48/s | 0.076–0.079 | 0.158–0.168 | 0.621 | 11 / 11 / 11 |
| Passive, 16 at 48/s | 0.150–0.180 | 0.262–0.312 | 0.592 | 11 / 11 / 9 |
| Passive, 24 at 48/s | 0.225–0.228 | 0.369–0.388 | 0.686 | 9 / 9 / 9 |
| Passive, 8 plus map | 0.075–0.084 | 0.210–0.241 | 4.168 | 9 / 10 / 9 |

The eight-row observer stayed within 48 rows per rolling modeled second. In the 1,920-unit crowd its latest first detection was still 39.83 seconds. Keep the current budget and evaluate real client costs separately. Differences between benchmark sessions can reflect host conditions and trial counts. The longer comparison below predates these changes.

## Time spent per slice

A slice here is a modeled frame containing a unit list or batch detail request. Per-method percentiles pool only those slices. The current scanner's many single-winner rechecks would obscure the cost of full searches. The last column of the detailed first-pass table separately includes every measured tick, including event delivery, snapshot iteration, rechecks and idle calls, averaged over the modeled time. A shorter slice can come with more calls.

We ran the full comparison three times on the same source. Each pass included 594 one-minute trials and 72 six-minute trials. The detailed tables show the **first pass**. Match times, peak queue size, rolling row counts, API requests and urgent service counts agreed across all three passes. Wall time varied. Below are the pooled one-minute list or batch timings across the three passes.

| Method | p95 range, ms | p99 range, ms | Worst, ms | Workloads within both by pass |
| --- | ---: | ---: | ---: | --- |
| Current | 2.454–2.505 | 2.702–3.486 | 4.879 | 1, 0, 0 |
| 8 | 0.117–0.128 | 0.238–0.240 | 1.435 | 11, 10, 10 |
| 16 | 0.234–0.316 | 0.411–0.427 | 1.193 | 8, 8, 8 |
| 24 | 0.333–0.371 | 0.556–0.585 | 2.257 | 7, 6, 7 |
| 8 + map | 0.119–0.120 | 0.292–0.315 | 2.353 | 9, 9, 9 |
| 8 at 96/s | 0.107–0.110 | 0.168–0.220 | 1.520 | 11, 11, 11 |

### First pass in detail

| Method | Slices | p50 ms | p95 ms | p99 ms | Worst ms | Within both / 11 | ms / modeled s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 5832 | 0.663 | 2.454 | 2.702 | 4.879 | 1 | 1.339 |
| 8 | 18060 | 0.024 | 0.117 | 0.238 | 1.435 | 11 | 0.361 |
| 16 | 9087 | 0.042 | 0.234 | 0.411 | 1.193 | 8 | 0.355 |
| 24 | 6066 | 0.061 | 0.333 | 0.556 | 1.293 | 7 | 0.350 |
| 8 + map | 18060 | 0.024 | 0.120 | 0.292 | 2.196 | 9 | 0.372 |
| 8 at 96/s | 25896 | 0.023 | 0.107 | 0.168 | 1.520 | 11 | 0.389 |

- The provisional limits are **0.250 ms p95 and 0.500 ms p99**. The eight-row sparse p95 was 233.9, 253.5 and 271.3 microseconds across 54 slices per pass. Its p99 stayed below 0.371 ms. The 16- and 24-row settings missed one or both limits in sparse, crowd and hunt tests. The 24-row setting also missed in burst and once in loading. Mapped preparation missed in sparse and loading cases. Worst stalls are reported even when the pooled percentiles pass.
- Across all frames with optional work, including event handling and cursor advances, eight-row p95 and p99 were 0.097 and 0.126 ms. For the current scanner including its single rechecks and assist lookups, the corresponding figures were 0.731 and 2.414 ms. Each method has its own mix of work. No idle tick contributes to those percentiles.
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
- The mapped experiment made a real SQLite stage query, then checked fresh positions and templates against reviewed hints. It never injected an ID into the queue. The identical first-match times are expected. Across 108 preparations, the cold median was 0.558 ms and p95 was 0.737 ms. Preparing one exact stage and recomputing distances on a repeat query took 0.039 and 0.054 ms respectively. Across all three passes the cold p95 ranged from 0.737 to 0.804 ms and the prepared p95 from 0.054 to 0.063 ms. The absent scene deliberately returned stale map hints and zero validated matches. Do the cold preparation outside the frame loop.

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
| Sparse | 24 | 0.33 | 0.33 | — | 1 / 22 | 456 / 387 |
| Crowd | 128 | 37.00 | 39.83 | — | 2 / 153 | 2847 / 2654 |
| Burst | 320 | 13.17 | 13.83 | 7.83 | 180 / 204 | 1490 / 1058 |
| Churn | 133 | 15.67 | 17.17 | 0.17 | 89 / 113 | 1382 / 1510 |
| Missed event | 129 | 9.33 | 9.83 | 0.33 | 3 / 27 | 997 / 919 |
| Loading | 128 | 9.33 | 9.83 | — | 2 / 28 | 1032 / 1011 |
| Combat | 128 | 9.33 | 9.83 | — | 2 / 28 | 1032 / 1005 |
| Absent | 128 | 9.33 | 9.83 | — | 1 / 42 | 1028 / 983 |
| Distant | 128 | 9.50 | 10.00 | — | 1 / 28 | 1028 / 882 |
| Hunt | 128 | 9.33 | 9.83 | — | 1 / 22 | 1073 / 966 |
| Overload | 257 | 56.83 | 59.83 | 1.17 | 96 / 292 | 3393 / 3883 |

### Six-minute stress runs

Each of four workloads ran three times for each method. The table shows the eight-row observer. Cancelled means a queued ID lost availability before service. A short-lived arrival can disappear without being read. An overload of 120 arrivals/s cannot be completely serviced at 48 rows/s.

| Workload | Urgent | Baseline | Cancelled | Pairs | Max urgent s | Max age s | Retained KiB | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overload | 8637 | 8643 | 34434 | 0 | 1.17 | 79.98 | 322.9 | 4061.8 |
| Churn | 7197 | 5804 | 214 | 0 | 0.17 | 17.33 | 185.3 | 1855.6 |
| Absent | 0 | 5760 | 0 | 0 | — | 9.83 | 95.7 | 1530.9 |
| Distant | 0 | 5760 | 0 | 12 | — | 10.00 | 97.7 | 1553.9 |

Both queues made progress under overload. The longest eight-row list or batch stalls in the three 360-second passes were 1.238, 1.278 and 1.797 ms. The simulator drives the underlying scheduler directly. The actual opt-in panel has a 60-second limit. The simulated rolling row cap held across gaps. The Lua tests also inject oversized callbacks, repeated changes within one frame, removals during both kinds of snapshot, interrupted player samples and dropped events. Across all **1,782 short and 216 long** trials there were no false nearby matches or detail calls during simulated loading or combat. This is evidence for the tested cases only.

## Experiment details

The [driver](../scripts/ia_field/bench_discovery.lua) constructs a fresh Lua environment for each trial's Taxi modules and subjects both strategies to the same population changes. The current strategy runs the unchanged linked `findNearby` at a nominal 10 Hz. The passive observer receives a 5 Hz player sample, a 60 Hz synthetic update opportunity and the relevant availability events. Detail requests allocate a return table with prebuilt rows. List calls copy the available ID/specifier map. Generating new world events happens outside timed calls. The benchmark includes name, role and ownership decoys, partial availability and a changing specifier. API arguments, unsupported subjects and verified gameplay remain separate matters.

Sparse starts with 24 IDs. The ordinary population is 480 and the crowd is 1,920. Burst delivers 192 IDs in three callbacks. Churn rotates 20 IDs/s and overload rotates 120/s against the crowd. Missed event adds an ID silently at 4 s. Loading spans 2–7 s and combat spans 2–9 s, both with the subject arriving at 5 s. The hunt uses distinct unrelated creature names. Each trial starts with a fresh observer and fake client state. The ID permutations cover early, middle and late positions in lexicographic order. The numeric times are specific to these fixtures and this host.

The [measurement tool](../scripts/ia_field/bench_discovery.py) records full counters, workload timing distributions, rolling budgets, API ages, memory and source digests in private JSON. Python 3.14, Lupa 2.9 and Lua 5.1 were used on Windows. Results were collected without server traffic. Hosted CI checks logical invariants with the installed add-on and does not assert host-specific elapsed times.
