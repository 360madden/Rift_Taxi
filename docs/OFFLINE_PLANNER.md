# Offline route planner

Open `artifacts/route-planner/RiftTaxi.html` on LEGION in a current desktop browser. The generated page contains the map and tools. It needs no server, account or game session. Keep that page and the map layers private. A route JSON contains only your plan and the map reference.

## Draw a route

1. Use **Find** to search for a place or enter X and Z separated by a comma. **Layers** offers the whole map, contours and the reference path where available. Scroll to zoom around the pointer. Drag empty space to pan.
2. Choose **New**, name the route and set the area and travel intent. Use **Draw** to place points or **Trace** to drag along a road freehand. Each stroke creates travel guides and takes one Undo to remove. Zoom in for finer bends. Use **+** beside Waypoints for exact coordinates.
3. Click a line to insert a waypoint. Drag a marker to move it. Select its row to edit name, action or XYZ. Double-click the row to zoom in. Reorder with the arrows or by dragging rows. **Undo** restores the last edit.
4. Use **Stop** for a required halt or **Fight** for a planned encounter. Select the marker to set its radius in source units. Defensive travel intent and deliberate fight stops are independent.
5. **Preview** moves a marker at an assumed six horizontal units per second. Choose **Continue** after each planned stop. Drag the timeline to inspect a particular stretch. The displayed travel time excludes waiting and combat.
6. **Save route** requests a JSON download. **Open** reads a saved file. Its destination remains a required stop if you extend it. Change that stop to Travel if it should become a pass-through guide. Recent routes holds up to twelve drafts in this browser when storage is available. Keep files for permanent use.

Use V for Edit, D for Draw, T for Trace, F for Fight, S for Stop, H or held Space for Pan, 0 for Fit, Escape to finish drawing, Ctrl+F to find, Ctrl+Z to undo and Ctrl+S to save. You can also drop one saved route onto the editor to open it.

The plus beside a search result appends the place with the current drawing action. Zone centers only move the view. **Route tools** beside the route title can reverse the route, close a loop with a direct leg, or retrace a path using new travel guides. Retracing preserves existing encounters once.

### Review a difficult leg

Select a warning in **Route notes** to zoom to it. **Find detour** on the arrival point tries nearby guide points for a 1–64 unit leg. A blue line previews the suggestion. Choose **Use detour** to insert those points, or cancel to leave the plan unchanged. Only known terrain with nearby sampled grades at or below 50% is considered. The search avoids selected projected bodies. This is a local planning aid with incomplete obstacle coverage.

### Rehearse with Taxi

**Late reinforcements and linked switchbacks.** On LEGION open **LinkedFailed.html** for a missed shield or **LinkedExpired.html** for an expired shield. Both use the private **Linked switchbacks.route.json** plan with one continuous barrier over the first pair of U-turns and a gap between the last two. **LinkedDouble.html** blocks both pairs continuously. Use **View events → Recovery → Reroute · 2 switchbacks** to frame the complete path. **Waves** shows when the late pair arrived and the revised HP reserve. **Health** shows the subsequent clear or stop.

In **Rehearse a route**, enter `4x3 @ 7!! +2` or `4x4 @ 7! +2`. The CLI accepts `--reinforce --late-hostiles 2 --late-delay 0.4` in addition to the shield-loss options below. Delay is measured from the last stand in 0.05-second steps. Group sizes 3–6 exercise refusal. Without `--reinforce` the injected pair also causes a stop. The damage rate is the total for the encounter, including reinforcements.

Taxi can accept one intact pair before clear, with at most four hostiles and two strikes remaining in total. It rechecks the original deadline and the projected reserve immediately. It grants no new protection or cooldown reset. A group arriving during postcombat rest interrupts recovery. In the missed-shield fixture a pair arriving after 0.25 seconds hits the 25% cutoff and stops the run. At 0.40 seconds the estimated reserve is 29% and the fight clears at 35% HP.

If shorter bypasses fail, two opposing switchbacks under one continuous obstruction permit a search up to 48 units ahead and 60 units of actual travel. This exception covers four bends. The three-unit lateral limit and stop, branch, terrain and bridge checks remain in force. A clear gap calls for separate returns. Run `python -B -m scripts.check_linked_patrol` to reproduce the mapped tests. The synthetic obstacle radii include 0.10 extra units over the 0.60 test radius.

