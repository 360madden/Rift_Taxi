# IA objective discovery

[Passive map comparison](IA_MAP_DISCOVERY.md) ranks current search circles from the journal and can use reviewed terrain and older positions. It reuses the existing observation budget. Saved geography can guide a search even if the client returns no named unit. See the [0.7.21 field evidence and 0.7.22 offline results](IA_SURVEY_RESULTS.md#standard-and-intrepid-in-0722) for Standard and Intrepid IA. The earlier live observations below predate the map implementation.

Build 1185 has no verified method here for identifying a relevant entity beyond 120. The first [0.7.13 hunt](IA_SURVEY_RESULTS.md#live-observation-on-0713) returned only players. A [second hunt with four visible NPCs](IA_SURVEY_RESULTS.md#visible-npcs-in-scarwood-reach) still yielded no usable NPC names. In [Wayward Thicket](IA_SURVEY_RESULTS.md#restoring-sanity-in-wayward-thicket) the 0.7.14 survey showed why that window lacked coverage. Eight named replies lacked unit zones, so the distance check never ran. In [Kingsward](IA_SURVEY_RESULTS.md#halcyon-gates) the 0.7.16 observer saw two named replies for one ID inside the objective area, both without a unit zone. The selected Devotee was a separate observation. A range study needs an API name paired with a position, task eligibility and repeat observations. [Performance comparison](IA_SURVEY_RESULTS.md) · [Current handoff](HANDOFF_CURRENT.md) · [Reproduction](../scripts/ia_field/README.md#reproduce-discovery-checks)

The [0.7.22 Intrepid field study and 0.7.23 replay](IA_SURVEY_RESULTS.md#intrepid-vessel-study-and-0723) distinguish a visible prop from a usable mouseover ID. The [room checks](IA_MAP_DISCOVERY.md#intrepid-rooms-in-0723) explain why the same highlight can include many similarly named models and why the terrain under an indoor encounter can be unreliable. No new unit range or verified interaction site follows from those observations.

## What the available readers can establish

| Client | Player observation | Loaded candidates | Use in Taxi |
| --- | --- | --- | --- |
| Earlier 1935A05C | RR2 core build allowlist | Passes the core identity test only | No matching session in this study |
| 1179 / DF954B79 | Historical exact build | Ten retained position and nearby name captures | Analyze the originals offline |
| 1182 / DE789D4C | Separate player lookup | Fails the core identity test for the nearby position source | No loaded-unit path |
| 1185 / 7F9D9708 | Taxi player position and two facing bases | No qualified RR2 position source for nearby names or levels | Keep nearby native reads disabled. Use public API observations only |

These are executable SHA-256 prefixes. The LEGION manifest on 27 December 2026 was STABLE-1-1185-a-1256718. RR2 revision `0a2ce11` gates the position reader and level command on `CurrentBuildPlayerLookup.IsCoreBuild`. The name command requires the matching retained position source. Qualifying the local player does not establish the other layouts or freshness. No game process was sampled in this study.

## Range from retained 1179 samples

From the Taxi root run `python -B -m scripts.ia_field.range_audit PATH` on the private directory containing original RR2 nearby bundles. It checks source digests, owner, time order and joins, then emits only aggregates. The two sets of counts below use XZ distance and 3D distance from the same self sample. Intervals include their upper boundary. World coordinates have no independent meter calibration here.

| Distance | XZ samples | XZ candidates | Distinct XYZ in XZ group | 3D samples | Paired name requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Up to 120 | 304 | 202 | 131 | 302 | 113 |
| 120 to 200 | 76 | 44 | 11 | 78 | 0 |
| 200 to 400 | 52 | 32 | 17 | 52 | 0 |
| 400 to 1,000 | 0 | 0 | 0 | 0 | 0 |
| Over 1,000 | 110 | 66 | 11 | 110 | 0 |

- 3,155 entries examined in six process and self sessions, no unit limit reached. Of 542 non-self samples, 343 distinct session/unit keys gave 344 key and address pairs. A reused address can still hide a changed actor. One XYZ can have many occupants. Distinct counts cannot always be summed across bands.
- 198 observations repeated a previous pair, all after gaps over 30 seconds. Ten changed XYZ. Compared with the player, 50 observations were over 24 lower, 382 within 24 vertically, 110 over 24 higher. All 542 lack verified zone, simulation age and IA relevance. A static point is insufficient to label an entity stale or alive.
- 429 samples were never queried for names. Of 113 requests, 10 were cache misses and one had an empty fallback. 102 yielded candidate text, 25 distinct template keys occurred in requests, 66 level candidates. The largest XZ distance with a name was 34.98. The older acquisition selected within 35 or 45. **All 238 samples beyond 120 XZ were unqueried**, representing 142 candidates at 33 distinct XYZ. The maximum XZ of 2,511.87 and 3D distance of 2,512.98 do not establish useful detection range.
- The historical median position acquisition took 20.283 ms. Same-row position completion to name completion took 327.403 to 1,315.449 ms, median 534.798 ms. 110 of 113 exceeded the 350 ms status window. This comparison measures sequential read latency only. No name authorizes action.
- No replayable matching RR2 NPC survey wires were found. All seven Taxi trials are later than the retained native sessions. There is no paired recall measurement for the add-on or for build 1185.

## Distance at the first destination sample

The [stage archive](IA_DEVELOPMENT_HISTORY.md#survey-saves-and-stage-positions) supplies 503 distinct journal changes. A 28 December offline review read the original order in each of 36 saved journals. An eligible pair required two adjacent observed positions in different zones with increasing frame time and the same full quest key, title, typed slot, normalized instruction and total. Dedupe both points together. There were 22 pairs out of the Sanctum zone and two in the reverse direction. The latter are excluded below.

| Shared progress at the boundary | Pairs | With marker | Center beyond 120 m XZ | Center beyond 120 m 3D | Nearest edge beyond 120 m XZ | Already inside in XZ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Zero on both sides | 14 | 14 | 8 | 8 | 3 | 5 |
| Positive after transition | 5 | 5 | 1 | 1 | 0 | 4 |
| No usable counter | 3 | 2 | 1 | 1 | 1 | 1 |
| Total | 22 | 21 | 10 | 10 | 4 | 10 |

Horizontal edge distance is the greater of zero and center separation minus the reported radius. Distances use approximate metres. With multiple areas this measures only the recorded marker. The observed pairs can bracket a long gap and cannot certify a fresh departure, immediate landing, credit, travel or a visible NPC. No sample in the change set had a separate unit XYZ. The six records with markers while still in the Sanctum zone show why the observer's location must stay separate from the marker.

Start with the applicable area, stage and supported terrain. Of ten first positions with distant centers, six already had the nearer edge within 120 m. Enlarging a local unit query cannot establish a route or make an unpublished entity appear. Three of the four remaining areas had no zone tiles in the pinned 1182 sight layer. In the fourth, Storm Chasers, 29 of 72 evenly spaced points eight metres inside the circle were within the 210 m travel radius. None of those 29 had a floor in that layer. Missing coverage leaves a route unresolved.

The same offline review compared just the passive Lua name plan across 0.7.16, 0.7.17 and 0.7.18. All three agreed on the 121 objective-labelled samples across five names and gave no match on the 143 attacker and two assist samples. The other 237 had no classified name. Enthralled Howler matched 14 rows for Dustwind Howlers and remained an attacker in 37 rows for Drilling for Gems in the same zone. These labels came from related rules. This is a regression check with no independent measurement of unseen NPCs or credit.

## Ground at the first destination

The [arrival comparison](../scripts/ia_field/README.md#compare-arrivals-across-zones) uses a private build 1185 render survey. It covers the selected historical positions. It has no role in the runtime planner. A second decode reproduced 84 of 85 requested tiles. The remaining Iron Pine Peak margin mesh failed the regular grid check both times. The export keeps 2,206 masked cells unknown. World selection used retained zone associations and full zone keys. Coordinates alone are ambiguous between worlds.

| Player sample | Older 1182 sight layer | Selected 1185 ground |
| --- | ---: | ---: |
| All 503 changes, floor near recorded feet | 341 | 457 |
| First outbound destinations, floor near recorded feet | 10 of 22 | 21 of 22 |
| Changes without a floor reading | 119 | 0 |

The 1185 selection preserved all previous matches. Of 93 distinct zone and XYZ positions, 81 match. The remaining 12 account for 46 changes. The height check allows a narrow floor interval and a small foot offset. A platform, ambiguous slope or different surface can defeat it. For example, the Truffle Beasts observation is about 21 m above the sampled ground. Keep the original player position. These tiles were chosen using the archive itself. Coverage of a new IA remains unknown.

For 21 marked destinations, 17 disks have all terrain cells. All six survey saves have matching feet and all seven saved disks have complete ground coverage. Saves can be later than the first destination sample. The four most distant recorded edges illustrate why center height alone gives poor guidance. Distances and vertical changes are approximate metres relative to the first recorded destination position.

| Task | Center XZ | Near edge XZ | Marker Y change | Ground change at edge | Bare terrain on the near side |
| --- | ---: | ---: | ---: | ---: | --- |
| Clearing the Road, area 2 | 222.06 | 132.06 | −36.54 | +1.44 | 13 of 25 pass, 10 uncertain, two outside search height |
| Care No More | 203.79 | 178.79 | +0.18 | +2.34 | Four of nine pass, five uncertain |
| Storm Chasers | 221.54 | 141.54 | −8.86 | +9.62 | Three of 25 pass, 21 uncertain, one outside search height. Twelve disk cells missing |
| Anima Deconstructed | 211.81 | 161.81 | +105.66 | +74.49 | All 21 fail height. The [whole disk](#why-cape-jule-stopped) exceeds the vertical allowance |

These checks use the planner's near-side fan with a one-metre sweep, an 18 m search band and the existing 210 m radius, 24 m vertical and 320 m path limits. The earlier 72-point ring used a different sampling pattern. An unsuccessful fan alone leaves other approaches unresolved.

**Kingsward.** The first recorded area agrees with area 2 at the later save. Projecting the other saved area from the same start puts its edge 139.86 m away, about 18.03 m lower. All 25 inset approaches there failed the search height test. Together with [the mapped Devotees and camp observation](IA_SURVEY_RESULTS.md#halcyon-gates), area 2 is the stronger place to look for this case. Neither circle establishes a safe approach, a named API result or personal progress. The later save cannot establish when the other area first appeared.

**Obstacle control.** For Goblin War Council, all seven sampled approaches passed on bare ground in both builds. Restoring the mapped objects on the very same 1182 ground produced contact on all seven. In the Iron Fall survey, all nine corresponding bare-ground passes also lost clearance when objects were included. Static ground can expose height problems. It cannot certify a path, a bridge, water, live enemies or line of sight. No deployment or movement limits changed.

## Where the recorded feet were above terrain

A second [offline height review](../scripts/ia_field/README.md#check-player-heights) examined the 46 mismatches. It kept all 503 recorded XYZ samples and their original terrain classifications. The existing foot-height probe runs from 3 cm above the observed feet to 13 cm below. This review checks for a shallow triangle under the exact XZ. It excludes boxes, trees, steep faces, missing cells and neighboring positions. It makes no judgment about connected support, head clearance, membership in a stage or legal travel.

| Height evidence | Distinct zone and XYZ | Journal changes |
| --- | ---: | ---: |
| 1185 terrain agrees | 81 | 457 |
| Candidate face in the existing 1182 sight layer | 9 | 43 |
| Candidate face from standard 1185 placement and older template | 1 | 1 |
| Candidate face requiring experimental reference interpretation | 2 | 2 |

At these 12 positions the nearest qualifying surfaces were 0.025 to 0.111 m below the recorded feet. None of 72 controls at the same XZ, with Y shifted up or down by 0.5, 1 or 2 m, matched an object face. The data was selected to investigate known mismatches. This is a consistency check on those positions. The two Truffle Beasts samples share one XZ and differ in height. Both are close to the same candidate structure about 21 m above terrain. The remaining supplementary match is a [Morban recovery position](IA_SURVEY_RESULTS.md#morban-and-recovery).

### The Kingsward arch

In six Kingsward tiles, 654 build 1185 placements were compared with the pinned 1182 template database. The standard workflow linked 56 placements to shapes. A separate experimental workflow added 268, including signed references cross-checked with the placement text. Reversing tile order reproduced all 324 numerical projections. The data is incomplete and static.

| Area 2 from the same recorded start | Pass | Contact | Uncertain | Outside search height |
| --- | ---: | ---: | ---: | ---: |
| Bare terrain | 13 | 0 | 10 | 2 |
| Standard objects | 5 | 15 | 3 | 2 |
| Including experimental objects | 0 | 23 | 0 | 2 |

All 23 first contacts in the last row were on a single sloping foundation face. Omitting the foundation from a copy still gave 15 contacts on arch geometry and eight on stairs. Both the first journal position and the independently saved landing gave the same counts. Area 1 failed search height on all 25 approaches in all three models.

At the separately recorded arch position the player was 2.98 m above terrain and about 0.08 m above that candidate face. Along a straight comparison from the landing to the arch, the two surfaces crossed around 9.9 m from the start. The actual path between observations is unknown. At 12 of the 23 sampled foundation edges a shallow arch surface lay about 0.06 m lower while terrain lay more than 3 m below. The model can count a raised floor as contact. Neither deleting the obstacle nor substituting its height gives a qualified route.

The original camp save still projects an open line to the later selected position about 20.15 m away in all three models. This says nothing about earlier API membership or kill credit. The next useful movement evidence would be continuous player heights at a transition between terrain and a raised surface. No movement or scanner decision changed here.

## What a published target means

`client.lua` samples the actual target independently. Optional active search inspects up to 48 new client-listed IDs per second plus a previous winner, with intervening winner rechecks. It can be suppressed by a hold, combat, another qualified target, an incomplete journal or the post-use delay. Eligibility still requires the specific task rules and a 3D distance at most 120. A false specifier can represent an unaddressable unit. Losing an addressable specifier or gaining an owner revokes that candidate.

`link.lua` has one destination. It prefers a selected interaction or combat reason, then nearby guidance, then the journal marker. The target tag describes the selection. In 4,025 retained frames, the published sources were 1,568 markers, 833 attackers, 1,622 objective targets and two empty. Zero nearby publications cannot distinguish a missing unit, a rejected candidate, a masked winner or selection by another search path.

The passive review in `discovery.lua` preserves these distinctions without changing the target, bindings or packet. Run the installed-wheel checks in `tests/check_live_addon.py` with Lua 5.1. Synthetic regressions exercise these cases.

| Signal | Required distinction |
| --- | --- |
| Living NPC | Full availability, same zone, ownership, relation, state, name and applicable task |
| Healthless prop | Neutral, unspent and near a tight indicator with known height. A radius of 50 fails |
| Loot | The actual corpse and personal loot rights |
| Destructible | A separately qualified attack, prop or explicitly granted implement |
| Tool | Retain grant, role and objective checks. A tool instruction alone grants nothing |
| Ground placement | Journal site and actual placement checks. A unit may never be listed |
| Marker only | Search area with no demonstrated unit or interactable scenery |

The phrase “Disable Storm Legion Automata” parses as an operation. The singular “Storm Legion Automaton” is only a diagnostic hypothesis. The tests require identical packets before and after that observation. A hostile with the plural spelling, a partial unit, an owned unit and a neutral healthless unit under the broad marker all fail to establish a usable interaction. No archived row identifies the object that awarded the shared tick.

## Variant reconciliation on LEGION

Run `python -B -m scripts.ia_field.variants FIELD JOURNAL [JOURNAL ...]` with the private field directory and the character's retained Taxi journals. It reuses the bounded literal importer and never evaluates Lua. It compares the admitted actor, character, zone, full quest ID, sparse index, description with only the progress fraction normalized, required total and an independently published marker with matching radius and at most half a grid step of error on each axis. The short link tags are correlation checks. Ambiguous alternatives cannot identify a selection. A matching title is insufficient.

The table counts trial frames only, excluding admission and two empty objective frames. The 27 December audit of 4,023 stage frames includes 1,568 published markers. In every row the recorded tag agreed with slot 1 and the first public objective with the displayed count suffix normalized. Two rows are hypotheses based on completion history plus the observed zone, public label and grid. They lack the original per-stage change record. History can refer to a different transfer or a group completion.

| Field suffix | Public variant | Stage evidence | Total | Marker frames | nkQuestBase |
| --- | --- | --- | ---: | ---: | --- |
| 25-1152 | [Goblin War Council](https://rift.magelo.com/en/quest/963440410/Goblin-War-Council) | Journal | 2 | 60 | Zone agrees |
| 25-1249 | [Winterguard Assassins](https://rift.magelo.com/en/quest/-18781542/Winterguard-Assassins) | Journal | 8 | 96 | Absent |
| 25-1347 | [Rimetaloned Gustriders](https://rift.magelo.com/en/quest/1309051824/Winters-Chill-Rimetaloned-Gustriders) | Journal | 6 | 35 | Zone conflicts |
| 25-1547 | [Snow Furies](https://rift.magelo.com/en/quest/354385230/Winters-Chill-Snow-Furies) | Journal | 8 | 57 | Absent |
| 26-0012 | [Frostpaw Threat](https://rift.magelo.com/en/quest/1458202380/Winters-Chill-Frostpaw-Threat) | History and label | 9 | 1,015 | Absent |
| 26-0044 | [Storm Legion](https://rift.magelo.com/en/quest/1156762499/Winters-Chill-Storm-Legion) | History and label | 6 | 10 | Zone conflicts |
| 27-0419 | [Anima Deconstructed](https://rift.magelo.com/en/quest/-87313993/Anima-Deconstructed) | Journal | 5 | 295 | Zone agrees |

Each selected NPC observation additionally needs a unique match on frame clock, player position, counters, hit counts, target tag presence and source type. The joins supplied 26 Rimetaloned Gustrider and 40 Snow Fury objective samples. They identified one Goblin Flameweaver, 23 Frostpaw Wildcat and **five Voracious Terrormaw attacker samples**. Repeated samples do not count as distinct spawns. The Anima journal contained six attacker records, one before the first trial frame. No automated disable occurred.

[Iron Pine Peak](https://rift.magelo.com/en/zone/22/Iron-Pine-Peak) and the retained field frames agree on zone 22. The two conflicting older catalog keys were indexed under 19. The two variants also share a radius-175 circle with each other. Never promote by location alone. For [Cape Jule](https://rift.magelo.com/en/zone/1770829751/Cape-Jule) the signed first four bytes agreed across all 200 compared quest keys. Five public IDs share the Anima title and instruction. None of the five pages identified an NPC or listed spawn points. The saved full key and stage identify the variant, not its object.

### Other sources and reuse

- [nkQuestBase 2.0.2](https://www.curseforge.com/rift/addons/nkquestbase) was checked as text under its stated CC BY-NC-ND 3.0 license. Archive SHA-256 starts with `a58ce9e544b5`. Of 14,416 unique quest keys, 6,529 had the IA label. Only 14 IA keys listed a giver, 1,372 a scene. In Cape Jule those counts were 1 and 3 for 132 IA keys. These fields support leads, not a turn-in, hostility or spawn assertion.
- Among 25 requested native template keys, 23 had at least one name. Three matched an English name and key prefix in the classic NPC table. Five agreed on both ID and name in the [Silverwood roster](https://rift.magelo.com/en/zone/12/Silverwood), none in Iron Pine Peak or Cape Jule. The same guard name appeared with two template keys. The earlier RiftWorld Watch study documented two of these templates, on other sessions. The original Watch catalog was absent on this host. A new page hit cannot amend an earlier source receipt.
- The [Gustrider quest](https://rift.magelo.com/en/quest/1309051824/Winters-Chill-Rimetaloned-Gustriders) links to a named NPC. That page supplied no usable spawn points in this check. Historical [Terrormaw](https://rift.magelo.com/en/npc/-98632332/Voracious-Terrormaw) locations were at least 109 from the marker center. The closest [Empyrean Automaton](https://rift.magelo.com/en/npc/-69404713/Empyrean-Automaton) point was about 826 away. The nearby weapon component in [CADRIFT's Kelrath walkthrough](https://www.cadrift.net/quests/storm-legion/cape-jule/) belongs to another task. Keep each out of the disable candidates.
- Public pages and prior catalogs are cross-checks only. No redistribution rights assumed. No third-party database, map tiles or web client in the runtime. Preserve the build or release, source, digest, role, uncertainty and reuse terms with private imports.

## Why Cape Jule stopped

The installed build-1182 survey covers 199 tiles anchored to 14 zones. Neither the Cape Jule tile coordinates nor the zone are included. The source place inventory lacks the region. Retagging an unrelated tile would be wrong. The retained data for three Cape Jule transfer locations in dataset 4479 identifies **world2**. The older mainland logical names missed every requested tile. Both manifests supplied the nine corresponding world2 terrain and placement records with matching ID prefixes and sizes.

These commands produce and review a separate owner-local survey. Use the RiftWorld authoring checkout and the directory containing the installed 1185 static manifest. Pick a fresh output path in ignored storage. No installation step or game process is required.

```powershell
python -B -m scripts.ia_field.terrain_study export $world $install $output
python -B -m scripts.ia_field.terrain_study check $output artifacts/live-ia-20261227-0419/field
```

The export independently checks manifest, source selections and numerical grid digests with the existing staged readers. The nine complete meshes produced a 1,331,735-byte ground pack with SHA-256 `2cf6e568c651b96353cb4a96fe2c26dcc46a71dfd4ce5085ca1c8c57b3b282f1`. It cannot supply collision, a water level, a bridge deck or production movement clearance.

- Ground matched the landing within 0.07. The journal center was 211.81 away in XZ and 105.66 higher. Direct ground at the center was about 78.48 higher. The nearest edge of the radius-50 circle was 161.81 away and its ground about 74.5 higher.
- All 2,064 two-unit cells touching the disk were present. Even including outside corners of boundary cells, the lowest render vertex was **51.59 above the landing**. Linear triangles cannot dip below that lower bound. All 21 near-side headings failed height. No terrain-only detour can bring this disk inside the existing 24-unit vertical allowance. The 210 horizontal and 320 path limits remain unchanged.
- The stock placement reader rejected signed references. Independent replay of complete supported records gave 328 manifest joins among 777 placements, with no fully supported origin inside the disk. A separate private comparison of signed references against template and transform IDs, literal name suffixes and the older 1182 database yielded 574 exploratory matches in total. Of 12 origins in the disk, seven had candidate bodies. Three tents and two barricades remained ambiguous because their named resources each selected two different payloads. No placement establishes a live automaton.
- In a bounded, hypothetical survey with an 18-unit vertical reserve band, 20 viewpoints had a usable rim estimate. Bare terrain put 16 within 120 in 3D of the nearest rim ground. Adding the exploratory bodies reduced this to 14. The closest distance with these bodies was 102.95. All 20 were beyond the sight model's 96-unit limit. The calculation concerns ground, not an observed unit. The original 354 recorded player positions did not move.

The offline report measures a real coverage gap and a separate movement limit. A larger search radius, a new spelling and the new ground alone would not have produced a qualified interaction on the recorded evidence.

## Private evidence and map lookup

The optional [catalog](../rift_taxi/ia/catalog.py) is a local SQLite file created only on explicit request. Neither the controller nor the add-on opens it. [Reproduction commands](../scripts/ia_field/README.md#private-history) use ordinary Taxi journals and validated grid frames. A separate import accepts small, reviewed point lists with their own terms. No third-party database ships with Taxi.

| Partition | Evidence | Default objective lookup |
| --- | --- | --- |
| Sighting | Matching journal and selected frame, an observation or a reviewed map reference | Objective role only |
| Interaction | A fully replayed counted sequence, matching release ledger, target clear, counter steps and in-run quest event | Pre-release destination, subject to the same stage and location checks |
| Rejected | Candidate with a specific failed eligibility check | Excluded |
| Failure | Incomplete search or ended trial and reason | Excluded |

Record the full stage tuple, build, typed objective key, indicator including height and radius, role, optional template and optional floor. Require exact stage, build and indicator agreement. A requested floor or template excludes unknowns. Keep the source category, digest and reuse terms. Reimporting an identical observation is idempotent. Cap each partition at 4,096 entries and at 128 per stage by default. The query reads only the requested stage and returns at most 32 sites. The file stores no live actor tags, account, character or input records.

Rank by coarse distance limits and overlap with the indicator, then evidence strength and distance. Cache only one exact set of inert rows inside a transaction and recompute positions and order for each query. Imports revoke the prepared set. A measured point within 210 horizontal and 24 vertical is still **unchecked** for obstacles, path length, slope, line of sight and current occupants. Omit neither the spatial distance nor the unknown-height flag when presenting hints. A reviewed map can suggest places to look. It cannot resolve an open-world unit ID without a current observation. Area centers, attackers, assistants, givers and receivers remain distinct. A validated location records a historical correlation with shared progress. It cannot establish who earned final credit or that the location persists.

### Retained import on LEGION

Of the seven runs, five supplied exact stages. Leave the two history-only proposals out of the catalog. Their original files remain unchanged. The 95 joined selected observations collapsed to 40 distinct positions by stage, role and name. Of these, 18 belonged to Gustriders and 19 to Snow Furies. The remaining three were attacker sites. Including five markers gives 45 sightings. Four incomplete field trials supplied failure rows. No historical rejection stream was available. **No retained trial supplied a verified interaction.** The private file measured 96 KiB and stayed byte-identical on reimport. The exact Anima objective lookup returned no candidates. Selecting the attacker role found one Terrormaw site.

## Passive IA survey

**Offline candidate 0.7.20.** [Roster diagnostics](../scripts/ia_field/README.md#roster-diagnostics) count the keys visited by the existing baseline and comparison cursors before membership and queue filters. No second pass, additional API call, or change to the 60-second window, 120 m comparison, scheduling or linked decisions. [Five synthetic rosters](IA_SURVEY_RESULTS.md#roster-diagnostics-in-0720) reproduce the same old zero-row result. Their new counters differ. The Ashora field save predates this evidence.

**Offline candidate 0.7.18.** Each retained scene can keep its [first and last fresh observer samples](../scripts/ia_field/README.md#timed-observer-positions). This separates a scan with no useful detail replies from a save after the character moved. Positions come from the same player samples as discovery. The nearest marker travels with its own sample. Scene entry also preserves up to eight existing indicators, even when the quest disappears before save. This adds no list, detail, lookup, targeting or movement requests. [Synthetic results and limits](IA_SURVEY_RESULTS.md#observer-positions-on-0718) support keeping batches of eight.

**Selection work in 0.7.17.** The survey compares an already selected hostile with the existing list and batch results. A false specifier is still listed. The exact ID and name must agree on a full non-player detail before it counts as the same name. List and detail comparisons use the fresh target at their respective ticks. The [private example and counts](../scripts/ia_field/README.md#selected-unit-comparisons) cannot become a sighting, target or interaction. A plausible selected name can prevent an unjustified negative site.

For a hunt whose subject is exactly `awakened`, only the observed role labels Devotee, Corruptor and Patrolman are new passive hints. The direct matcher, secure actions and distance limits are unchanged. A same-zone role with a string specifier needs reference and owner checks before retention. Once a spelling has been retained in this scene, skip further speculative string references for that spelling. At most eight such verification attempts are shared by all scenes in the study, including failed lookups. Report skipped rows separately, without a name or position. Exact matches keep their own checks.

**Build 1185, add-on 0.7.16.** One [Kingsward visit](IA_SURVEY_RESULTS.md#halcyon-gates) verified the live recovery readout at full health in Sanctum before and after a complete minute. The graveyard path and emergency cutoff remain tested offline only. The 60-second wall limit is a ceiling. A player combat sample or a known zero HP ends the observation immediately. A partial ability book or missing quest cannot hide the player check. The [recovery guide](LIVE_ADVENTURES.md#guardian-death-and-return-to-sanctum) works locally without the optical link. These are advisory messages and a stop, with no new input controls. Keep interrupted visits out of negative-site evidence. A [paired synthetic comparison](IA_SURVEY_RESULTS.md#morban-and-recovery) measured costs separately from the field observation.

**Build 1185, add-on 0.7.12.** One passive observation stopped at 60.0 seconds. Event hooks attached and the marker was retained. The observer requested zero unit lists and zero detail rows. The full journal instruction included a purpose clause. Replaying it through the installed version produced a 72-byte proposed name, over the 64-byte limit. The observer kept the marker and skipped the unit search. This window gives no evidence about visibility, range, frame cost or absence of units.

**Build 1185, add-on 0.7.13.** With an open adventure, link off and panel hidden, `/rifttaxi survey check` previews the subject without starting the timer or replacing the previous study. `/rifttaxi survey on` repeats the check automatically. A stage with no usable subject cannot start a window. If a running survey moves to such a stage, the normal timer continues and the marker can still be recorded. On Deregulation the subject passed this check and two sweeps exposed zero names for matching. The [offline importer](../scripts/ia_field/README.md#retained-observation-study) reports `no_named_units` and stores no failure at that location.

**Build 1185, add-on 0.7.14.** For Restoring Sanity, the preview resolved `faeries`. The nameplate was visible at the start, midpoint and close. The detail counters distinguish a missing unit zone from a different one. All eight named responses had the former. The study retained neither their labels nor positions and cannot identify the visible creature.

**Build 1185, add-on 0.7.15.** In [Morban](IA_SURVEY_RESULTS.md#morban-and-recovery) a patrol reached the observer. There were no detail rows to test the new counters. For a full, correctly keyed, named non-player reply with no zone, keep [separate scene measurements](../scripts/ia_field/README.md#retained-observation-study). Compare short labels with the existing passive rules. Retain at most four distinct hinted labels with their own raw coordinates and the observer and marker from that same sample. The observer never supplies a missing unit zone. This branch never looks up a specifier, adds a request, records a confirmed sighting, or starts a distant recheck. A reported different zone remains excluded. The 64-row ring is unchanged. In a Faeries hunt, the two forms Faerie and Faery followed by a role can both supply a rejected name variant. The active matcher still needs its original evidence.

The passive task parser can separate a named operation from a complete purpose clause such as “Light Harbor Lamps so guards can see”. Tool requirements take precedence. The full text still identifies the stage and the active task parser is unchanged. The observer checks names and distances on the usual schedule.

A single plural hunt noun may also appear as a singular followed by a role. A living hostile with that name inside the current indicator can be recorded as a rejected `name_variant`. This comparison uses the existing nearest marker and horizontal radius. Height, reachability and credit remain separate questions. The observer counts repeated samples, keeps one example per name per scene, and saves at most eight examples per study without displacing any existing row. These examples do not generate candidates, follow-up requests, ranked sites or controls.

The [survey commands](LIVE_ADVENTURES.md) require explicit opt-in. A session lasts at most 60 seconds from the start command. Loading and a paused display consume time in that window. Through 0.7.15 combat did too. Starting in 0.7.16 observed combat ends the window. Before scheduling new work, both event and update handlers check the real clock. A missing or reversed clock prevents further sampling. No code can interrupt a public API call already in progress. A repeated start during the window does not extend it. The simulator can run the underlying scheduler longer to test queue stability.

The [observer](../rift_taxi/addon/RiftTaxi/survey.lua) is dormant by default. It relies on public add-on functions only. The panel must already be hidden with the link off. This boundary uses the existing display rule that suppresses the legacy nearby scan. No two scanners run together. Showing the panel or changing characters ends the session. Missing player data, combat, a secure state, a stale sample, spellcasting, low health or an ambiguous IA invalidate pending work. The observer runs after player, journal, target, binding and link updates. It writes no selected unit, control, grid byte or movement request. The existing scan budget and 350 ms expiry remain in force. Player health now takes precedence over a simultaneous completion in the controller.

- [Full](https://www.seebs.net/rift/pts/event_unit_availability_full.html) queues an urgent refresh. [Partial](https://www.seebs.net/rift/pts/event_unit_availability_partial.html) and [None](https://www.seebs.net/rift/pts/event_unit_availability_none.html) cancel a pending ID even when an earlier snapshot has yet to visit it. False specifiers are retained. A resolvable string must agree with current lookup and owner checks. Missing event hooks are flagged. No coordinate stream subscription is required.
- One initial [unit list](https://www.seebs.net/rift/pts/inspect_unit_list.html) and an occasional recovery after 30 seconds of scene time replace a repeated full sort. Recovery waits for normal work to drain. While unresolved, compare membership every six seconds against the baseline. Only newly listed IDs need priority detail requests. Keep up to two engine-owned lists. Their sizes and acquisition times are outside Lua's control. Both cursors share 64 entries per pass. A list taking the slice above 0.150 ms defers pending details to the next frame. Cap the normal queue at 128 and the urgent queue at 256. Coalesce pending IDs and alternate service when both queues are occupied. Neither queue has a guaranteed bound on wall-clock delays during loading.
- Each availability callback visits at most 64 changes with a combined limit of 192 per frame. Too many removals invalidate the entire scene. Pending-snapshot overrides stop at 2,048 keys. Overflows and read errors are counted and trigger a recovery attempt, with a five-second list throttle. Recovery can miss transient units. The rate limit is one batch of eight [details](https://www.seebs.net/rift/pts/inspect_unit_detail.html) per sixth of a second, measured from the last actual service. No catch-up loop. The task parser uses its instruction-only branch and never opens a quest bag for the survey.
- A scene owns all temporary IDs. Rebuild on a clock discontinuity, different actor, shard, zone, role, run, slot, stage, required total, or a position jump above 24 between samples. Retain no queue across unavailable samples. A changing fraction within the same stage does not trigger a new list. [Frame time](https://www.seebs.net/rift/pts/inspect_time_frame.html) schedules work. [Real time](https://www.seebs.net/rift/pts/inspect_time_real.html) measures elapsed time within individual calls. Never compare those clocks to one another.
- The journal records 16 recent scene summaries and 64 recent relevant unit observations. Counts measure samples. It records the marker separately from the unit, horizontal and 3D range, vertical change, reason, and a template only when the expected type namespace is present. It omits player and unrelated unit names. A scene with no usable subject does no unit scan. Broad scenery, an inventory-dependent task and ground-only goals may remain unresolved. If an engine call fails, lost data cannot be interpreted as a negative sighting.

The public reference describes signals and arguments. The 0.7.12 observation verified the real timer and journal save. The 0.7.13 observations verified readiness, list and detail calls, and automatic stops. The 0.7.14 study verified the aggregate detail counts. The 0.7.16 study exercised the separate name and position counters on two missing-zone rows. Neither yielded a spelling hint. Selection comparisons, missing-zone example retention and the new role checks still need live confirmation. Event completeness, visibility distance, prop coverage, sustained API cost and throughput still need live evidence.

### What an unlinked survey can measure

The first observed journal indicator survives even when no unit matches. Preserve the initial horizontal range, vertical difference if known and radius. A change of indicator or its disappearance is recorded separately from movement by the player. The survey counts new IDs first seen during a membership comparison. That count cannot say why the observer lacked an event. A queue overflow, API error, changed marker or unfinished timed study prevents the importer from recording a negative site. A complete sweep with no match measures a search outcome only.

The saved study reports event hook availability, end reason, elapsed seconds and the number of measured list or batch slices over 250 and 500 microseconds. The offline importer checks each nearest-rank threshold using those counts. Missing or entirely zero measurements leave the thresholds unknown. This cannot recover exact percentile values or measure the cost of rendering. Event callback maxima remain separate.

In the original 4,025 trial frames the 1,622 selected objective samples represented seven session-local target tags. The farthest selected objective measured 74.04 in XZ and 74.22 in 3D. Three session-local attacker tags supplied 833 samples, at most 4.21 away. No selected sample exceeded 120. The short tags can collide. No field recorded the unselected population. The [variant tool](../scripts/ia_field/variants.py) now reports these distances under `trial_targets`, excluding admission and markers.

The new observer separately counts XZ and 3D observations beyond 120, those with paired names, eligibility results, and repeat samples of distant subjects. It counts distinct distant XZ IDs up to 512 per scene. A flag marks a lower bound after saturation. Only counts survive. Reusing a key in the same scene is still possible.

A fresh distant result can reserve **one** slot in the existing budget for a second check with a newer player sample. Require the same ID, name, type when available and class, and a second independent eligibility check in less than 350 ms. A change in availability cancels the pending sample. A change in classification or an expired interval cannot count as a pair. Repeated evidence does not grant an action. A 24-row batch at 48 per second cannot supply this second sample on time. The [performance study](IA_SURVEY_RESULTS.md) compares all three batch sizes.

## What the historical sites would have helped with

The [site review](../scripts/ia_field/site_review.py) first reads the original journal and current stage. It recovers reach from the matching **marker** frames. Anima's admission carried a 35-unit defensive selection. All 295 task markers instead specified a 3-unit operation. No defensive distance is borrowed for an interaction.

Check ground under both endpoints on the pinned build-1182 sight layer. Keep an in-range observation only if there is an opening from the recorded feet and the local ground stance. A ranged attack need not walk through a fence. Otherwise check the existing 80% standoff, up to 60 units of straight travel, an 18-unit vertical reserve band, the 0.45 body sweep, and a firing or use window from the proposed stance. Preserve the 210/24/320 movement ceilings. An uncertain lane or failed direct approach says nothing about other routes. The study produces no step, selected target or instruction to move.

| Exact historical objective | Sites | Window in reach | Direct approach to a window | Body contact | No window |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rimetaloned Gustriders | 18 | 7 | 9 | 1 | 1 |
| Snow Furies | 19 | 12 | 0 | 3 | 4 |

The table uses **the same run's later observations**. Multiple positions can belong to the same moving unit. These checks measure model support only. When the catalog was rebuilt in chronological order and queried before importing each field, all seven returned zero prior objective sites. There is no independent evidence of a predictive hit yet. Anima still had no historical site or installed landing coverage. The new private terrain study does not replace the pinned sight layer.

## Dungeon design held for later

No instance scanner, boss policy or dungeon runner was added. Preserve the following distinctions for a future design review only.

- Use a separate activity namespace and a verified instance key covering map, difficulty and particular run. Zone alone cannot distinguish copies. A reset, return, wipe or unknown instance transition should discard live IDs and phase assumptions.
- Make floor and room connectivity explicit. Matching XZ across decks provides no route. Require supported transitions for stairs, lifts and portals and keep unknown floors separate.
- Scope objectives, roles and negative evidence to the particular encounter and phase. Changes in group membership, assigned role or leadership invalidate role-specific suggestions. An observed ally target or group counter cannot establish a personal step.
- Treat boss starts, transitions, resets and defeats as time-ordered event evidence. Check them against encounter identity and current state. Do not substitute a disappearing target or a health value for a completion event.

IA remains the only implementation and acceptance target. Before reconsidering scope, require repeated IA evidence including a confirmed fresh departure and landing, personal steps bound to that stage, a matching in-run completion and clean independent release. Historical and synthetic results cannot meet that gate.
