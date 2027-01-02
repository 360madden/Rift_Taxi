# IA map discovery

**1 January 2027.** [Standard and Intrepid observations](IA_SURVEY_RESULTS.md#standard-and-intrepid-in-0722) informed the 0.7.22 offline replay. The [Ashora](#ashora-and-cape-jule) and [Aqueduct](#aqueduct-field-check) field checks below describe 0.7.19. See [earlier research](IA_DISCOVERY.md) for the limits of the observations.

The [0.7.23 room review](#intrepid-rooms-in-0723) adds the 0.7.22 field evidence for Hammerknell Fortress and Mind of Madness.

## Look up static objects offline

Use `ia objects` to review one archived position and **all** recorded highlights for that sample, or inspect a specific XYZ location. Choose the private outdoor or Intrepid `objects.sqlite` catalog from the build 1185 field study. The catalog and archive stay local. The command cannot generate them or switch to live data. A stock checkout has neither map.

```powershell
# The sample and stage IDs come from the same research archive.
python -B taxi.py ia objects --catalog $catalog --stage $stage --point $point
python -B taxi.py ia objects --catalog $catalog --archive $backup --stage $stage --point $point --json

# With a measured location, supply the full zone key and world coordinates in metres.
python -B taxi.py ia objects --catalog $catalog --zone $zone --xyz $x $height $z --radius 8 --vertical 1 --match bridge
```

The output separates each search. Check the zone and elevation before using the results.

- **Position** means user-supplied XYZ. **Observer** means the saved player's feet. The default range is a horizontal disk of radius 12 m with elevation within 2 m of Y. Use the full `z` key followed by 16 hex digits. An outdoor zone selects a shared world. An instance stays isolated from every other map.
- **Circle** uses the recorded radius on every floor. **Point** uses the requested inspection radius on every floor. A missing elevation displays as `?`. Neither a point marker nor a player's location supplies a prop's elevation. A marker visible for the same task from multiple zones in a common save is withheld. A warning also flags an incomplete original list.
- **Origin**, **bounds** and **both** identify which tests passed. A large floor can intersect the search area with its origin tens of metres away. Height and horizontal distance must agree for the same test. The displayed distance is horizontal to the nearer qualifying origin or box, in metres. Zero can just mean the box extends over the query centre. The box may contain air.
- `--match` filters model labels by literal case-insensitive text before sorting. `--limit` defaults to 20 and accepts 1 to 128. `--offset` applies separately to each search. The JSON schema `taxi.objects/1` includes exact origins, available box corners, source digests, total counts and per-search `nextOffset` values. Treat the output as private.

The reader checks the catalog digest against [the two reviewed files](../rift_taxi/ia/objects.py) before loading the same bytes in memory. It requires SQLite with R-tree and deserialize support. No code runs in the add-on or controller. Follow a match with a review of the actual triangles and current conditions. A static label cannot establish an active objective, a closed door or a safe step.

### Validation on build 1185

The extended Intrepid catalog covers 151 nonempty tiles across Hammerknell Fortress and The Mind of Madness, with 4,270 positions and 1,060,575 triangles. The outdoor sample covers 108 tiles across 15 zones. In 83 stages, 233 position searches, 93 circles and five point markers matched independent full scans on all 15,424 results. Bounds alone added results at 198 of the 233 positions. Replaying 873 original samples kept 919 marker searches and withheld 24 ambiguous ones. Counts include repeated observations.

On one Windows replay the median position lookup took 0.239 ms and the 95th percentile took 0.489 ms with an open catalog. A full sample review including reopening both sources, checking the digest, resolving zone conflicts and searching the highlights took 15.73 ms at the median and 25.85 ms at the 95th percentile. These are offline timings excluding program startup and printing. The add-on did no additional polling.

## Floor coverage for a room approach

A clear body sweep can pass directly over an open lift shaft. The [offline approach graph](../rift_taxi/ia/approach.py) accepts a separate [floor mesh](../rift_taxi/ia/footing.py) for this reason. The [Hammerknell rehearsal](IA_HAMMERKNELL.md#missing-floor-on-the-approach-to-murdantix) now supplies one. Other callers can still supply authored passage evidence alone.

Use world-space triangles from a single checked room. Validate build, instance, placement transforms and winding upstream. Select faces by their **bounds**, since a floor’s origin can be outside the room. Only upward-facing triangles with grade at most 45% can contribute. Keep solid obstructions in the separate body check. A box has no measured top face. Omit lift platforms of unknown state and require the current door state separately.

- At each stand the existing height check needs a face within 20 cm of the feet. Heights in that band must agree within 5 cm. Shared diagonal hits are allowed.
- For each passage and stand, subtract the projected floor union from a rectangle enclosing a swept disk of radius 0.75 m. Test the remaining polygons against the disk including its rounded ends. A narrow slit between regular samples or a hole to one side can veto the whole passage.
- Clip against a band of ±0.5 m before projection. An ordinary segment may change height by at most 20 cm. Only a declared stair with a nonzero rise and grade at most 45% can tilt the band along its two landings. The existing straight approach to the first step is still required.
- Supply at most 4,096 local faces. The work limit counts remaining polygon and face pairs per check, up to 4,096. Exhaustion withholds the passage. Build the static graph once. Gate and hazard changes reuse that graph without rescanning the floor. A historical preference cannot restore an excluded stand or edge.

The footprint measures **coverage**. Even full coverage can include disconnected surfaces, a high step or scenery. This is a veto on separately reviewed passages. It cannot establish live walkability, the identity of a quest prop or a safe route.

### Historical comparison on build 1185

The outdoor review covered 108 tiles in 15 zones with earlier IA samples. It found 17,966 positions. Of 104 distinct observer locations, 97 were within 55 cm of terrain. All seven remaining cases matched a static face within 6 cm. The two instance maps covered 45 tiles, 3,547 positions and 798,980 triangles. Static placement and collision geometry alone do not identify currently active props. The maps and journals remain private.

For 73 distinct instance positions with usable floor evidence, the replay checked 24 hypothetical eight-metre segments per position. It withheld eight other positions, including a prior death location. Both body sweeps missed 47 sections where at least one square metre of the broader footprint lacked qualifying support. These overlapping sections cannot estimate a fall probability. No live facing or movement was inferred.

The private reference measured missing area with inscribed and circumscribed polygons. Of 1,752 sections, 473 had missing area greater than 0.0000001 m² in the inner polygon and 1,277 had none in the outer polygon. Two 32-sided enclosures initially straddled the boundary. Both were filled at 64, 128, 256, 512 and 1,024 sides in both face orders. The circular sweep agreed on all 1,752. Reference SHA-256 `0673bfa6b9383be5dd9f595957dac521a7a313f9011aa9e0d898291a8db4caa3`. This comparison reuses the same static geometry.

In one offline pass the median coverage check took 0.123 ms, the 95th percentile 0.790 ms and the maximum 42.84 ms. These timings cover the circular check with local faces in memory. They exclude loading geometry, selecting the local faces and constructing the room. The slowest case is one reason to keep this work out of the frame loop. Replay SHA-256 `9ff59e990471fc1963e7f8a1a028d799771d1e03b53d9e4d425d35eb1907995d`.

Run the [synthetic cases](../tests/test_ia_footing.py) with `python -B -m unittest discover -s tests -p test_ia_footing.py -v`. No new client calls or live movement controls are involved.

## Reading the panel

During an unlinked Instant Adventure, `/rifttaxi map` lists the search circles on the active objective. An asterisk marks the recommendation. The command uses a current sample less than 350 ms old and does no unit scan. The panel gives horizontal meters to the near edge, or **Inside** and the area number. `/rifttaxi status` gives the center, radius and any additional advice for the recommended circle. RIFT's map pair is X, Z. Y is elevation. Keep the original Y even if the ground below it differs.

| Display | Interpretation |
| --- | --- |
| **Seen** | A fresh, eligible hunt detail over 120 m away inside a current circle. This may be a different circle from the recommendation. |
| **Historical** | An earlier location or area report associated with the same objective. A site can be old, empty or on another level. |
| **Check floor** | A measured historical location is too steep for a direct approach. Look for a different level or another site. |
| **At departure** | A reviewed waiting spot has no nearby objective indicator. Verify travel before starting a survey. |
| **ground high** or **low** | Terrain near the entry point lies wholly beyond the 24 m vertical allowance. Check elevation and another approach. |
| **ground band** | The height interval overlaps that allowance. Walls, water, bridges, drops and walkability remain unresolved. |
| **ground inside** | A supported observer is already within the horizontal circle. |
| **ground unknown** | No reliable local comparison. Horizontal containment and distance remain available. |

The map uses the quest's actual indicator records. A player opening the world map can independently compare its highlights. Taxi does not open the map, infer a zone from matching coordinates, assume a highlight contains a spawn, or add a new process reader. During transfer the journal can already describe a destination in another zone. Verify the current zone and stage after arrival.

## How the choice is made

1. Resolve a single current IA and the open objective. Inspect all its indicator keys, including sparse keys. A search circle has a finite center and a radius above 3 m and below 255 m. Preserve the original center, optional Y and radius. A mixed point and circle row keeps ordinary marker guidance while `map` compares its circles separately. Point-only rows, escorts, task pickups, ambiguous adventures and invalid geometry keep their existing handling.
2. Use horizontal distance to the boundary, `max(0, hypot(X - x, Z - z) - radius)`. A circle containing the player always wins over an outside circle. For a player 180 m from a 100 m circle's center, the displayed edge is 80 m away. This is a lower bound on travel.
3. Within the same containment class, use the lowest adjusted distance. Add 24 m for a supported high or low warning and withhold that circle's history. Otherwise subtract at most one historical allowance. A measured site gets 8 m, a reviewed map site 4 m, and an area-only report 2 m. Compare measured sites first, then nearest XZ within the class. Withhold a known incompatible height. Repetition cannot multiply the allowance. These weights are heuristics.
4. Give the last choice a 2 m preference only with matching geometry and identity, elapsed time below 350 ms and displacement at most 24 m. Break remaining ties by center distance, X, Z, radius and Y. Recheck each current key and dimension even when stationary. Changes in actor, zone, quest, role, typed slot, normalized instruction or total invalidate reuse.
5. Bind the optional profile by full zone and quest keys, typed objective slot, exact instruction with only progress fractions normalized, and total. Require a unique circle matching X, Z, radius and any supplied Y within 0.01 m. Absent elevation must agree. A new circle still competes on geometry. A title, noun or public quest number alone cannot attach data.

### Terrain and past locations

Only the reviewed 1185 ground pack and its five pinned extensions are accepted by the builder. Each 4 m cell contains the outward-rounded elevation bounds of four complete 2 m terrain squares. Holes leave the whole cell unknown. The compiler packs both signed decimeter bounds into one exact Lua number. It retains the 8 m inset around each rim, cells at historical sites and neighboring cells around recorded observer positions.

A ground comparison needs a local band no more than 4 m tall and the player's Y within its bounds plus 0.55 m tolerance. Sample the near radius 8 m inside the rim, clamped at the center for small circles. This is a single height check. Render terrain cannot establish collision, the correct deck or a safe route.

[Historical locations](../scripts/ia_field/map_build.py) come from reviewed journal and survey records, an optional read-only history catalog, or explicit map notes. Require objective role, compatible build and stage, and circle containment. Preserve missing Y for map notes only. Rejected units, unzoned examples, attackers, observation positions and earlier suggestions cannot generate a positive sighting. The builder keeps up to 32 distinct sites per circle, favoring measured sites and using spatial separation to cover the rest.

### Stairs and departure points

In Hammerknell, two player samples 2.84 m apart on the map differed in height by 12.08 m. For a measured site within the 24 m height band, 0.7.22 skips a direct approach when the rise or drop exceeds both 4 m and 45% of horizontal distance. This matches the navigator's walking limit. Taxi still checks other sites in the circle. The same check applies when finding or rechecking an unsolicited nearby IA approach. It leaves the current selection, defense and the circle itself intact. A center elevation or a terrain interval cannot identify a unit's floor.

To review a departure point, compare pre-travel and destination samples of the same offer. Supply a confirmed waiting position to the [profile builder](../scripts/ia_field/README.md#reviewed-departure-points). The passive panel must be unlinked with no selection and no combat. The player must be within 24 m in 3D, on the same walking grade, in the recorded zone. If all open rows have absent or remote indicators, the panel skips roster work, withholds the survey start and points to the travel prompt. Any valid marker edge within 320 m, including a precise point or a second open bounty, or a malformed indicator cancels the shortcut. The 320 m bound is a travel budget. Search range and marker distances remain unchanged.

### Intrepid rooms in 0.7.23

The 0.7.22 field run used 54 journals. Rebuilding privately from 63 journals increased the offline profile from 43 to 58 stages and from 55 to 72 highlights. It retained the same 46 site leads and 9,464 terrain cells. The compiled Lua grew from 292,755 to 299,304 bytes. No scenery, observer position or group reward became a new destination.

For 16 in-instance stage records, the new profile matched every one of 287 area appearances across 255 readings. The other four readings had no indicator. This checks reconstruction against the input journals. Reversing the indicator order preserved the choice. Each of 1,020 changes to quest, slot, wording or count and 1,020 changes to X, Y, Z or radius prevented the altered match. The Library tasks required either eight or eleven lanterns at the same circle. Barrel Bashers and Reclamation of Lost Souls each supplied two circles. An unmarked Lord Arak step kept no circle from its preceding button step.

**Room geometry on build 1185.** The instance zone keys agreed independently with the two map records. Ten Hammerknell height fields agreed at all 1,677 paired vertices across 13 seams, but none matched the 41 distinct player positions. The height field at the vessel observation point lay 143.37 m above the player. Both Mind of Madness tiles failed the upward triangle check, leaving two more positions without terrain support. Keep the indoor floor unknown.

Of 2,335 static placements in 12 room tiles, 2,322 passed decoding. Seven rotations and six unsupported references were excluded. Five tile names shared content with another instance namespace. The review checked the manifest row, stored name and shared metadata before accepting the extracted content.

- In the Mason's Corridor, the closest bench origin was 10.65 m from the observer between two statues, about 0.06 m below the player. This agrees with the visual landmark. Of 51 similar vessel models inside the highlight, the nearest was 53.11 m away. The actual quest prop position remains unknown.
- The Library circle included eight similarly named lantern models even on the visit requiring eleven. Neither Barrel Bashers circle contained a model matching the keg filter. A scenery count cannot establish availability or progress.
- At the boss transition the centre moved only 0.44 m. The radius changed from 100 m to 20 m. The same observer went from 43.19 m inside to 36.99 m outside and still took damage. Recheck the task, hazards and floor at each transition.

The [timed replay](IA_SURVEY_RESULTS.md#intrepid-vessel-study-and-0723) separates map overhead, unit discovery and client observations. All measurements use the working map scale.

### Cost and storage

The add-on reuses the panel's existing observation cadence. All circles get a containment and terrain check. A historical search can be skipped if even the strongest possible credit cannot win. The slash command rechecks the player and can still show each losing circle's evidence. Map ranking adds no polling, timers or roster requests. The visible panel can keep one qualifying distant hunt detail per fresh batch. It carries no target ID. Hidden-panel survey diagnostics test membership in any current highlight and keep the nearest-center observation separately. Variants newly inside a secondary circle can consume the existing budget of eight specifier checks per survey.

The private change log records feet, primary marker, search circles, choice, ground, old lead and measured sighting separately. It holds 192 changes and 128 completion summaries. Each change can retain 32 full circles with a shared cap of 1,024 copies across changes. Older or oversized layouts carry a limit flag, the chosen marker and any sighting's circle. This bounds storage only. The [offline history viewer](LIVE_ADVENTURES.md) distinguishes past tips from measurements. It flags markers seen under multiple observer zones in the same source.

## Preparing the optional data

The bundled `mapdata.lua` is empty. Geometry works on its own. From the checkout set `$books` to a list of reviewed journal snapshots, `$profile` to a **new private file**, and the other variables to the relevant local inputs. Never run a saved journal as Lua.

```powershell
python -B -m scripts.ia_field.map_build --build 1185 --ground $ground --extension $extra --extension $display --catalog $catalog --references $notes --out $profile $books
```

- All inputs except the journals, build and output are optional. Extensions require the original ground pack. `--build` declares the reviewed input build. The game does not independently attest the build to this script. Remove or rebuild the profile after a patch.
- `--catalog` reads a reviewed IA field database without creating it. Source hashes identify the bytes. Verify their origin before use. Rebuild with new reviewed snapshots to incorporate later observations.
- `--references` reads an array of [Note](../rift_taxi/ia/catalog.py) objects. This invented example shows one historical XZ. Replace the entire source record with actual reviewed provenance. A report with only counts uses `"point": null` and a known `"area": [x, y, z, radius]`. Supply only positive reports. An explicit zero gives no evidence of a location.

```json
[{
  "stage": {"zone":"z0000000000000011","quest":"q0000000000000022","slot":3,"label":"Kill the scouts #/#","total":5},
  "origin": {"source":"map","build":"1185","sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","terms":"Synthetic example only"},
  "role":"objective","point":[-34,null,0],"name":"Scout","area":null
}]
```

The [compiler](../rift_taxi/ia/map_profile.py) accepts up to 256 circles, 64 per stage, and 16,384 ground cells. JSON and resulting Lua are each limited to 1 MiB. Use a smaller region if necessary. The installer emits a deterministic literal. It omits character identity, source notes, unit names, raw evidence and file paths. Coordinates in that local file and its backups remain private.

To use a reviewed profile in a future installation, the checkout reads `artifacts/ia-map.json`. An installed Python package instead reads `~/.rift-taxi/ia-map.json`. Set the file only for the intended runtime. Use the same runtime for the normal [add-on update and reload](LIVE_ADVENTURES.md#using-it). Changing the file on disk alone cannot change a running add-on. The verifier checks every expected file including the locally compiled data. To restore geometry-only guidance, move the selected profile out of that location, update the add-on again and reload. Retain any private originals.

## Offline results

The private study used 37 original journal files, seven reconstructed field joins and reviewed map notes. The packaged Lua matched the checkout. The private profile held 39 stage keys, 45 circles and 7,569 terrain cells. Only two stages had measured past XYZ, from 37 positions across two sources. One stage had nine historical XZ sites. A fourth had one area-only report. This is a retrospective comparison. There is no independent repeat visit validating a spawn prediction.

- The replay matched all 22 recorded arrival edge distances. For Anima Deconstructed the center was 211.81 m away and the boundary 161.81 m away. The inset was high. A warning alone supplies no alternate route.
- Of 533 change samples, 418 had a search circle for the individual marker replay. The results were 201 inside, 143 within the height band, 10 high and 64 unknown. Additional circles came from independent saved indicator sets. They cannot establish what was present at an earlier frame.
- In seven two-area comparisons, the historical report changed one close Kingsward choice with an edge gap of 1.02 m. Withholding each whole source removed its hints. Withholding all history left every edge measurement intact. A mixed-marker replay kept the scout point and separately compared two circles on a simulated follow-up step.
- The local ground test supported 71 of 81 independently reviewed ground positions. It withheld all 12 positions where bare terrain disagreed with the player, including suspected raised surfaces. This only checks the sampled locations.
- An independent full ranking agreed in 12,288 synthetic observations over 130,560 circles and 523,407 possible sites. A simulated 183 m detail in a secondary highlight produced a fresh display hint without a target. The journal stress test retained 192 changes and 128 completions.

### Timing on LEGION

The [paired benchmark](../scripts/ia_field/README.md#build-and-check-a-private-ia-map) ran Python 3.14.10 and Lua 5.1 with Lupa 2.9. Each build saw 11 scenes, nine repetitions and seven workloads, for 693 matched 60-second pairs with 60 simulated frames per second. Staging included the private profile plus a synthetic stage. The timed section included the model, journal, scanner and API doubles. Scene construction and UI drawing were excluded. A work frame contains an update or active scan work.

| Workload | 0.7.18 p95 / p99, µs | 0.7.19 p95 / p99, µs |
| --- | ---: | ---: |
| Survey, stationary, two circles | 41.7 / 60.8 | 41.9 / 60.0 |
| Survey, moving, two circles | 41.6 / 62.3 | 42.2 / 64.2 |
| Survey, moving, eight circles | 42.5 / 67.5 | 42.5 / 65.9 |
| Experimental 16-row survey | 38.1 / 106.6 | 42.7 / 107.9 |
| Experimental 24-row survey | 45.2 / 140.0 | 50.1 / 145.2 |
| Visible panel, moving hunt | 799.6 / 1383.1 | 790.2 / 1380.9 |
| Linked control, map ranking off | 395.6 / 1143.0 | 399.8 / 1146.6 |

All observed API counters, queue results and first-hit times matched. Default surveys stayed within eight rows per batch and 48 per rolling second. In the two-circle moving survey, p99 frames with bulk reads measured 156.2 µs at eight rows, 208.3 at 16 and 294.2 at 24. The 24-row trial also lost all 18 repeat pairs. Keep eight. Crowded scenes could still delay a first hit by nearly 40 seconds.

The existing visible scan can include a previous candidate as a 49th row. Its total cost remains higher than a survey slice. The simulated 180 m hunt produced 54 panel hints across nine trials with zero candidate rechecks in those trials. The largest visible work frame was 3.60 ms for 0.7.19. On updates without API work, visible model p95 rose from 19.2 to 27.6 µs. Startup memory increased by an average of 546 KiB in these Lua VMs.

Host speed and garbage collection vary. An earlier independent 396-pair pass on the same add-on measured moving two-circle survey p95 at 64.0 and 64.9 µs respectively, with the same scan behavior. The largest default survey work frame across both passes on 0.7.19 was 915 µs. These numbers cannot establish live FPS, client costs or NPC visibility.

The initial build passed 2,265 regression tests and 720 installed controller variations.

## Aqueduct field check

**One entry, zero survey starts, 0 of 60 seconds.** After the reload in Sanctum, the standard IA took the player to City Core. The native map showed two green highlights for each of two stages. Their relative sizes and directions agreed visually with the two circles in `/rifttaxi map`. Exact distances below come from the journal's XZ pairs and radii. The native map comparison did not measure precise center coordinates.

| Stage | First recorded local progress | Horizontal distance to each edge, m | Outcome |
| --- | ---: | ---: | --- |
| Activating the Defenses | 5/10 | 176.76 and 87.89 | Group completion. RIFT denied personal credit. |
| Slaying the Steelhorns | 0/10 | 147.50 and 53.99 | A Gorgon nameplate was visible during combat. No eligible unit or NPC coordinates were established. |

The companion chose area 2 on both stages. All 11 City Core records returned unknown terrain with the deployed profile. A wall and pillar obstructed the approach near an active Hellbug event. The first attacker record was 14.55 m outside the second Steelhorn circle. During the escape the player died 13.45 m inside it. Those are **observer** samples. The character was resurrected at the graveyard and returned to Sanctum with full health and no test group. No second attempt or controller run followed.

The approach should have stopped before rounding the pillar. When an event threatens the approach or the retreat is obstructed, stay clear. Do not infer safety from circle membership, sight of a nameplate or a terrain pass. A future, separately authorized comparison needs a safe view of identifiable objective NPCs and an unobstructed retreat before starting the timer. Stop on combat. There is no live scanner range, frame cost or personal IA success result from this attempt.

### Offline follow-up

- Added six adjacent City Core tiles for local analysis. All 1,032 seam heights agreed with the neighboring data. Ten of 11 local player heights agreed with bare terrain. A raised graveyard pad is consistent with the remaining sample. The original 4 m band would incorrectly accept this height. The offline builder now omits any 4 m cell with a known observer height mismatch against the detailed surface. Unobserved raised floors remain possible.
- All 25 tested headings to the farther Steelhorn circle failed the height check. The nearer circle passed 17 bare-ground checks. Experimental objects flagged five of those 17 and all 13 headings each from the wall and corner. All 13 headings from the first attack location still passed. These use earlier object templates on build 1185 placements. The results cannot establish server collision, patrols, current event boundaries or safe travel.
- A **separate offline profile** holds 41 stage keys, 49 circles and 8,227 ground cells. The 46 prior sites are unchanged. Replaying both circles at all 11 samples gave nine band results, one inside and one unknown at the raised pad. The choice remained area 2. All 418 earlier individual circle results, 22 arrivals, seven multi-area comparisons and the mixed-marker case matched the deployment baseline.
- Across 66 paired simulations of a moving two-circle survey, the original and expanded profiles produced identical counters. Work-frame p95 and p99 measured 47.2 and 76.5 µs for the original, 45.9 and 72.5 µs for the expansion. Startup Lua memory grew by about 32 KiB. Both stayed within eight rows per batch and 48 per rolling second. These are synthetic timings with API doubles. The follow-up changed only offline code and tests. Local verification passed 618 IA tests within 2,274 regression tests, plus 720 installed simulations.

## Ashora and Cape Jule

**A nearby edge can represent very little search area.** At the first Ashora observation the nearest edge was 110.91 m away, yet only 88 of 11,240 distinct ground samples across three circles fell within 120 m in 3D. At the start of the timed survey, 5,583 did. The 60-second window still yielded zero unit rows. Range alone cannot explain this result.

### Field evidence from 29 December

The later LEGION receipt at `82e4e4c` records a private City Core profile update, then **Scourer Scattering** in Ashora, a quest absent from that profile. The game map and journal showed three 70 m highlights. An active event was near area 1. A Scourer and a separate Sentinel were visible near the northern approach. The player remained outside all three circles at survey entry. The first and last retained observer positions agree. Ten successful lists included two sweeps and eight comparisons, with no queued work or detail batches. The record contains 298 observer samples, zero objective progress and no personal credit. The player returned alive to Sanctum. The 31 December study used the frozen files only.

The original list keys were never saved. Empty lists, player-only lists and unexpected key types remain possible. No unit name or range check ran. A visible nameplate and a player position cannot establish a unit position, its circle, the API's detection range or a failed search site.

### Terrain replay on 31 December

The [offline command](../scripts/ia_field/README.md#compare-search-areas-from-a-recorded-position) compares each simultaneous circle independently. The table uses the original survey entry. Horizontal overlap is the fraction of each disk within 120 m in XZ. The 3D column uses 2 m terrain cell centers. The final three columns use the shorter 96 m local sight model at every in-scope center.

| Area | Edge | Horizontal overlap | Within 120 m in 3D | Open | Blocked | Uncertain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 24.73 m | 66.4% | 2,554 of 3,858 | 1,023 | 376 | 261 |
| 2 | 84.75 m | 16.4% | 596 of 3,848 | 0 | 101 | 0 |
| 3 | 19.24 m | 71.4% | 2,653 of 3,847 | 1,040 | 607 | 139 |
| Distinct samples | | | 5,583 of 11,240 | 2,063 | 1,053 | 400 |

Two circles shared 165 centers and another pair shared 148. Count each once in the last row. Of 3,516 local tests, 58.7% were open. Changing the origin of the 8 m subset across all 16 possible offsets gave open shares from 55.7% to 60.1%. No sampled line in area 2 was open. The terrain model omits objects, living units, patrols, water and camera placement. These tests cannot identify where the Scourer stood or establish safety in any circle.

The four Ashora tiles and two Cape Jule tiles each reproduced byte for byte on a reverse-order export. Each set had 516 matching shared edge heights, counting adjoining base edges. All 26 incomplete Ashora cells lay outside the three disks. The 11 independent player-position records, including a repeat after the survey, all agreed with the detailed ground. A second calculation enumerated the original grid cells, checked both diagonal heights and integrated the horizontal overlaps numerically.

In **Cape Jule**, three missing player positions account for 25 journal entries. Two positions, about 5 cm apart in 3D, account for 23 observed Mephitis changes and one confirmation. The third is a pre-transfer position for Singed Hives. All three now match terrain. At each Mephitis position 159 of 489 ground samples fell within 120 m. The nearest edge was about 23.6 m lower. All nine tested headings at each position failed the 18 m search-height check despite the coarse panel's 24 m band. Do not turn a band result into movement clearance.

### Comparing previously occupied positions

The [offline viewpoint comparison](../scripts/ia_field/README.md#compare-recorded-viewpoints) used the 11 recorded player positions, ten distinct, in the same Ashora study. The three circles at survey entry stayed fixed for this comparison. Every observer matched the detailed terrain. A sample counts as open only when the local terrain model gives an open result at both possible floor heights within its 96 m horizon.

| Grid | Distinct ground samples | Open from at least one position | Open from the survey spot | Best single | Best pair |
|---|---:|---:|---:|---:|---:|
| 8 m | 703 | 154 | 128 | 131 | 145 |
| 4 m | 2,809 | 613 | 517 | 523 | 584 |
| 2 m | 11,240 | 2,460 | 2,064 | 2,083 | 2,328 |

All three grids favored stop 8 alone and stops 5 and 8 together. On the fine grid, backing away 5.56 m from stop 8 retained 2,019 open samples, lost 64 and gained 45. Stop 5 added 244 distinct samples beyond the survey spot. The earlier position complemented the survey better than the closest one did. None of the positions produced an open line into area 2. An independent count used raw tile diagonals and sets of XZ cells, with the same sight model.

The original player sample and the rounded journal position differ by 0.0057 m. One sample changed classification, giving 2,064 open here and 2,063 in the journal table. Preserve both measurements. In this case, moving back toward the closest stop offered little additional modeled coverage. These counts do not measure actual NPCs, visibility to the client, or safety near the active event.

### Controls and provenance

- Across 40 journals, detailed ground now agrees with 498 of 551 changes at 93 of 108 distinct positions. Preserve the other 53 changes at 15 positions as height mismatches. All 37 original measured objective positions from two earlier field sessions agreed with terrain. The nine historical XZ-only sites still lack Y. The Kingsward area reference remains a count without coordinates. None supplies an independent repeat sighting.
- The missing Iron Pine Peak tile failed the source grid check twice. The Gustrider study retains 3,847 unknown centers. The Snow Fury study retains one center whose possible heights straddle the 120 m threshold.
- The Ashora-only addition preserved all 418 earlier individual circle results. Adding Cape Jule changed exactly 24 Mephitis results from unknown to band. The remaining 394 matched. Both versions preserved the 22 arrival comparisons, seven multi-area comparisons, mixed-marker check and 11 City Core rows. The three Ashora changes kept choices 1, 3 and 3. The nine individual circle checks changed from unknown to band.
- The **undeployed** combined profile holds 42 stage keys, 52 circles, 46 sites and 8,703 ground cells. The [pinned extension hashes](../scripts/ia_field/arrivals.py) identify the original numerical tiles. The private field receipt SHA-256 is `07d96f9167f530907c7b3eb1d50eaaca70f65b016022872dea71d6c4e7f5d153`. The last recorded installed profile is `ea836bf4412224d634877934fc339d63629729adb1fa48e94af55ce5222b26e6`. The combined offline candidate is `cc95bca86561025869355d8cd292723f21f4fb54711382ede96240c2a101522e`. No raw captures or terrain are distributed.