**When protection fails.** On LEGION open **ShieldFailed.html** or **ShieldExpired.html**. Use **View events → Health** and select **Shield failed** or **Shield expired**. Compare the projected reserve at that moment with **Clear after shield loss**. Select **Recovery → Reroute · tight turn** to see the full U-turn or the separate 104° corner. The private **Switchback patrol.route.json** is editable in the planner. Its 32 test obstacles and ambush schedule belong to the rehearsal and are separate from the plan.

For a saved fight stop, enter `4x3 @ 7!!` in **Rehearse a route** for a failed heal and failed shield. Use `4x4 @ 7!` for a missed heal followed by shield expiry. The CLI equivalent for the first case is `--scenario recovered --hostiles 4 --waves-per-fight 3 --damage-per-second 7 --no-heal-response --emergency --no-emergency-response --last-stand`. For expiry omit `--no-emergency-response`, set four waves and add `--prolonged`.

With the finishing option enabled, Taxi considers up to four remaining hostiles after a recent confirmed reduction. It checks reach, the existing strike cooldown, at most two more strikes and 0.8 seconds of residual combat. The budget is at most 2.5 seconds within the current hold. Projected HP must remain above 25% after allowing for peak observed half-second losses, with a minimum assumed loss of four percentage points per half second and an extra damage tick. The controller rechecks the budget during combat. It grants no extra HP, protection or combat time. Unapproved arrivals, stalled progress or an inadequate reserve stop the run.

**Tight turns.** Taxi rounds an obstructed sharp bend on the outside, checking the terrain and each leg in sequence. Separated arms permit a switchback. Crossing arms, insufficient separation, near reversals at a single corner, bridge conflicts or missing support can rule it out. On an unobstructed approach of 100° or more it aims for the guide before rotating toward the next leg. Run `python -B -m scripts.check_switchback_patrol` with the private layers for the two shield cases, the unobstructed route and refusal checks.

**Missed or depleted healing.** Open **BridgeBends.html** or **SilverBends.html** on LEGION to see missed heals during detours. Open **BridgeDepleted.html** for five fights where both healing charges run out. Select **View events → Health → Backup shield** for the trigger and HP. In **Recovery**, select **Reroute · 3 bends** to see the checked path around the obstruction.

For planned fights in **Rehearse a route**, enter `4x3 @ 7!` to withhold every healing response, or `4x5 @ 12` to exhaust both charges. The launcher includes backup protection whenever you specify incoming damage. On the command line add `--emergency` to the damage scenario. Add `--no-heal-response` for a missed heal or `--no-emergency-response` to let damage through the shield.

This simulation allows one backup request per hold after a missed heal, exhausted charges or a cooldown conflict. It models up to 2.5 seconds without incoming damage. The request restores no HP and takes a separate frame from striking. Without the finishing option, further damage in combat or surviving hostiles at expiry stop the run. In prolonged mode, a confirmed clear and a measured HP rise can allow up to four seconds for rest, subject to the 30-second hold limit. Fresh pressure during that rest ends the run. No movement resumes until full HP and two uninterrupted quiet seconds.

**Blocked bends.** If a straight bypass cannot fit, Taxi checks routes parallel to up to three ordinary bends. The existing limits of 26 units along the route, 34 units of actual travel and three units of lateral deviation still apply. Tight reversals, nearby branches, bridge footprints, missing terrain and required stops constrain the search. The saved route stays unchanged. Run `python -B -m scripts.check_bend_patrol` with the private map and plans to repeat the missed-heal runs and negative controls.

### Falling health and straight detours

Open **BridgeAttrition.html** or **SilverAttrition.html** in the same folder on LEGION. Choose **View events → Recovery → Reroute** to see Taxi leave the route around a simulated barrier. **View events → Health** jumps to a recovery request or the observed HP rise. The graph below the map tracks simulated health. Each of the three bypasses includes a fight partway along it.

For your own saved fight stops, enter `4x5 @ 7` in **Rehearse a route** for five groups of four and 7 HP lost per second. The equivalent options are `--scenario recovered --hostiles 4 --waves-per-fight 5 --prolonged --damage-per-second 7`. Add `--no-heal-response` to test a failed recovery. Without a damage rate, the existing fixed-injury scenario still applies.

