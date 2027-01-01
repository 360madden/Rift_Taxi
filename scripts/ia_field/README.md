# Instant Adventure field check

Use `python taxi.py ia practice` for the bundled practice encounter. For development, this field check runs Taxi's Python driver and Lua add-on together on existing local numerical terrain. It needs no RIFT session, desktop control, account login, service or AI. All key, pointer, clock, cooldown, damage and quest events are simulated. The driver gets the sampled add-on cells and observations of its own controls. Only `--stationary-facing` provides orientation samples with all inputs released. The next spawn stays private to the simulation.

## Reproduce discovery checks

See [IA discovery](../../docs/IA_DISCOVERY.md) for retained evidence, scope and limitations. From the checkout, run `python -B -m scripts.ia_field.variants FIELD JOURNAL [JOURNAL ...]` for the saved quest and objective join. Include the original admission frame when using the CLI. Treat journal text as private data. The tool never executes the saved add-on code.

Use `python -B -m scripts.ia_field.terrain_study export --help` to select specific world grids with the offline authoring tools. Then use `check --help` with the new private output. Keep the grid and exploratory obstacles separate from deployed maps. Missing heights cannot establish a traversable approach.

### Build and check a private IA map

Read [IA map discovery](../../docs/IA_MAP_DISCOVERY.md) for input review, matching rules and the offline comparison. Run the first command from the checkout with an array of build 1185 journal paths in `$books` and a new output path in `$profile`. Add the reviewed `--ground`, `--extension`, `--catalog` or `--references` inputs as available. Writing the study file outside the runtime profile path leaves the installed game unchanged.

```powershell
python -B -m scripts.ia_field.map_build --build 1185 --out $profile $books
python -B -m scripts.ia_field.bench_map --lupa $deps --baseline $oldAddon --candidate $newAddon --repeat 9 --out $timings
```

The second command uses Lupa 2.9 and two **trusted** staged add-on directories containing their own `RiftAddon.toc`. Use 0.7.18 as the baseline. It runs Lua on synthetic scenes and rejects changed scan behavior or exceeded survey quotas. Keep private data and generated add-on copies outside Git.

### Compare the timed panel path

To compare two map-capable companions such as 0.7.22 and 0.7.23, supply trusted staged add-on directories and a new file in an ignored folder.

```powershell
python -B -m scripts.ia_field.bench_map --clocked --lupa $deps --baseline $oldAddon --candidate $newAddon --repeat 36 --out $paired
```

This mode exercises the eight-row hidden survey at 48 rows/s alongside the moving model, two areas and eight synthetic sites per area. It alternates the builds and rotates three target positions through eleven workloads. The deterministic 60 Hz clock holds its value during each frame. A separate host timer measures elapsed microseconds. The unclocked comparison above cannot reproduce the panel's separation of list and detail requests.

Review `timings` across all workloads and `perCase` for individual outliers. A `bulk` frame includes a unit list or a detail request. Separating the calls can raise the number of measured frames. The `details` rows keep each build's first and distant matches, deferred reads, batches, queue peaks, overflows, rolling rate and memory. Check both sides before interpreting a timing improvement. The script rejects changes in detection presence or repeat pairs, missing map exercise, unsafe reads, false matches, scan errors and excess detail rates.

### Reviewed departure points

With 0.7.22, supply up to eight distinct `--departure ZONE X Y Z` arguments to mark reviewed waiting positions. Use the full observer zone ID and a real player sample. Y is height. Keep the game map's X,Z pair in the correct order. Retain all original journals and keep the generated profile private.

```powershell
python -B -m scripts.ia_field.map_build --build 1185 --departure $origin $x $height $z --out $profile $books
```

