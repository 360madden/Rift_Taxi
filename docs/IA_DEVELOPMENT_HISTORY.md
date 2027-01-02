# Instant Adventure development history

With a reviewed local map, [look up static objects](IA_MAP_DISCOVERY.md#look-up-static-objects-offline) around a saved position and all highlights from that observation. Choose the stage and point IDs from the same archive. The map lookup adds no evidence to the journal.

Use the local archive to answer three questions after a change.

1. Which transfers, approaches and objective stages failed, and where?
2. Did the group finish while Taxi was active? Which steps have independent evidence of participation?
3. Does the current reader and completion verifier still agree with the saved baseline?

Field and transfer receipts already persist in the private launcher directory. The add-on keeps a rolling character journal across successful saves. Index those sources **after play**. Nothing in the scanner, movement controller or release worker opens this database. No extra target searches are required. Practice scenarios never enter a launcher sync.

For a passive IA, preserve the study with its original stage and marker set. Version 0.7.17 adds [selection comparisons](../scripts/ia_field/README.md#selected-unit-comparisons). A nameplate, selected unit, returned detail and credited action describe different evidence. Retain their positions separately. The [Kingsward visit](IA_SURVEY_RESULTS.md#halcyon-gates) illustrates why a nearby selection cannot identify an earlier anonymous survey row.

## Review XP and personal credit

Use one unchanged private copy of the character journal and a small local JSON file. This read-only report works for Standard and Intrepid. It does not open the game, launcher directory or history database. Keep the files and the resulting locations private.

```powershell
python -B taxi.py ia research --journal .\saved.lua --outcome --json
python -B taxi.py ia research --journal .\saved.lua --outcome .\notes.json --json
```

The first command prints the snapshot SHA-256 and numbered group completions. Choose a consecutive interval from **one observed run**. Verify the times, full quest IDs, zone and locations against your notes. The observer's position can still be in town. If the group changed, travel failed, or the journal rolled over, review the windows separately. The tool cannot recover a missing event or tell when an unobserved group changed.

Save the following example as `notes.json` with your digest, event numbers and observations substituted.

```json
{
  "snapshot": "replace with the 64 hexadecimal characters from the first report",
  "first": 1,
  "last": 2,
  "bars": [[34, 90, 100], [35, 60, 120]],
  "receipts": [
    {"event": 1, "evidence": "denied", "notice": true},
    {"event": 2, "evidence": "reward", "xp": 25}
  ]
}
```

- Each bar holds the character's unmentored level, current XP and bar maximum in time order. Include the starting and ending bars and one reading in each intervening level. Missing data can leave the gain unknown. This example crosses a level for a net gain of 70 XP. Only 25 XP are attributed, leaving 45 unassigned. Never add a receipt to the measured gain.
- Provide at most one combined receipt per event. Use `unknown` or omit it when only the group completion is established. A provisional participation message sets `notice`. Use `denied` for an explicit denial, `cache` for an attributable personal cache and `reward` for an explicit personal award. Only a reward may include itemized `xp`. A bar change can also include kills or discovery. The reported hits describe the journal sample, which does not count every interaction.
- Only when you independently witnessed the end of the **whole sequence**, add a top-level `"finale": {"event": 2, "evidence": "unknown"}` with the last event number. Record a separate personal receipt there if one was observed. Never copy the final quest reward into both places. A last boss, queue prompt, departure or end of file alone supplies no such evidence.

The report rejects mismatched snapshots and inconsistent entries. The notes are observations supplied by the reviewer. The [Hammerknell exercises](IA_HAMMERKNELL.md) demonstrate how to handle delayed receipts and zero-hit group completions without sending game input.

### Compare a whole run between two saves

Keep a private copy from before queuing and a new copy after the group ends and the bar settles. Record the actual order of the saves and the start and end of play. The add-on's changes list can reset on reload. The completion history survives across groups.

```powershell
python -B taxi.py ia research --since-journal .\before.lua --journal .\after.lua --outcome --json
python -B taxi.py ia research --since-journal .\before.lua --journal .\after.lua --outcome .\notes.json
```

The first command prints both file hashes, how many earlier entries overlap and any new group finishes with their event numbers in the later copy. Use those numbers for receipts. Replace `first` and `last` in the notes with the reported `baseline` hash. Keep the later `snapshot` hash. The two files now define the window. This example has 2,200 net XP and no itemized reward.

```json
{
  "baseline": "<SHA-256 of the earlier file>",
  "snapshot": "<SHA-256 of the later file>",
  "bars": [[36, 100, 5000], [36, 885, 5000], [36, 2300, 5000]],
  "barTimes": [1782215001, 1782215015, 1782215061]
}
```

The copies must differ and have the same character, ID and shard. The reader checks the same completion identities used by the archive, including repeated occurrences of one quest. At the 128-event limit, the earlier tail must still match the beginning of the later ring. A gap, missing overlap or reversed timestamp order stops the comparison. Save intermediate copies during a long session. Adjacent copies with no new completions can still measure XP. A new personal receipt or sequence end needs a matching new event.

A difference describes what was **recorded between those saves**. File contents alone cannot prove when each copy was made, whether every event was captured, or whether the player stayed in one group. Separate visits even if they show the same boss. For multiple visits in one pair use the single-journal event range and separate notes for each visit.

### Read the XP bar from the two saves

The 0.7.25 offline candidate records one optional, unmentored character bar when RIFT saves this add-on outside IA. Use the same comparison command without notes first. With two valid endpoints, `savedWindow` reports the net XP change, elapsed seconds and XP per minute, including queues, travel, recovery and other gains. An increase is possible with zero new finishes. A group finish can also accompany an unchanged bar. Neither observation assigns a reward.

- Check `baselineBar` and `savedBar`. Each includes the level, accumulated XP, XP needed and the server second. The RIFT server clock supplies the timestamps. A single bar cannot give a rate.
- A change of one level uses the remaining XP on the earlier bar plus the later reading. Skipped levels, a decrease at the same level or a changed cap at the same level leave the gain unknown. Supply intermediate readings to reconstruct a longer run.
- Supply both hashes and any receipts to review personal credit. Omitting `bars` uses the saved readings when both are present. An explicit list takes precedence for the receipt review, including an empty list to leave the gain unmeasured. `barTimes` must accompany your own readings. The separate save interval remains visible. Never add the two results.
- With older journals or a missing save callback, use measured readings in the notes. Check acquisition times before treating a pair as a run. The files may include other activity. A completed sequence and its personal award still require independent observations.

This path has only been tested with simulated saves. The first live comparison must verify that the save callback still has access to a fresh, unmentored player and that the recorded bar agrees with the displayed level, XP and maximum. Keep a separate reading before and after that comparison.

### Measure XP per minute

To compare whole runs, record a bar before queuing and one at the end. Include waiting, transfers and recovery in both runs. A window that starts during a quest measures only that period. Match level range, bonuses and other modifiers before comparing results. Never combine different groups to stand in for one run.

Optionally add `"barTimes": [1782214900, 1782215100]` to the example notes above, replacing both numbers with the actual Unix times in seconds. Give one strictly increasing integer timestamp per bar. Use the same time base as the journal's `serverTime`. The first reading must precede the first selected completion. Each later reading includes events up to and including that timestamp. Check that the selected event numbers cover all timestamped completions in that interval.

The `timing` report divides **net XP** by the full elapsed time. It also places each group finish between two readings. If two quests finish in the same interval the XP counts once. Inspect `intervals` for the original event numbers and the raw net difference. `xpInFinishIntervals` includes combat and any other gains in those intervals. Sparse or imprecise readings can move a finish from one interval to another. The amount attributed to rewards still comes only from explicit receipts.

Without a server time for a selected finish the split stays unknown, but the window can still yield a rate. If a bar difference cannot be reconstructed, net XP and the rate stay unknown. Preserve any earlier notes and use a separate copy for timed comparisons.

If shifting the server clock by one second in either direction changes the intervals, `timing.clockSensitivity` lists the affected event numbers. The earlier and later totals each count every overlapping interval once. A shift across the first or last reading may change the event set, including a previously excluded neighbor. That direction reports a coverage change and no alternative total. This check measures sensitivity to rounding. Actual clock differences and notification delays can be larger. Never pick the offset that gives the greatest award.

**Charge recovery to the run.** Keep the first reading before queueing and the last one after normal health returns. In one field visit, the visible completion and the next hunt appeared between the same two XP readings. A single second moved the apparent finish from an ordinary gain to a much larger one. Neither interval proves the amount paid for that quest. The net XP is unchanged, while including the time recovering from a death sharply lowers XP per minute.

Starting with 0.7.26, `postIADeath` can describe the last death observed within 30 seconds of losing the IA, even when no quest finished. It preserves the previous quest and observer position in `afterIA`, then `returnedHurt` when available, `down`, and any later `alive` and `home` readings. A time gives the add-on frame clock within that session. Do not compare it to Unix timestamps or subtract clocks across reloads. The record belongs to the latest save and can predate a chosen XP window. Neither the cause of death nor a reward follows from these samples. Older journals can lack the incident altogether.

### XP readings around an IA quest

Starting with the 0.7.24 add-on, `--outcome` also displays optional experience observations from the selected character journal. The same recorder serves Standard and Intrepid. An older save can still be reviewed with independent receipts and bar readings.

| Field in the JSON report | Meaning |
| --- | --- |
| `first` | Player XP bar on the first sampled frame of this quest occurrence. Joining partway through or changing zones can shorten the window. |
| `prior` | Most recent later sample before completion. It can be the first available reading if recording began late. |
| `finish` | Reading during the matching group quest event. XP can arrive earlier or later. |
| `follow` | One reading 1.5 to 2.5 seconds later if the same player and zone are still observed continuously. A newer finish cancels the previous check. |
| `listed` | XP displayed in the quest detail, when available. The actual personal payout remains unknown. |
| `pulses` | Number of XP change notifications during the observation if supported. A pulse has no quest identifier. |
| `observedXP` | Difference between the first reading and the event. |
| `latestXP` | Difference from the most recent reading to the event. This interval is usually contained in the previous one. |
| `laterXP` | Difference from the event to the follow-up. The `overlap` flag records observation of another active IA quest during this interval. |

All bar records contain `at` in seconds on the frame clock, `accumulated` XP and `needed` XP for that level. Missing endpoints, decreasing XP and a change in the required XP can leave a difference unknown. A detected rollover suppresses comparisons across the affected window (`reset` before completion, `lateReset` afterward). A missing measurement is different from a measured zero.

**Do not sum these differences.** Even a gain equal to the listed amount may include unrelated activity. Use the separate unmentored bar readings for net XP across the run. A second snapshot can fill a missing follow-up without creating another completion. Conflicting measurements fail the archive transaction.

## Everyday use

Run from a checkout, or replace `python -B taxi.py` with `rift-taxi` for an installed wheel. Each uses the archive beside its own managed run directory.

```powershell
# Show what is already indexed without creating files.
python -B taxi.py ia research

# Add finished launcher attempts once their exit receipts exist.
python -B taxi.py ia research --sync

# Add an existing copy of a character journal after RIFT has saved it.
# Use --folder for an older private directory holding admission or departure.
python -B taxi.py ia research --journal $journal --folder $field

# Inspect one ID from the local list. JSON includes private coordinates.
python -B taxi.py ia research --case 3
python -B taxi.py ia research --case 3 --json

# Read one survey save or a stage across saves. IDs are local.
python -B taxi.py ia research --survey 1 --json
python -B taxi.py ia research --stage 1 --json

# With a private static catalog, inspect the same sample and all of its highlights.
python -B taxi.py ia objects --catalog $catalog --stage $stage --point $point --json

# Export a private snapshot of this page to a new local file.
python -B taxi.py ia research --report .\visit-review.html

# Compare a new build with the frozen evidence without updating the index.
python -B taxi.py ia research --check --folder $field --journal $journal
python -B taxi.py ia research --check --sync
```

Use any number of journal or folder arguments. Pages contain the latest 20 imports in each list. Use `--limit 1` through `--limit 128` and `--offset N` for older rows. IDs are local to this archive. A journal event and a field finish can describe the **same** visit. Follow `journalEvent` and `attempt` on the two records. Never add their counts. Server time, when present, is in Unix seconds. A frame clock measures the observed interval, which can start after the adventure began or include waiting for a transfer.

The development database is `artifacts/ia-research.sqlite3` in a checkout or `~/.rift-taxi/ia-research.sqlite3` for the installed runtime. Keep the database, saved journals, JSON output, raw folders and their backups private. No character name, shard, actor ID, process identity, file path, unit ID, raw input or arbitrary error message is needed in the archive. Quest names, instructions, positions, timing and anonymous associations can still be sensitive. No automatic deletion occurs. Preserve the original files for replay. Use an existing backup before replacing an archive or moving between installations.

## Survey saves and stage positions

**List evidence in 0.7.20.** For a scene with zero rows, look for the [roster diagnostics](../scripts/ia_field/README.md#roster-diagnostics). The terminal lists calls in issue order. The private HTML report groups the same results by baseline and comparison. Use `--survey ID --json` for the four key counts, including any unfinished prefix. Older saves retain their original evidence. Reimporting cannot recover keys the scanner never recorded.

Import the original saved journals with `--journal`, including journals already indexed by an earlier version. Ordinary reads leave an older database untouched. The first import creates only the missing tables in the same transaction as the source check. A failed batch rolls back. Use `--check` with those files again to verify the parsed evidence without writing. A file digest alone cannot restore a survey or a position.

| View | What it preserves | What to check |
| --- | --- | --- |
| Surveys | One entry per distinct journal file containing a study. Identical study data from one character shares a record number across saves. | A repeated save can have a different current quest or player position. Neither count is a visit count. |
| Stages | Unique journal change samples for an exact character scope, quest, zone, typed objective key, normalized instruction, total and name. | A group event, survey and stage can describe the same observation. Keep each source of evidence separate. |
| Areas | The first observed survey marker, any entry indicators captured by 0.7.18 and every matching saved quest indicator, including unknown Y or radius. | XZ inclusion is independent for overlapping circles. Check height, ground, obstacles and current occupants separately. |

**Timed observer samples from 0.7.18.** A study can retain a scene even if it returned zero units. Inspect **First survey sample**, **Last survey sample** and **Saved position** separately. Selecting an available origin recalculates the area table and highlights the corresponding observer. The time is when the survey consumed the sample. Frame age measures how old the reading was at that moment. Two endpoints can hide movement in between. A single accepted sample has only a first point. Older studies remain valid with no timed position. Never substitute the save, an earlier change or a selected unit for missing measurements.

**Check the observer zone.** A recorded change takes its zone from the player. An objective marker can appear before the character travels. Use **Marker in several observer zones** to review cases where a marker repeats in one save across two player zones. The comparison requires the same quest key, name, typed slot, instruction, total, XYZ and radius. Each entry in `sharedMarkers` gives one other stage, point and observer zone for the matching marker. Either stage may contain later changes. An absent warning cannot verify the marker's zone.

**Compare stage** opens a separate map when the other point is in the export. If it is outside the page, look up the indicated stage with `--stage ID`. For an older point N, use `--before-point` with N plus one. Import IDs alone cannot establish which position came first. Neither the common journal nor a projected distance establishes a transfer event or a usable route.

A stage detail contains up to 192 observations, ordered by local import ID. If `beforePoint` is present, pass that number to `--stage ID --before-point NUMBER` for the preceding page. Each observation retains a representative journal SHA-256 and the number of copies. A repeated save of the same measured facts at the same frame time shares a point. Rows with no time remain source-specific. The game clock can reset. Do not infer a continuous trip or sum cumulative hit counters.

The survey context requires a single matching instant quest in the saved zone, the exact objective key, normalized label and total, and an unambiguous matching marker. Numeric and text keys remain distinct. Earlier samples must also match a saved indicator. Locations recorded during a stop, by an earlier change and at the later save can differ. Missing unit zones stay unknown. A selected name with no corresponding list row is still a clue for research. No marker, player location, hint or negative result enters active targeting through this archive.

### Group events and personal evidence

The **Journal** filter distinguishes objective hits, unmatched hits only, no recorded hits and older saves with an unknown breakdown. A hit can go unmatched when a target's name differs from the quest wording. The group can finish while the player is still waiting for travel. Conversely, an interaction can count without any damage. Keep explicit participation and denial messages separate from group events and XP. A wave banner alone does not close an adventure.

When saving a manual run, preserve the original observations and times separately from the add-on journal. A player position between two readings cannot establish a unit's position even when the player stayed still. Treat a map pair as X and Z with Y for height. Leave gaps, unavailable poses and transitions unconnected. A saved journal from before travel supplies no evidence about the later instance.

### Interpreting cursor checks and early stops

On 0.7.23, a plain **Smash** instruction can also yield a private prop clue while retaining its destructible checks. Inspect the cursor counts under `prop` or `harvest`. One check occurs at a successful scheduled unit list with an active area. The same ID can appear in many checks.

| Field | Meaning |
| --- | --- |
| `bound` | Checks returning a nonempty unit ID other than the player |
| `listed` | Bound checks where the ID was already a key in the list, including a false specifier |
| `hover` | Additional admissions for an unlisted cursor ID, including an allowed delayed retry |
| `lookupErrors` | Checks where the lookup raised an error |
| `checks - bound - lookupErrors` | Checks without a usable ID, including a cursor over the player |

An old record with only `checks` and `hover` cannot distinguish these outcomes. Keep the missing counters unknown. A tooltip can exist without usable unit data.

A `health_loss` interruption records the previous HP, reduced positive HP, maximum HP and the new observer location when available. The report displays health at stop separately from health at save. A fall alone cannot identify the cause or establish a death. Preserve the actual elapsed time. The interrupted window cannot establish that a site was empty.

### Harvest clues and delayed zones

Starting with 0.7.21, open a survey and select **Possible harvest object** to review a matching neutral, healthless object inside a broad quest highlight. The report keeps up to four locations per scene. Each point has the object name, XYZ, observer, containing marker, mouseover source and its own zone status. A later whole reading can replace an unknown-zone example at the same name and XYZ. Two nodes with the same name at different positions stay distinct. The count includes repeats. Hovering an object does not demonstrate that RIFT makes it available as a unit, that it can be harvested, or that it awards credit.

In `ia research --survey ID --json`, compare `zoneRetry.queued` with `zoneRetry.confirmed`. Only a new full non-player detail with matching ID, name, template value and current observer zone counts as confirmed. Earlier missing replies remain missing. A cancelled request can leave a queued count without a reply. `zoneRetry.harvest` and `zoneRetry.prop` count requests prompted by an exact clue. The remaining requests follow a zone notification. Older saves cannot reconstruct these counts.

In 0.7.22, **Possible prop** covers direct Smash open and Sabotage instructions. Private examples appear under `prop.examples` or `harvest.examples`. The ordinary summary keeps counts only. An unrelated selection, a corpse with an old quest tooltip, or an empty roster cannot establish an object's location. A clue inside a broad circle never publishes an interaction or a positive or negative catalog site.

The survey and catalog use the same [bounded validator](../rift_taxi/ia/survey.py). Only the explicit [catalog import](../scripts/ia_field/README.md#retained-observation-study) applies catalog operations. A timed study stopped early by an operator, display change or identity change cannot supply a negative location. Earlier negative entries in a separate catalog are never silently erased.

**Compare a zone change.** Keep the original saved files. The [arrival review](../scripts/ia_field/README.md#compare-arrivals-across-zones) needs the original order of consecutive changes. Filtering the archive to an objective can hide an intervening change and create a false pair. Compare the last observation in the old zone and the first in the next zone, including their time gap. A later matching save can supply alternative circles for comparison. It cannot establish that the character saw every circle at arrival. The [terrain results](IA_DISCOVERY.md#ground-at-the-first-destination) keep both observer positions separate from NPCs and from ground elevation.

## Review positions offline

Open the new HTML file in a browser. It contains the selected page, any explicit case, survey or stage, and linked attempts and events. The totals in the header refer to the archive at export. A later import cannot change an earlier copy. Use a new filename to export again. A large archive can be split across files with `--limit` and `--offset`. The export limits the combined raw trace size to 24 MiB. Use an ignored private folder outside published source.

* Choose **Surveys** for elapsed time, exposure counts, zone failures, safety stops and the area comparison. Use **Stages** for objective instructions, NPC names, recorded player positions and counters. Stage and survey shortcuts require the exact stage and a displayed point present in that survey save. The export checks all linked saves of each point, including those with a different representative digest. Links open the matching scene. Area numbers follow an unambiguous matching indicator set in the export. An M prefix marks a local label when that order is unavailable. Horizontal map distances are approximate metres in client coordinates.
* Filter for a stop reason, search for a title or quest key, or use the direct links between a journal entry and a case. Same-variant shortcuts require the full quest and zone keys. Compare the objective stage, floor and known area before drawing conclusions.
* Switch zones to inspect a departure separately from the landing. The chart uses X horizontally and Z vertically. The point readout includes Y. The fit button switches between the area and a closer view of the player. Toggle layers to isolate a marker, hostile or interaction.
* The field clock starts after travel. Move it to inspect observed positions through that time. Arrows seek individual releases. In the table, use a row button to locate the matching observation. An action highlights the pre-action position, even when the player moved before release. Progress and hit overlays occur at player positions.
* The report is self-contained. It loads no external maps, runs no saved scripts, sends no requests and does not update the archive. Anyone with the file can read its embedded evidence, including hidden layers.

## Read a case

A stopped attempt with reason `player_down` preserves the player's last position separately from any objective or target. Zero HP on the last frame rules out a personal clear even when the group counter advanced. Missing vitals can stop the trial but cannot supply a zero for the measured minimum. Preserve preexisting archives and original files when comparing earlier results with the newer replay. A [passive observation interrupted by danger](../scripts/ia_field/README.md#retained-observation-study) remains a separate journal study.

| Review | What the evidence supports |
| --- | --- |
| transfer_only | A travel receipt without a field trial. A stopped transfer can have a landing or loss of zero. |
| stopped | A trial did not establish an in-run completion. A later group event stays separate. |
| event_only | The opening quest advanced the bound completion counter. Full consistency replay did not succeed. |
| replayed | The recorded policy, controls, observations and releases passed replay. Full fresh step coverage remains unproven. |
| matched_steps | Replay covered all counted kill or interaction steps from zero. No complete transfer proof. |
| matched_trip | Same step standard plus replayed departure, landing, clock and both release ledgers. |

These are offline consistency levels. Local files can be edited or generated by a test. Even a complete replay cannot prove physical play, absence of allies or a personal final blow. Keep fresh live acceptance separate. In particular, a high damage total, shared change from 0/5 to 1/5, attempted use, or matching title cannot validate an interaction site.

* **Progress** records actual changes with the character position and elapsed time. A final event can replace a counter before its last step is visible. The raw last counter remains unchanged. A defensive interruption can change the current action without starting another objective.
* **Hits** under `stats` come from the original report. `observed` recomputes independent counter deltas from active frames, including older logs. Missing, saturated or reset counters can leave them unknown. Hit changes identify the observation time and player position. They cannot prove which attack caused damage. Replay supplies any stricter matched-step result.
* **Places** retain X, Y, Z with Y vertical. Zone tags travel with points. A departure in one zone must never be joined by a walking line to an arrival in another. A zero marker height on the wire is unknown. Area distances describe observed client coordinates. Meter scale and walkable terrain require separate evidence. Radius 255 can represent a capped radius.
* **Roles** separate the player's route from markers, nearby candidates, selected objectives, attackers, assist units and interaction targets. The same coordinates can serve different roles. Repeated identical samples share a count and time interval. A subject number is local to one attempt. A verified use is the pre-release target position after full independent replay. See [private location research](../scripts/ia_field/README.md#private-history) for the stricter stage-specific catalog and explicit historical lookups.
* **Actions** use the frame that justified each proposal. A release can follow deferred samples. Applied turns within a forward hold retain their own observation, direction and release time. Cancelled turns are excluded. Compare the released timeline with the saved action total before relying on an incomplete log.
* **Provenance** includes a recognized client build, optional matched companion version on disk, requested modes and a SHA-256 digest of selected local policy sources taken before launcher startup. The hash describes the files named in the launcher. It is neither a Git commit nor proof of the UI version actually loaded. A newer journal event separately reports the add-on version it observed.

## Joining old evidence

RIFT can save a table once and refer to it from several changes. The reader recognizes the exact two-line shared-table declaration, literal assignments to numbered slots' fields, and a single `RiftTaxiJournal` table. It interprets no commands or loops. Treat decoded tables as read-only. Quoted text remains text, and the integer key `1` stays distinct from the key `"1"`. Duplicate fields, incomplete references, unused slots, cycles and trailing statements invalidate the save. The original 2,000,000-byte input, 150,000-token and 16-level limits still apply. Expansion also has separate limits on visits and repeated text. Keep the original bytes for verification.

The reader parses a bounded literal subset of SavedVariables. It never evaluates Lua. It indexes only IA confirmations and ignores personal turn-ins. New entries keep separate first and last observed stages and the player position at confirmation. In legacy journals, recovering endpoints requires a matching original confirmation with the same full quest, zone and frame time. Do not use later changes to fill a restored entry.

A possible field match needs the same character, actor, quest and zone tags. Its journal tick must fall between the final active publication and the matching completion publication, at most 35 centiseconds apart across 24-bit wrap. A known link epoch must agree. Link off vetoes the association. If both UTC clocks exist, a coarse launcher window also excludes incompatible dates. Multiple candidates in either direction suppress the join. Legacy tags and clock residues can repeat. Even a unique match remains a correlation. Describing an unfinished stage additionally checks its objective tag, required total and available marker geometry. A stage description alone never links a group completion.

## Regression protocol

The first import stores immutable source hashes and the derived case. Copies and overlapping snapshots do not increase counts. A richer original snapshot can supply missing facts but cannot replace measured totals. The same opening with changed sources fails the batch. Unsupported or malformed data rolls back the transaction. An ordinary sync hashes the settled receipts and skips unchanged attempts.

Use `--check` against the same original sources after a policy, parser or map change. It requires exact journal bytes and re-derives each selected case, including the entire location and action trace. It reruns the existing completion verifier for in-run finishes. An interrupted run shows what happened under the original policy. Evaluating what new inputs would have done still requires a controlled model or separately authorized trial. A changed verdict or trace fails the check, lists the affected fields and leaves the baseline intact. Inspect the original case and the [existing verifier](LIVE_ADVENTURES.md) before deciding whether an intentional change needs a separate baseline. A missing original cannot be reconstructed from the summaries.

The index does not promote any place into the live scanner. Validate proposed objective sites on independent visits to the same exact variant, stage, area, build and floor. Assess approaches against terrain and current observations separately. Dungeon validation remains deferred.