The model starts combat at up to 88/100 HP and applies damage every half second. Two losses within one second at a resulting health of 60% or less can trigger a simulated heal while stationary. Each hold has two charges with a three-second cooldown. A successful response adds 35 HP after 0.25 seconds. Taxi needs to observe at least a ten-point rise within one second. Without backup protection it stops for a missing response or unavailable charge. Health at or below 20% always stops the run. Travel resumes after full health and two quiet seconds. No healing key is assigned.

On a straight approach, a mapped obstacle can trigger a longer bypass while traveling or after a blocked combat return. Taxi checks up to 26 units ahead, stays within three units laterally and allows at most 34 units of bypass travel. It may first turn and walk back 0.6 units for clearance. It checks the underlying terrain and sweeps the actual path around the obstruction. A bend, bridge, nearby branch or required stop can rule out the bypass. No progress is credited for a proposed path alone.

Run `python -B -m scripts.check_attrition_patrol` with the private layers and plans to check both patrols. The replay files use the EXTENDED_BRIDGE and EXTENDED_SILVER schedules. The 59 obstacle disks and all combat are synthetic.

### Shorter corrections and fixed injuries

Open **BridgeEndurance.html** or **SilverEndurance.html** on LEGION and choose **View events → Recovery → Rejoin 2.5 units ahead**. A synthetic wall blocks every local return to the interruption. The character starts walking to a clear point ahead, defends against another ambush, then completes the same correction. **Long holds** jumps to the 12-second mark of each extended encounter. The timer includes fighting, healing and quiet observation.

For your own saved fight stops, enter `4x6` in **Rehearse a route** to model six waves of four. Four to nine waves enable prolonged combat in the launcher. The editor and rehearsal CLIs use `--scenario recovered --hostiles 4 --waves-per-fight 6 --prolonged`. The initial deadline remains 12 seconds. Confirmed removal of one or two attackers can extend it to five seconds after that strike, up to 30 seconds from the first hazard. Health must exceed half and be at its highest level observed during the hold. Damage and arrivals alone give no extra time. The recovery scenario models successful hits and a fixed injured health level, so results do not predict actual survival.

After every local return fails on a mapped obstacle, Taxi checks points 0.5 to 6 horizontal units ahead on the same straight segment. The skipped section and the actual connecting path both require support and obstacle checks. Corrections can travel up to eight units while staying within three units laterally. Nearby branches, bridge footprints, corners and required stops constrain the search. A settled stop must still return to its original position. Progress is credited only after observed arrival and release. The driver stops if no checked path exists.

Run `python -B -m scripts.check_prolonged_patrol` with the existing private layers and plans to reproduce the two schedules and refusal cases. Python callers using custom map callbacks should pass `bridge_bounds=surface.bridge_bounds` together with the profile, height and sweep callbacks.

Open **BridgeRelief.html** or **SilverRelief.html** for overlapping attacks. Select **View events → Detour around obstacle** to zoom to a return. A red disk represents a synthetic exclusion zone, including the actor's clearance. The mint dashes show the checked detour and the ring marks the interruption point. The amber trace breaks at a knockback so it never depicts the shove as a driven shortcut.

In **Rehearse a route**, enter `4x3` for three successive groups of four at each planned fight. Groups arrive 0.75 seconds apart. Each keeps its own survivors and shares one ability cooldown. New arrivals interrupt healing. The default safety deadline stays at 12 seconds.

The editor accepts `--waves-per-fight 3` with `--hostiles 2` through `--hostiles 6`. Each `--wave-at SECONDS` adds a distinct group, even while fighting. Repeated `--attack-at` times during an active battle represent hits from the existing group. Use `--blocker X Z RADIUS` with mapped terrain for a synthetic circular obstacle. Run `python -B -m scripts.check_patrol_reinforcements` to reproduce both patrols and three refusal cases. The script contains the exact schedules under `SILVER` and `BRIDGE`.

Open **BridgeWaves.html** for four attackers per encounter or **SilverWaves.html** for six. In **View events**, choose a strike to see the surviving group size. Choose **Returning to the interrupted route** to zoom to a knockback. The mint circle marks the original position. **Back on route** marks the observed return after settling.

Group size is a rehearsal setting. It does not modify the saved route or authorize live input. The synthetic group starts near the encounter, stays fixed if the actor moves, and permits up to two distinct targets per simulated strike within four units. A repeat requires evidence of survivors, a simulated hit acknowledgment, release, and a cooldown cycle of at least one second. The model permits three strikes per group. Those numbers are assumptions for exercising the controller. The ordinary single-target policy keeps its existing limit.

