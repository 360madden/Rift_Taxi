# Instant Adventure development history

Use the local archive to answer three questions after a change.

1. Which transfers, approaches and objective stages failed, and where?
2. Did the group finish while Taxi was active? Which steps have independent evidence of participation?
3. Does the current reader and completion verifier still agree with the saved baseline?

Field and transfer receipts already persist in the private launcher directory. The add-on keeps a rolling character journal across successful saves. Index those sources **after play**. Nothing in the scanner, movement controller or release worker opens this database. No extra target searches are required. Practice scenarios never enter a launcher sync.

For a passive IA, preserve the study with its original stage and marker set. Version 0.7.17 adds [selection comparisons](../scripts/ia_field/README.md#selected-unit-comparisons). A nameplate, selected unit, returned detail and credited action describe different evidence. Retain their positions separately. The [Kingsward visit](IA_SURVEY_RESULTS.md#halcyon-gates) illustrates why a nearby selection cannot identify an earlier anonymous survey row.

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

# Export a private snapshot of this page to a new local file.
python -B taxi.py ia research --report .\visit-review.html

# Compare a new build with the frozen evidence without updating the index.
python -B taxi.py ia research --check --folder $field --journal $journal
python -B taxi.py ia research --check --sync
```

Use any number of journal or folder arguments. Pages contain the latest 20 imports in each list. Use `--limit 1` through `--limit 128` and `--offset N` for older rows. IDs are local to this archive. A journal event and a field finish can describe the **same** visit. Follow `journalEvent` and `attempt` on the two records. Never add their counts. Server time, when present, is in Unix seconds. A frame clock measures the observed interval, which can start after the adventure began or include waiting for a transfer.

The development database is `artifacts/ia-research.sqlite3` in a checkout or `~/.rift-taxi/ia-research.sqlite3` for the installed runtime. Keep the database, saved journals, JSON output, raw folders and their backups private. No character name, shard, actor ID, process identity, file path, unit ID, raw input or arbitrary error message is needed in the archive. Quest names, instructions, positions, timing and anonymous associations can still be sensitive. No automatic deletion occurs. Preserve the original files for replay. Use an existing backup before replacing an archive or moving between installations.

## Review positions offline

Open the new HTML file in a browser. It contains the selected page, any explicit case and directly linked records. The totals in the header refer to the archive at export. A later import cannot change an earlier copy. Use a new filename to export again. A large archive can be split across files with `--limit` and `--offset`. The export limits the combined raw trace size to 24 MiB. Use an ignored private folder outside published source.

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

The reader parses a bounded literal subset of SavedVariables. It never evaluates Lua. It indexes only IA confirmations and ignores personal turn-ins. New entries keep separate first and last observed stages and the player position at confirmation. In legacy journals, recovering endpoints requires a matching original confirmation with the same full quest, zone and frame time. Do not use later changes to fill a restored entry.

A possible field match needs the same character, actor, quest and zone tags. Its journal tick must fall between the final active publication and the matching completion publication, at most 35 centiseconds apart across 24-bit wrap. A known link epoch must agree. Link off vetoes the association. If both UTC clocks exist, a coarse launcher window also excludes incompatible dates. Multiple candidates in either direction suppress the join. Legacy tags and clock residues can repeat. Even a unique match remains a correlation. Describing an unfinished stage additionally checks its objective tag, required total and available marker geometry. A stage description alone never links a group completion.

## Regression protocol

The first import stores immutable source hashes and the derived case. Copies and overlapping snapshots do not increase counts. A richer original snapshot can supply missing facts but cannot replace measured totals. The same opening with changed sources fails the batch. Unsupported or malformed data rolls back the transaction. An ordinary sync hashes the settled receipts and skips unchanged attempts.

Use `--check` against the same original sources after a policy, parser or map change. It requires exact journal bytes and re-derives each selected case, including the entire location and action trace. It reruns the existing completion verifier for in-run finishes. An interrupted run shows what happened under the original policy. Evaluating what new inputs would have done still requires a controlled model or separately authorized trial. A changed verdict or trace fails the check, lists the affected fields and leaves the baseline intact. Inspect the original case and the [existing verifier](LIVE_ADVENTURES.md) before deciding whether an intentional change needs a separate baseline. A missing original cannot be reconstructed from the summaries.

The index does not promote any place into the live scanner. Validate proposed objective sites on independent visits to the same exact variant, stage, area, build and floor. Assess approaches against terrain and current observations separately. Dungeon validation remains deferred.
