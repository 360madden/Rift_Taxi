# IA objective discovery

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