The controller records the interruption before reacting to a knockback. It accepts displacements up to three horizontal units. When a mapped obstacle blocks the direct return, it checks up to 20 alternatives with one or two bends. A detour must stay inside the three-unit radius, travel at most five units, and respect terrain, swept clearance and stop boundaries. The actor turns at measured bends and settles within 0.05 units of the original position before continuing. The same checks apply at a planned fight stop. A safe landing allows stationary defense while the path is blocked. After recovery the controller checks again and stops if no safe return exists. Unsafe landings stop the run immediately.

To test a saved defensive route, add `--hostiles 4 --attack-at 4 --displace 4.25 0 2` to the editor build with `--scenario recovered`. This schedules a group at four seconds and a knock of two units along Z a quarter second later. Displacement arguments are elapsed seconds, X change and Z change. They require the mapped surface and active combat. Use `python -B -m scripts.check_patrol_waves` to check both saved patrols and the rejection cases. The script contains the exact schedules in `BRIDGE` and `SILVER`.

Open `BridgePatrol.html` and select **View events**. Jump to the ambush at 209.05 seconds and choose **Layers → Inspect bridge deck** to see the return crossing. **Layers → Load bridge crossing** loads a separate three-point route with fixed heights and a matched replay. Undo restores your plan. Editing the route invalidates its model until the exact document is restored or rebuilt.

The private Silver Landing patrol has 758 planned horizontal units and 10 encounters. The bridge version extends it to 1,020 units with five planned fights and eleven ambushes. Four occur on the deck. The example assumes a successful defense at each encounter.

With the pinned extended geometry, imagery and deck already present, pack the static mesh once from the retained RiftWorld artifacts. The optional independent crossing report uses the same WORLD and PATCH roots as the deck packer. Both packers refuse to overwrite existing files.

```powershell
python -B -m scripts.pack_bridge_mesh WORLD
python -B -m scripts.pack_bridge_crossing WORLD PATCH
python -B -m scripts.plan_bridge_patrol
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --plan "artifacts/route-planner/Bridge patrol.route.json" --scenario recovered --attack-at 4 --attack-at 18 --attack-at 42 --attack-at 63 --attack-at 85 --attack-at 100 --attack-at 120 --attack-at 167 --attack-at 180 --attack-at 197 --attack-at 209 --out artifacts/route-planner/BridgePatrol.html
```

The builder preserves changed route files. Add `--replace` to regenerate an existing HTML replay.

Open `WatchAmbush.html` on LEGION for a saved patrol with surprise attacks at 1.5 and 15 seconds plus two fight stops. Select **View events** and choose a Sweeping Strike to jump to its position. The bottom strip shows the simulated health and current action.

For another route choose **Travel and defend** in route details to allow defense while traveling. **Travel** holds movement under attack and only requests a strike at an explicit fight stop. Rehearsal uses the same saved points and a synthetic hostile and ability feed. It never sends a real key.

```powershell
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --plan "path/to/my.route.json" --scenario recovered --attack-at 1.5 --attack-at 15 --out artifacts/route-planner/Defense.html
```

`SavedRoute.from_file(path, identity)` loads the document. Each `update(xyz, yaw, health, combat)` consumes a fresh observation and returns one movement decision plus an optional Sweeping Strike request. The sample driver uses 50 ms frames, an in-memory key backend and the held-input controller. It releases partial turns and forward pulses within a frame. All identities, threats and health changes in the example are synthetic.

An attack suspends steering. A strike requires released movement, a selected attacking hostile within reach and a ready ability. Planned fights also check the authored radius. A second encounter during healing needs an observed clear and a distinct encounter ID. Repeated hits alone cannot trigger another strike. Full health and two uninterrupted quiet seconds precede a fresh steering decision. Unsafe displacement, stale feedback, death, release failure or a 12-second recovery timeout ends the run. The controller cannot prove a real ability fired or that terrain between saved points is clear.

On LEGION the **Rehearse a route** shortcut lives next to the planner HTML. Pick a saved route with fight stops and enter 1–6 attackers per encounter, or leave 0 to pause at the first fight.