Compare with a build without this option. Check that only pre-travel areas were omitted, and that every measured lead survived. The builder treats the recorded stage as a unit. A nearby indicator, measured unit, sighting, nonzero or unavailable hit count, or truncated map protects a historical change. Current quest indicators use their own observer sample. No destination zone is inferred. The old compiler cannot read a profile containing departure points. See [panel behavior](../../docs/IA_MAP_DISCOVERY.md#stairs-and-departure-points).

### Compare arrivals across zones

From the checkout, set `$books` to an array of private character journal paths. The first command uses only saved markers and player positions. For the second, supply the full departure zone key in `$origin` and the reviewed 1185 numerical file in `$ground`. Save stdout in a fresh private file if needed.

```powershell
python -B -m scripts.ia_field.arrivals $books
python -B -m scripts.ia_field.arrivals --from-zone $origin --ground $ground $books
python -B -m scripts.ia_field.arrivals --ground $ground --extension $cityCore $books
python -B -m scripts.ia_field.floors --ground $ground --extension $cityCore $books
```

The command reads bounded literal journals. Each pair requires consecutive original changes within one file, increasing frame time, two observed positions, a zone change and the same quest, title, typed slot, instruction and total. Copies of a pair are collapsed within the same owner scope. Reported hashes, positions and frame times remain private. The `gap` can span time away from the game. Even `both_zero` describes only two samples of shared progress.

- `area` measures the marker at the first recorded destination position. A missing Y leaves spatial distance and rise unknown. A capped or missing radius leaves the edge unknown.
- `entryMap`, when recorded, describes the circles on that same first destination frame. `choice` is one-based. `selected` can differ from `area` on mixed point and circle objectives. `areas` retains the complete simultaneous order. When `limited` is true only `selected` is available and the list is empty. `recordedGround` is the original advice, independent of any later height analysis.
- `savedAreas` projects indicators from a matching later or simultaneous save onto that same position. Require one exact match for the first marker, the same observer zone, stage and title, and a compatible clock. Conflicting saved sets yield `areaConflict` with no saved comparison. Never infer the original arrival set from the later save.
- `--ground` is optional and accepts only the private file pinned by `GROUND_SHA256`. Changing the file or supplying the separate Cape Jule pack fails the check. There is no implicit lookup. `groundAtPrevious` and `groundAtObserver` test the two positions independently. The summary gives `previousGround`, `observerGround` and `areaGround` counts. A floor can be missing, too far from the player's height or uncertain.
- The last two examples use the reviewed six-tile City Core extension in `$cityCore`. The arrival, floor, footprint and profile tools accept repeated `--extension` options for distinct pinned Silverwood, City Core, Ashora and Cape Jule inputs with their original `--ground` base. The two-tile Cape Jule extension is separate from the older nine-tile study. The loader checks the build, manifest, zone and world. Arrival, floor and footprint reports record the supplied extension hashes under `terrainExtensions`. The profile builder omits 4 m cells containing observer heights inconsistent with the detailed terrain.
- A `modeled_lane` in this report passes a bare terrain check. `executionEligible` is always false. Read the [controlled obstacle comparison](../../docs/IA_DISCOVERY.md#ground-at-the-first-destination) before interpreting it. No map files are installed or gameplay decisions made.

Run `python -B -m unittest discover -s tests -p test_ia_arrivals.py` for synthetic fixtures. Neither private journals nor a game installation are needed for the tests.

### Compare search areas from a recorded position

Use `footprint` to answer how much of a quest highlight was near the observer, even when the unit list yielded nothing. Read the [Ashora and Cape Jule results](../../docs/IA_MAP_DISCOVERY.md#ashora-and-cape-jule) before interpreting the output. Use reviewed build 1185 journals in `$books`, the full observer zone and quest keys, and the private arrival pack. No game, installation or network is needed. Keep the JSON private.

```powershell
python -B -m scripts.ia_field.footprint --zone $zone --quest $quest --ground $ground $books
python -B -m scripts.ia_field.footprint --zone $zone --quest $quest --ground $ground --extension $ashora --sight-step 8 --profile $profile $books
python -B -m unittest discover -s tests -p test_ia_footprint.py
```

Each observation has its own stage, position and source hashes. Identical records in several files share one result within the archive's owner scope. Times on `map` and `marker_only` records use the game frame clock. A `survey_entry` uses the first timed position and entry indicators. Its `elapsedMs` is relative to the survey start. The row count and search outcome describe the scene. A later save or a final position cannot supply missing opening indicators.

- **Layout.** A `marker_only` record has no evidence about other circles. A full `map` record retains the original choice and order. When `limited` is true, `retainedIndices` gives the original one-based indices of the chosen circle and any separate sighting circle. A survey keeps the original typed indicator keys when known. A truncated entry can include a separately recorded nearest marker without a key. Compare only the retained circles. Never infer a marker's destination zone from the observer's current zone during a transfer.
- **Range.** `edge` is the shortest horizontal distance to the disk. `horizontalFraction` is the fraction of its area inside a horizontal 120 m circle. It ignores elevation. The separate terrain calculation uses centers of 2 m squares in each disk, including the boundary. `within120` requires the entire floor interval within 120 m in 3D. `beyond120` requires it wholly outside. `split` is ambiguous and `missing` has no complete floor. These four counts sum to `samples`. The `union` counts each center once. `sharedSamples` counts each center in at least two disks once. An unsupported observer leaves both fields null.
- **Optional sight.** `--sight-step 8` evaluates a subset of centers. Use 4 for a finer check or 2 for every center. All grids include X and Z equal to 1 modulo their spacing. Counts include `open`, `blocked`, `uncertain`, `unknown` and `outside`. Omitted categories count as zero within a sampled result. The local body-height model stops at 96 m. Both possible endpoint heights must agree for a definite result. Missing terrain, wide floor intervals and a range boundary cutting the interval cannot give an open line. Leave the option out for range only.
- **Optional history.** Supply a reviewed JSON profile to compare historical sites with the original feet. Require the same full zone, quest, typed slot, normalized label, total and exact marker including Y and radius. A null `history` means no exact profile entry. An empty site list can still have an area reference. A map clue lacking Y keeps null spatial distance. The detailed pack supplies floor checks independently of the profile's coarse bands. Revisiting a source that helped build the profile is retrospective.

No result supplies a target, a negative search, a traversable path or personal credit. A nearby sample can be hidden by structures or unavailable to the API.

### Compare recorded viewpoints

Use `viewpoints` to see which parts of a single survey layout were open from more than one recorded player position. This retrospective comparison has no runtime cost in the add-on. Use one reviewed private build 1185 folder with a pinned receipt and a completed stationary survey.

```powershell
python -B -m scripts.ia_field.viewpoints $folder --receipt-sha256 $digest --ground $ground --extension $extra --step 4
```

Supply the reviewed digest independently. The reader checks the receipt, `field.json`, original `survey-journal.lua.txt` and each referenced player snapshot. It expects chronological records from `landing` through `observer` and `after-survey`, up to 32 records and eight simultaneous circles. The two final positions must agree with each other and be within 2 cm of each journal endpoint. Earlier positions are compared against the fixed opening layout. Only the journal entry establishes the survey layout at its own time.

- The 2, 4 and 8 m grids share the footprint origin. Here **both** range and sight use the chosen grid. Use 2 m for a direct comparison with the full footprint range counts. Overlapping samples count once in `union`. Repeated positions reuse the same calculations.
- Read zero-based indices against `records`. Each supported view counts open terrain rays, changes since the preceding view (`gainedOpen`, `lostOpen`, `retainedOpen`), previously unseen samples (`newOpen`) and overlap with the stationary observation (`sharedWithLast`, `additionalToLast`). The first view starts from an empty set. A gap in observer support makes adjacent changes unknown. Cumulative comparisons include supported positions only.
- `bestSingle` and `bestPair` maximize distinct open samples among recorded positions. A zero result has no winning position. A pair appears only when it improves on the best single. The earliest indices break ties. These comparisons cannot establish NPC exposure, path safety, camera visibility or a reason to move.

See the [Ashora comparison](../../docs/IA_MAP_DISCOVERY.md#comparing-previously-occupied-positions). Keep source files and output private.

### Check player heights

For an offline study, supply `$books` and `$ground` as above. Optionally set `$sight` to the existing private sight directory and `$faces` to the reviewed supplemental file. The first command only checks ground. The second adds both object sources. Each object source can be used alone.

```powershell
python -B -m scripts.ia_field.floors --ground $ground $books
python -B -m scripts.ia_field.floors --ground $ground --sight $sight --faces $faces $books
```

The checkout command writes private JSON to stdout. It deduplicates journal changes using the archive's owner and stage scope, then groups observations by exact player zone and XYZ. It checks each distinct position once. `samples` counts positions with repetitions after deduplication. A marker cannot replace missing feet. See `withoutFeet` for the number omitted.

- The ground file must match the arrival study. `status` and `terrainOffset` always describe that file. Positive offsets mean the player is higher.
- The optional `--sight` path uses the pinned older index and selected bins only. An ambiguous zone tag among the ground keys disables that lookup. `--faces` accepts only the file pinned by `FACES_SHA256`. Its object bins have no terrain or runtime catalog.
- Only a player with a known but mismatched terrain reading is compared to shallow object triangles at the exact XZ. The signed offset is player Y minus surface Y. `legacy` is the 1182 sight layer. `stock` and `candidate` refer to the standard and experimental 1185 placement studies respectively. Both studies use older templates.
- `withCandidate` counts samples with one or more close faces. A sample with two matches counts once. `unexplained` includes missing ground. The [historical results](../../docs/IA_DISCOVERY.md#where-the-recorded-feet-were-above-terrain) do not establish which object supported a character. The command cannot alter a journal or approve travel.

Run `python -B -m unittest discover -s tests -p test_ia_floors.py` for synthetic cases.

## Run locally

Use Python 3.11 or newer, a trusted installation of Lupa 2.9 for that interpreter, and the reviewed local Watch artifacts. Set `$watch` and `$lupa` to the artifacts root and the directory **containing** the `lupa` package. Run from the Taxi checkout.

```powershell
python -I -B -S tests/check_ia_field.py --watch $watch --lupa $lupa --report watch-01 --compare-facing
```

A fresh report under `artifacts/ia-field/watch-01` contains an offline `review.html` and the full `results.json`. Use a new name each time. Without `--report` the command only prints its results. The program refuses reused output directories and disabled assertions. Keep the reports, captured inputs and survey files private.

The following switches can be combined.

| Switch | Scope |
| --- | --- |
| `--installed DIR` | Load the Python and Lua runtime from an isolated wheel installation. The test harness still comes from the checkout. |
| `--journal FILE` | Include a retained version 2 Taxi journal as an ability profile. A bounded parser accepts literal values only. It drops duplicate names, stale targets and personal identifiers before model setup. |
| `--den-run DIR` | Include the previously verified three-den encounter. This requires its original private receipt and the local Taxi links survey under `artifacts/route-planner/links`. |
| `--matrix` | Also vary the starting angle in 30° steps, speed at 5.8 or 7.3 units/s and turn response at π or −2.4 radians/s. |
| `--compare-matrix` | Run the same matrix with and without the optional terrain guide. The simulated client checks collision in both. |
| `--compare-facing` | Repeat each combat case with a 120° forward firing cone. The client rejects shots more than 60° off center, including defense. The checkbox loads the paired result in the review. |
| `--stationary-facing` | Run the same cone comparison with synthetic orientation readings at rest. Check for zero direction rejections and completion with and without the map. Use a separate report to compare against `--compare-facing`. No live reader or game is opened. |
| `--sight` | Use the installed private visibility layer for guided cases. The simulated client reads original obstacle vertices independently. Combine with `--stationary-facing` to include the directional comparison. |

The detailed cases include five synthetic ability profiles. The Lua add-on chooses attacks from the available book for each new character. The optional saved profile supplies ability facts, including costs and cast times, with a simulated resource pool and regeneration. Every simulated enemy takes two successful hits. This test does not infer live damage, available roles or an effective rotation for every specialization. For combat, the matrix covers short, medium and long range plus the optional saved profile. Dousing uses the same three-unit interaction at every reach, so only one profile is needed in its matrix.

## Private sight layer

On the survey owner's machine, `python -B -m scripts.build_ia_sight --watch $watch --output artifacts/sight-build-01 --install` checks the retained Watch artifacts, Taxi place index and seven pinned survey sets with their source-v2 obstacle inventories. Use a new output directory. Installation requires an exact match and refuses to replace an existing pack. No extractor, game or sibling executable runs. Keep both directories private.

Use `python -I -B -S tests/check_ia_field.py --watch $watch --lupa $lupa --sight --stationary-facing --report sight-01`. Add the journal and den folders when available. The controller gets the same public positions and visibility calculations as a packaged launch. The client resolves movement, casts and progress separately through Lua and a second geometric test. Dens also runs with the older filled outlines. Those trials must complete and release every control. Their rejected effects appear separately because a filled footprint can close a gap in the original mesh.

## What actually happens

| Course | What the client must observe |
| --- | --- |
| Camp | Defeat two sentries, free a captive and deploy two quest tools at different points. |
| Supplies | Pick up two crates, verify the stacks and deliver them. Kill two wolves, retrieve their drops and deliver both pelts. Destroy a den, disable a beacon, repair a console, use a targeted grant, release a scout and kill the commander. |
| Hunt | Enter a search area, distinguish eligible family names from decoys and defeat five targets. |
| Douse | Approach the near edge of a large area and interact with ten distinct named units. A visible marker alone cannot authorize an interaction. |
| Dens | Destroy three dens in order and handle two separate attackers. Ten player hits include six on the actual objective. |

The Watch courses use invented spawns on the retained Watch surface. Hunt and Douse exercise conditions seen in earlier adventures elsewhere. Dens uses Freemarch data from a separate survey. Only the starting position, three markers, three den positions and two attackers come from the previous encounter. The model restarts the character at that position and runs a new controller. It never plays back earlier inputs. Spawn timing, auto-selection of attackers and the end event are modeled.

On the review page, select a run, play the route or scrub the forward-hold bar. Choose an objective effect or step through casts. The arrow shows the model's facing. A numbered point shows a possible recipient or site. Attacks can land before the character reaches that point. Sparse dots show rejected stationary probes. The player can still encounter obstacles between those dots.

Open `review.html#supplies` to start at the ordinary controller's supply run. It must perform ten distinct interactions and land eight hits on four objective targets. The client verifies range, inventory, ownership, delayed updates, cover and the final event. The field layout is hypothetical. The [quick supply rehearsal](../../docs/QUICKSTART.md) works without Lupa or terrain files.

## Scoring and limits

A completed drill requires the expected personal actions, the objective sequence, a matching event and verified release. A clean result additionally requires no collision, blocked effect or unanswered cast. The default directional challenge allows recovered facing rejections. Runs with stationary readings must aim correctly on every cast. Unmapped comparisons may still encounter objects or blocked sight lines. Missing credit, a changed actor during a hold and missing interaction units are separate negative controls. A full objective counter alone cannot pass.

The check requires the guided reference runs to be clean and the guided directional runs to meet the recovery criteria. The comparisons without a map are benchmarks. A failure to release, an unexpected planner in an unguided run or any real input fails verification. The JSON keeps unsuccessful outcomes. A passing field check does not mean the ordinary controller finished every comparison.

* The guide plans a short path to a usable stance. It tests edges over triangle boundaries, checks the chest-height line of effect and aims through intermediate bends. It cannot choose a recipient or grant credit. The Windows controller is never supplied this guide.
* The client integrates W and simultaneous turns in chords of at most 10 ms. It checks a 0.25-unit radius, 2.2-unit height and 0.70 maximum grade. No wall sliding, jumping, moving obstacles, water, multiple floors or step climbing are modeled. A clear line and a forward cone are test conditions. They cannot establish the game's physics.
* The Watch loader verifies the six-tile terrain, restored geometry, map-bound index and source review by hash. It compares the full inventories and rechecks recorded boulder and cart intersections. The 196,332 terrain faces retain their original diagonals. Partial cells are unknown. Of 597 indexed bodies, 498 have triangle surfaces, 98 cylinders use conservative boxes and one has no usable representation. Some placements are unresolved.
* The older Den grid has heights and a fixed diagonal split. Its tree faces and conservative outlines are incomplete. The results include height disagreement and a replay check against previously observed positions. A previously successful attack can be blocked in this approximation.

See [watch.py](watch.py) and [den.py](den.py) for the source checks. The Watch root must contain `watch-six-tile-terrain-20261126-r1`, `watch-source-geometry-restored-20261128-r1`, `watch-source-body-index-map-bound-20261128-r1.json` and `watch-source-integration-workbench-20261128-r1`. No extraction or sibling code is run. The report records input and code digests.

## Checks without private terrain

```powershell
python -B -m unittest discover -s tests -p "test_ia_*.py" -v
python -I -B tests/check_live_addon.py $lupa $installed
python -I -S -B tests/check_ia_variations.py $installed
```

Here `$installed` is an isolated wheel installation outside the source package. The paired tests use invented terrain, attacks and control changes. Hosted tests need no player data or local survey.

## Private history

Start with [IA development history](../../docs/IA_DEVELOPMENT_HISTORY.md) for all attempts, locations, incomplete transfers and private comparisons against original receipts. The optional catalog below is narrower. It stores curated observations and validated uses for specific objective stages.

Run from the Taxi checkout using an ignored local study directory and Python 3.11 or later. A new file is created only for import. Store no personal files or evidence databases in Git. Example PowerShell with existing private paths:

```powershell
$db = 'artifacts/study/ia.sqlite'
python -B -m scripts.ia_field.history $db field $field $journal $backup
python -B -m scripts.ia_field.history $db stats
python -B -m scripts.ia_field.history $db points $points
python -B -m scripts.ia_field.history $db query $query
```

The field reader recognizes the qualified 1185 executable digest and uses the original frame and journal checks. An ambiguous match writes nothing. A successful trial with recorded uses must also pass the replay verifier to contribute interaction sites. Query results contain private locations and source digests. Keep them local.

For reviewed, reusable locations only, the following fictional JSON illustrates the points file. Keep unknown altitude as null. Preserve the source variant, title-independent objective text, original slot type, radius, full keys and reuse terms. The optional template forms `t` + 16 hex digits and `npc:` + 8 hex digits are separate namespaces. Do not infer either from an ephemeral unit ID. The build must describe the evidence. Never mark old data current to get a hit.

```json
{
  "schema": "taxi.ia-points/1",
  "build": "example", "terms": "own fixture, local only",
  "rows": [{
    "stage": {"zone":"z0000000000000001","quest":"q0000000000000002","slot":3,"label":"Use lamps #/#","total":4},
    "area": [30, 10, 20, 12], "point": [32, null, 21],
    "name": "Lamp", "role": "objective"
  }]
}
```

Example query for this fictional study. The result is an unknown-height reference. Supply `floor`, `template` or an explicit role such as `giver` or `receiver` to restrict the query further. A location is never authorization to act.

```json
{
  "stage": {"zone":"z0000000000000001","quest":"q0000000000000002","slot":3,"label":"Use lamps 0/4","total":4},
  "area": [30, 10, 20, 12], "build": "example", "here": [2, 4, 5]
}
```

### Retained observation study

For an existing saved study, run `python -B -m scripts.ia_field.history $db survey $journal --build 1185` only if a separate record of that session identifies 1185. This is a declared build. The add-on cannot authenticate it. The importer uses the same bounded data-only parser as the practice tool. An independent exact stage is still required for lookup. When reviewing a previous import, use a fresh catalog and preserve the original. Reimporting does not delete earlier failure records.

Check `coverage[].search` for each scene before interpreting a timed window. The [private history viewer](../../docs/IA_DEVELOPMENT_HISTORY.md#survey-saves-and-stage-positions) now uses the same validator. `ia research --journal` retains position context and diagnostic examples without writing to this catalog. A timed negative search requires a normal time limit. A manual stop, display switch or owner change leaves it inconclusive even if a sweep has finished.

Starting with 0.7.16, `stop` can also be `combat` or `player_down`. These observations end before 60 seconds. Use `cost.elapsed` for the actual interval. The importer reports whether the observer was positioned and any measured health pair in `interruption`. The original private study keeps the observer's zone and any full XYZ. Neither stop can add a negative search site, even after a full sweep.

When available, `RiftTaxiJournal.recovery` holds the latest incident in this UI session. Its `down`, `alive` and `home` snapshots keep the player at each observed transition with a frame time, zone, location and complete position when known. The first new alive sample can already be in Sanctum. No resurrection method or cause of travel is inferred. Archive the journal before another UI save. These observations never supply NPC positions or verified interactions.

| Result | Evidence |
| --- | --- |
| `no_subject` | The stage had no usable name to search for. |
| `no_rows` | The observer counted no detail rows. |
| `no_named_units` | The observer counted rows but explicitly recorded zero usable names. This includes detail replies identifying other players and older studies with no same-zone names. A list containing only the observer generates no requests by itself. |
| `unverified_zone` | The new study includes names without unit zones, or a 0.7.14 scene mixed those with usable names. Uncertain coverage cannot establish a failed site. |
| `observed_match` | The observer found a near or distant match. |
| `name_variant` | A rejected species and role hypothesis prevents a negative site even after its example rolls out of history. |
| `variant_unchecked` | At least one potential role label lacked a fresh reference check. No example comes from a skipped row. |
| `selection_hint` | A plausible selected name prevents a negative site. It can be missing from every list. |
| `no_candidate` | A completed sweep in an intact scene with evidence of names found no candidate. Only this result stores a survey failure. |
| `inconclusive` | The evidence cannot support a negative result. For older records without a name count, a positive far-name counter can establish name exposure. |

Even a recorded failure says nothing about unloaded objects. Counts refer to samples and can include the same unit more than once.

Starting with 0.7.14, each scene also reports `coverage[].detail`. Earlier studies omit this field. Do not infer a zero from missing history.

| Count | Meaning |
| --- | --- |
| `noDetail`, `invalidDetail` | No result at the requested ID, or a value other than a table |
| `noID`, `wrongID` | Table lacks an ID, or its ID differs from the request |
| `player` | Player row excluded before availability and zone checks |
| `noZone`, `wrongZone` | Full non-player row lacks a zone, or the zone differs from the observer's |
| `unnamed` | Full same-zone non-player row without a nonempty name |
| `namedNoZone`, `namedWrongZone` | Subsets of the two zone exclusions with nonempty names |

Sum the first eight counters and the scene's existing `named` and `partial` counts to reproduce the scene's `rows`. The two named zone subsets cannot count toward name coverage. Batch errors are recorded in `cost.errors` and can leave fewer reviewed rows than requests. Scene counts cover only the retained 16 scenes. The observer does no extra lookup or retry for these diagnostics and records no rejected ID or bystander name.

Starting with 0.7.15, inspect `coverage[].unzoned` when present. Its population is the scene's `detail.namedNoZone`. A missing zone differs from a reported foreign zone. Neither supplies a same-zone name. Positive same-zone matches and rejected role names still take precedence in `search`. A mixed scene with only unrelated same-zone names and named replies missing a zone cannot produce a survey failure.

| Count | Meaning |
| --- | --- |
| `distinctIDs`, `limitedIDs` | Number of distinct unit keys in this scene, capped at 64. A true flag means more occurred. The keys are discarded. |
| `xz`, `xyz`, `inside` | Replies with a finite horizontal pair, a full position, or a pair numerically in the current indicator circle. A missing height stays unknown. |
| `farXZ`, `far3D` | Numerical differences from the observer over 120, horizontal and spatial respectively. Neither establishes physical range across uncertain zones. |
| `checked`, `hints`, `variants` | Names compared, those that resemble the objective, and the species-plus-role subset. Declared owners, PvP, offline and labels over 64 bytes skip the text check. Divide by `checked` only when positive. |
| `hintXYZ`, `hintInside` | Name hints with all three coordinates, and name hints inside the horizontal circle. The latter can lack a height. |

The private character journal can retain four distinct hinted labels per scene with an optional template and the observer, indicator and unit coordinates from one reply. A later more complete reply replaces the entire example. No coordinates are joined across replies. The importer returns only counts from this section. It creates no catalog observations, ranked sites, interactions or failures from these examples. Keep the literal private. Never fill a missing unit zone from the observer's zone.

The add-on never restores survey state. Reading old survey tables cannot change a target, queue, action or installation. Keep the journal backup private. A later saved session can replace it.

The 60-second panel window records elapsed real seconds and a stop reason. Check `events_supported`, `stop`, `cost`, `coverage` and `slice_targets` in the import summary. The threshold checks use the fraction of timed list or batch slices over budget. They remain unknown without timed samples or a positive slice measurement. A recorded threshold crossing supplies that evidence for older exports lacking the peak. Neither the wall timer nor an event callback can resolve slice timing. `diffNew` counts new IDs found by membership comparison before queue admission. The marker range and elevation in `indicator` refer to the first observed indicator in that scene. A changed marker, observer error, overflow, clock fault or missing end to the timed window excludes a negative site. Inspect coverage even after a normal timeout, as the baseline can still be incomplete.

### Passive zone recovery and harvest checks

0.7.21 listens for optional `Event.Unit.Detail.Zone` notifications while the passive observer runs. After a named omission the observer can queue a fresh read for that ID if the event supplies the current zone. An in-area harvest clue can request the same check without an event. Both use the ordinary eight-row batches and share eight extra admissions per survey, at most once per tracked ID per scene. Only the first 64 distinct named omissions in a scene can participate. Availability changes invalidate the previous association. Never assign a unit the player's zone based on a map overlap.

In 0.7.22, direct English Harvest, Smash open and Sabotage tasks with an area map can check the mouseover at each successful list call. The observer never moves the cursor or targets anything. A new unlisted ID can join the normal batch schedule. A missing or partial reply can be retried **once per survey**, only if the same mouseover is still bound at the next scheduled list. This cannot schedule a list call. Zone retries share the existing eight admissions across all tasks.

Only matching neutral, healthless objects inside broad highlights can produce the private object examples. A separate selected enemy cannot supply their name, zone or position. An ordinary Smash remains a destructible. A tool clause retains its own checks. A broad circle alone never enables an interaction. Neither changing group progress nor a bystander roster establishes a failed site.

Run the packaged `tests/check_live_addon.py` as described above to exercise the Lua fixtures and both importers. The reconstruction in `tests/live_discovery.lua` uses invented names and positions with the recorded roster shape. The ordinary Python regression in `tests/test_ia_research.py` checks private projection, counter bounds and terminal output.

Version 0.7.23 also checks plain Smash destructibles for a matching neutral object. The first unlisted cursor check respects earlier arrivals. Only a matching unlisted clue can move its single zone retry to the next urgent slot. The panel separates unit lists and batch detail reads even if the timer reports zero cost. Eligibility and the deadline are checked again before reading. The [history guide](../../docs/IA_DEVELOPMENT_HISTORY.md#interpreting-cursor-checks-and-early-stops) explains the new optional counters and the `health_loss` stop.

### Roster diagnostics

Since 0.7.20 the observer retains the first 12 list attempts per scene in issue order. In `coverage[].roster` or `ia research --survey ID --json`, inspect each row separately. The terminal shows attempts in order. The HTML report groups identical results by baseline or comparison. For example, “8 × 130 numeric keys” means eight traversals of that size. The same keys can reappear.

| Field | Meaning |
| --- | --- |
| `kind` | A `baseline` seeds the normal queue. A `comparison` looks for changes against a baseline that can still be draining. |
| `state` | `failed` means an error or a non-table reply. `partial` means the cursor has yet to observe the end. Only `complete` receives a derived `shape`. |
| `player`, `strings` | The observer's own key, at most once, and all other string keys. Those strings can include players, stale IDs and previously seen entries. |
| `numeric`, `other` | Number keys and remaining key types. A string value under a number key cannot enter the queue as an ID. |
| `rosterLimited` | Later attempts were omitted when true. The scanner continues its normal work. The independent ring retains at most 16 scenes. |

A missing field in an old study leaves the roster unknown. A new empty array means no call in this scene. A complete row with four zero counts proves one empty table. A partial row counts only the visited prefix, including when a walk stops exactly at the chunk boundary. A completed traversal can precede completion of the detail sweep.

Counts include keys with false values and keys skipped after an event. Neither values nor keys are saved. An incomplete or limited roster, unsupported keys, or no other string key withholds a negative site even if an event supplied an unrelated name. Positive observations still require their own evidence. See [the five controls and timing limits](../../docs/IA_SURVEY_RESULTS.md#roster-diagnostics-in-0720).

### Selected unit comparisons

From 0.7.17, inspect `coverage[].selection` when present. This uses a hostile already in the current player sample. It does not select anything. Full, living, named non-player targets with no reported owner, foreign zone, PvP, offline, blocked or other-tag state qualify. Labels longer than 64 bytes are excluded. An absent section means no such comparison was recorded. Earlier studies have none.

| Field | Interpretation |
| --- | --- |
| `checks`, `listed` | Successful lists with a comparable target and the subset containing that ID. A false specifier counts as present. |
| `hints`, `listedHints` | Checks with a passive name hint and the subset also listed. Neither proves a zone. |
| `requests`, `sameName`, `noZone` | Successful batches requesting the then-selected ID, full non-player replies matching its ID and exact name, and the subset of those replies without a unit zone. |
| `positioned`, `zoneKnown`, `exampleListed` | Whether the first complete hinted selection was saved. The last two fields refer only to that example and are absent without it. |

The journal holds one complete selection example per scene, separate from the four missing-zone examples and the 64-row ring. It preserves selected and observer XYZ from the same sample plus the current marker when present. Only aggregate counts and flags reach the command report. Compare the two populations separately. An availability event can lead to a batch without a comparable list, and selection can change while a list drains. A selected unit alone can never supply searchable coverage. A scene with no detail rows remains `no_rows`.

For same-zone role guesses with a string specifier, `uncheckedVariants` counts skipped reference checks. This covers repeated spellings already retained in the scene and exhaustion of the eight-attempt study allowance. The field is separate from checked `variants`. Both rule out empty-site evidence. Ordinary confirmed matches still take precedence.

### Timed observer positions

From 0.7.18, `coverage[].observer` reports the number of distinct fresh player samples consumed in a scene, first and optional last elapsed milliseconds, the number of retained entry areas and a flag for an incomplete set. An absent section means no timed location evidence. This summary alone cannot supply a position or change site eligibility.

To see the private measurements, import the saved journal with `ia research --journal PATH`, then use `ia research --survey ID` or `--report NEW.html`. Compare first, last and save separately. Check the endpoint's age, height, marker and progress. An endpoint can sit inside two circles. A later save can follow travel or a quest change. A scene with one accepted sample has no independent last observation.

* The panel uses elapsed real time in the half-open 60 s window. Frame age comes separately from the existing freshness check under 350 ms. A cached first reading can predate the start slightly. Neither value is an absolute time.
* The existing 16-scene ring retains up to 32 observer points and 128 entry indicators. The nearest marker stays with its own endpoint even if the entry list was truncated. The independent 64-row detail ring is unchanged.
* A low-health stop, selected hostile, marker and observed player have distinct evidence. A position supplies no extra list membership, NPC sighting, completed action or movement instruction.

### Check historical approach geometry

Run `python -B -m scripts.ia_field.site_review $db $field $journal $backup` with an existing private catalog and the normal, pinned local sight layer. The tool reports geometry evidence at admission and does not issue movement. For a prospective comparison, start with a fresh catalog and query each field **before** importing its events. For a retrospective comparison use the completed catalog. Do not treat the latter as a prediction.

### Compare the scanners

Use the repository root, a trusted directory containing Lupa 2.9 for the local interpreter, and new paths under an ignored study directory. These are modeled seconds with invented observations. The script creates no real game session. It loads Taxi-owned Lua, creates temporary SQLite files and writes only the requested report.

```powershell
python -B -m scripts.ia_field.bench_discovery --lupa $lupa --repeat 9 --out $mainReport
python -B -m scripts.ia_field.bench_discovery --lupa $lupa --seconds 360 --case overload --case churn --case none --case far --out $stressReport
```

For a stability check repeat both invocations twice with new files, preserving the first pair as the primary comparison. Compare match times and API counts independently of machine timings.

See the [measured comparison](../../docs/IA_SURVEY_RESULTS.md) for interpretation. The report includes input hashes, full per-trial API counters and nearest-rank percentiles. `work_us` measures active slices, `api_us` includes even single rechecks, and `bulk_us` isolates frames with a list or batch request. `age_s` measures the oldest queued item per batch. Keep wall-clock assertions out of CI. The Lua contract uses the installed wheel and checks correctness under synthetic load.