On LEGION, open `WatchPatrol.html` in the same folder to see two example fight areas and a simulated recovery. For your own plan, double-click `scripts/rehearse_editor_route.pyw` with a Windows Python installation including Tk, then choose a saved JSON file. The default pauses at the first planned fight. Choosing recovery tests the controller against synthetic combat and health events. No ability is cast. Each run opens a separate, private HTML page under `artifacts/route-planner/replays`.

**Taxi model** toggles between the simple preview and the prerecorded controller path. **Play trace** follows the amber line. Red intervals show simulated holds. Select **View events** to jump to a turn, stop or recovery. Model time includes those holds. Changing the route hides the old trace. Save and rehearse again to update it.

The offline follower steers through guides and settles at required stops, carrying its ending pose forward. The editor build checks the plan digest against the selected map and samples the pinned terrain triangles when available. Standalone rehearsals without surface callbacks interpolate authored heights. Missing heights can block a span. Inspect `unusedAttacks` for injections after arrival, `lastObservedRelease` for feedback and `releasedAtEnd` for the in-memory backend. A recovery at the destination counts separately from actual movement resuming.

## Understand the map

The main-world map uses source X to the right, Z down and Y for height. Other worlds may reuse XZ. Place names are search aids. Approximate zone centers do not define boundaries. Local terrain and source body outlines cover only part of this world. The profile samples the terrain beneath the line and leaves gaps over unknown surfaces. Entering a height fixes Y while moving the point. Check **Update Y from terrain** to estimate it again. Saved numeric heights reopen fixed.

Amber dashes identify steep terrain or possible crossings of selected projected bodies. An outline can cover open space, multiple floors or an arch. A clear line on this overlay cannot establish walkability. The Watch example ends before the bridge. The terrain below the deck cannot supply deck height.

The two verified geometry exports retain the source mesh's alternating diagonals. These use triangle heights and contours. Other grids use bilinear estimates. Incomplete cells remain unknown. Run the geometry packer with `--verify-diagonals` and optionally `--extended` to repeat the check on retained inputs.

**Layers → Inspect bridge deck** compares the 76 deck triangles with the terrain beneath them. Automatic waypoint height stays unknown over bridge outlines. With the matching eight-body mesh, the rehearsal switches between ground and deck at the bank intersections and checks a swept box against 1,481 remaining bridge triangles. The box extends 0.35 units in X and Z and 0.05 to 2 units above the modeled feet. The crossing permits at most 0.12 units of lateral Z error from the ridge. An independent centerline estimate left 0.152 units beyond the nearest modeled moving-object margin. Unknown motion, unmapped objects and live actor contact remain unverified.

The saved `taxi.route-plan/1` schema carries a route name, zone, map ID and hash, travel intent and two to 500 XYZ points. Height may be null. A fight has a 1–50 unit radius at a stop or destination. Taxi refuses unknown commands and documents claiming permission to execute. Fresh qualification of position, map, motion, survival and route clearance is required before online use.

## Build and inspect

Run from the Taxi root. Omit both optional inputs to create a coordinate grid without private data.

```powershell
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --guide artifacts/watch-guide-1182-v1.json --out artifacts/route-planner/RiftTaxi.html --replace
python -B -m rift_taxi.plan_itinerary "path/to/my.route.json"
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --plan "path/to/my.route.json" --scenario recovered --out artifacts/route-planner/Replay.html
python -B -m rift_taxi.plan_rehearsal "path/to/my.route.json" --scenario persistent --out artifacts/route-planner/trace.json
```

The builder selects one of `tiles-world.json`, `tiles-silverwood.json` and `tiles.json`, in that order. Optional `geometry-extended.json` or `geometry.json` supplies the terrain and outlines. `places.json` adds the search index. The local packing scripts under `scripts/pack_planner_*.py` document their static inputs. Game assets stay outside Git.

Run the Python regression suite and the JavaScript checks with Node. The optional browser check needs an existing local playwright-core module and a Chromium executable. It runs headless in a temporary profile.

```powershell
python -B -m unittest discover -s tests -v
node --test tests/test_route_plan.js tests/test_route_review.js tests/test_planner_atlas.js tests/test_planner_terrain.js tests/test_planner_detour.js tests/test_planner_trace.js
node scripts/check_route_editor.cjs artifacts/route-planner/RiftTaxi.html "C:/Program Files/Google/Chrome/Application/chrome.exe"
```
