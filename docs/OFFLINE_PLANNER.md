# Offline route planner

On LEGION, double-click **RiftTaxi Planner** in `C:\work\Rift_Taxi\artifacts\route-planner`. The shortcut opens the editor and offline simulation together. No account, internet connection or game session is needed. Private map data and saved files stay on LEGION.

## Try a route through trees

Choose **Zones → Routes → Trees**. Pick a crossing to see the trunk and the checked path around it. **Reverse** swaps directions. Select **Try without guides → Create route → Run route** to give the controller just the start and destination. **Use checked trail** brings the guide points back before you create the route.

On a surveyed two-point travel leg of 1–24 units, the planner can retry a blocked tree approach from the original start. The original blocked attempt stays available for comparison. This retry leaves saved waypoints unchanged. It does not restart a timed combat trial.

Choose **Examples → Forest fight**, then **Route notes → Find detours for 2 legs**. A trunk blocks the approach to the clearing and a steep slope blocks the exit. The dashed blue line previews both repairs. Wait for the result, choose **Use detours** and press **Run route**. The offline character should reach the clearing, fight and continue to the exit. Both guide points take one Undo to remove.

**Tree detour** isolates the trunk. **Long ridge detour** starts with a 424-unit straight line across steep terrain. These examples use the private map layers on LEGION. Reopen the shortcut to pick up a new build.

## First route

1. Choose **New route**. The name at the top left is optional. Click the map once for the start and again for the destination. Keep clicking to extend the route, then choose **Done**.
2. Drag a marker to move it. Click a line to insert a waypoint or pull the line sideways to add a bend. **Ctrl+Z** reverses one edit. Escape or dropping outside the map cancels a marker move.
3. Select a waypoint on the map or in the list. Choose **Travel**, **Stop** or **Fight**. Drag the radius slider to change the fight area. Enable **Auto-defend** if you want to test surprise attacks during travel.
4. Choose **Run route** for a fresh terrain and combat simulation. **Preview** simply moves a marker along the plan. **Show plan** and **Show run** switch views. Use the timeline or **View events** to inspect a particular moment.
5. Use **Save route** for a permanent copy. **Open** lists the newest 100 local routes and tests. Choose **Browse files…** for other files or drop a single JSON file on the map.

For precise entry choose **+ Coordinates**. Paste an X, Z pair into X, or enter the coordinates individually. **Add & next** or Shift+Enter keeps the form open. Leave Y blank for sampled terrain. Use a measured height for an elevated structure. In the sidebar, Tab between X, Y and Z, then press Enter to commit them together. Escape cancels the edit. New points follow terrain where available. Reopened numeric heights stay fixed unless you select **Terrain height**.

The desktop editor saves one recovery draft, even if you only placed the start. Look for **Draft saved**. A fresh launch restores it. If you switched to an example, use **Open → Resume draft** before editing another route. Saving a route writes a separate `.route.json` file in `artifacts/route-planner/routes`. Existing files are preserved with numbered copies. Use **Save test with route** to keep blocked sections and ambush settings in a self-contained `.trial.json`. Drafts and plain routes contain no test settings.

## Travel between zones

Press **G** or choose **Zones**. The current local index covers 14 zone labels and 229 named pins. **Places** lets you search for a quest hub, portal, entrance or other landmark. A portal pin is a location only. Select a named place instead of relying on the approximate center of a zone.

- **Routes → Terrain** lists checked trips by zone and place name. Search for **Obsidian Bridge** to try the crossing alone or the 83-point **Ember Watch to Atia** route. The longer route covers about 1,452 horizontal units. It starts 71.2 units from the Ember Watch pin and ends 95.5 units from the Atia pin. The stops on the banks and steep turns are travel stops. Each direction has its own checked stops.
- **Routes → World map** offers five longer outlines. The Stillmoor trip from Sanctum visits six zones. Jump between zones to inspect the path. If terrain heights are missing, **Preview trip** shows the line on the map and skips motion, collision and combat tests.
- **Layers → View surveyed area** shows where checks are available. Blue marks terrain, mint marks surveyed objects and gold marks objects known only by their bounds. The local surveys include 16 eastern Ember Isle tiles. Missing objects, unresolved markers and gaps in terrain still limit coverage. A blank area gives no clearance information.

## Choose a practice character

Open **Zones → Quests** or **Zones → Instant Adventures** and select a built-in practice trail. Use **Offline player** to pick a character. For an unlisted character choose **Add character…**, type a name or `Name@Shard` and press **Use**. You can also keep **Practice CPU** for the original one-second interval.

**Strike every** sets the minimum simulated interval between hits to 1, 1.5 or 2 seconds. Selection, movement and a blocked swing can delay a hit further. This setting applies to moving and stationary practice. It does not infer a build, class, abilities or key bindings from a name.

Changing player clears the previous replay and restores that player's chosen interval and starting count for each regular quest. To carry a new count forward, choose **Restart** at the frame you want. A completed preview by itself leaves the starting count unchanged. Selections last until the planner window closes. Each new run starts from the trailhead with fresh targets.

The desktop host reads folder names under the local RIFT Interface Saved directory on launch. It offers character and shard pairs without opening addon files or exporting account names. This list can be incomplete or historical. Select the player explicitly. Practice never identifies the active login or transfers progress to RIFT.

## Try a regular kill quest

Open **Zones → Quests** in the desktop planner. Pick a route such as **Guard post practice**, choose **Thin the pack** or **Road raiders** and press **Run CPU**. The simulation leaves your current route draft unchanged.

Each quest has a kill quota followed by a leader. Watch the counters change when the simulated quest journal confirms each kill. The CPU can move between two nearby wolves without returning to the trail between them. After the last kill, it clears the target and resumes travel. Use **Result** to jump to arrival.

Choose a starting count to skip credited kills. For example, choose **3/3 wolves** to hunt only the alpha, or **All kills credited** to follow the route without a fight. This choice sets the initial state for one practice run. It does not read or save progress in RIFT. Both quests use synthetic encounters on the local survey.

To repeat a quest after an interruption, pause the replay or drag the slider to the decision you want. **Restart at 2/4** starts the trail again with two kills credited. The fraction includes the leader. A defeated wolf with credit still pending does not count. The new run starts at the trailhead with no selected target. Each quest has its own starting count.

## Practice changing objectives

In the desktop planner, choose **Zones → Instant Adventures**, pick **Ember Watch practice** and press **Run CPU**. The run uses the checked Talos Landing to Atia trail. The route and current draft stay unchanged. **Guard post practice** is a shorter example.

- **Moving mobs · Group** starts a search off the trail. The dashed line shows the trail and the solid line shows where the CPU walked. A teammate finishes the scouts during the second chase. Watch the CPU stop, clear the old target, rejoin the trail and head for the captain.
- **Moving mobs · Solo** requires both scout kills and the captain. A friendly scout and a hostile with a misleading name test target selection. The CPU checks the species ID and waits for the selected target to be confirmed. It only strikes while stationary and within four units of a clear target.
- **Two quests · Solo** runs **Road patrol** followed by **Signal for help**. The group rallies on the trail after the captain. The CPU waits for movement to stop and combat to end before it starts the next quest. It collects two supplies and lights the beacon at the destination. Each interaction needs a usable object at the correct stop and a later journal update.
- **Two quests · Group** lets a teammate finish the scouts and collect the second supply cache. Watch the CPU change objectives mid-chase and again on its way to the second cache. The CPU still has to light the beacon. A missing interaction credit stops the exercise after five simulated seconds.
- The **Stationary** options keep the hunt on the trail. In **Stationary · Group**, group credit arrives during the second fight.
- **Result** jumps to the end. Pause or scrub to inspect the search, targeting, hits, objective credit and regrouping. In a two-quest run the journal switches at **Patrol complete**. Look for **Adventure complete** and **Beacon 1/1** at the end. **Back to replay** returns to the original observations. **Preview both legs** remains available separately for route editing.

The terrain comes from local surveys. Quest rules, patrols, health, boulders and group updates are simulated. The CPU looks for eligible mobs within 20 units and keeps the chase within 40 units of the objective marker. It checks for obstacles, steep slopes and missing ground on the way out and back. It can stop if it runs out of safe search paths. Imported adventure recordings have no verified mob identities and remain replay-only.

If the quest journal briefly disappears, the CPU releases movement and waits for a fresh observation. Losing sight of a selected target can prompt a new search. Losing sight after striking requires confirmation of the original target or a progress update. Three consecutive unconfirmed selections block another attempt on the same objective count. A confirmed selection never authorizes a strike on an unseen target.

To rerun the interruption checks without a game or installed survey, use `python -B -m scripts.check_adventure_resilience`. This checks 648 combinations across three observation and route settings, twelve patrol phases, three patrol speeds, three strike intervals and both group modes. The script exits with a failure if a required confirmation, interaction, return to the trail or final release is missing.

Choose **Zones → Instant Adventures**. Start with the Guard post replay. Follow the objective from West trail, watch the group complete it during combat and see the next target change to Lookout. **Plot this leg** copies the selected travel segment into the planner. Check that path before saving it.

Eight other examples use named pins in Silverwood, Freemarch, Stonefield, Gloamwood, Scarwood Reach, Stillmoor, Shimmersand and Ember Isle. Their objectives, group progress, transfers and fights are synthetic. The [historical zone list](https://riftgrate.wordpress.com/reference-list/reference-list-archive/) provides context for the selection. [Gamigo’s Instant Adventures guide](https://support.gamigo.com/en/support/solutions/articles/201000105424-rift-instant-adventures) describes the separate instance format.

For a continuous trip choose **Ember Watch practice → Preview both legs**. This connects the Talos Landing approach to Atia via Ember Watch. Choose **With fight → Create route → Run route** for a simulated encounter at Ember Watch. The character must settle there, clear combat and resume from its observed position. **Farhall via Ember Watch** is a separate trip.

Open or drop a single `.adventure.json` file in the `taxi.adventure/1` format to review a recording. The replay holds travel during combat, death, instance transitions and uncertain objective or position updates. The [sample recorder](../samples/adventure/capture.lua) uses a supplied Inspect interface. Its [offline check](../samples/adventure/check_capture.py) supplies synthetic observations. The planner never queues, installs an addon or sends game input.

## Test a blocked road

Select a travel waypoint between the start and destination, then choose **Test blockage**. The numbered markers identify the first and last blocked guides. The orange stroke includes the whole obstruction. Required stops and fights must stay clear. Add separate sections for a road with clear gaps. Choose an encounter under **During the detour** and press **Run test**. **Edit blockage** changes the test. **Clear test** returns to the original route.

- **Examples → Continuous switchbacks** runs eight successive reversals under one obstruction. Open **View events → Turns** for measured progress or **Late pairs** for the four reinforcement groups after each shield loss. Switch defenses in the event window to compare the same encounter schedule.
- **Examples → Two mountain posts** runs two separate detours with a mandatory fight in between. Three late pairs also inflict extra damage while alive. Change the encounter to four pairs to see the projected health stop.
- **Examples → Guardian Bridge** loads a surveyed crossing with explicit deck heights. Use **Layers → Inspect bridge deck** to compare the deck with the ground below it.

These are offline checks against local terrain with simulated encounters and obstacles. A result marked **incomplete trial** means arrival did not exercise the whole reinforcement schedule.

## Browser-only editor

Open `artifacts/route-planner/RiftTaxi.html` in a current desktop browser for a standalone map and preview. This version saves downloads and uses browser draft storage. To run a blocked test, choose **Route tools (…) → Test a blocked section**, download the trial, then open it with **Rehearse a route** in the same folder. Keep generated pages and map layers private.

1. Use **Find** to search for a place or enter X and Z separated by a comma. **Layers** offers the whole map, contours and the reference path where available. Scroll to zoom around the pointer. Drag empty space to pan.
2. Choose **New route**, name the route and set the area and travel intent. Use **Add points** to place waypoints or **Trace** to drag along a road freehand. Each stroke creates travel guides and takes one Undo to remove. Zoom in for finer bends. Use **+ Coordinates** beside Waypoints for exact coordinates.
3. Click a line to insert a waypoint. Drag a marker to move it. Select its row to edit name, action or XYZ. Double-click the row to zoom in. Reorder with the arrows or by dragging rows. **Undo** restores the last edit.
4. Use **Stop** for a required halt or **Fight** for a planned encounter. Select the marker to set its radius in source units. Defensive travel intent and deliberate fight stops are independent.
5. **Preview** moves a marker at an assumed six horizontal units per second. Choose **Continue** after each planned stop. Drag the timeline to inspect a particular stretch. The displayed travel time excludes waiting and combat.
6. **Save route** requests a JSON download. **Open** reads a saved file. Its destination remains a required stop if you extend it. Change that stop to Travel if it should become a pass-through guide. Recent routes holds up to twelve drafts in this browser when storage is available. Keep files for permanent use.

Use V for Edit, D for Draw, T for Trace, F for Fight, S for Stop, H or held Space for Pan, 0 for Fit, Escape to finish drawing, Ctrl+F to find, Ctrl+Z to undo and Ctrl+S to save. You can also drop one saved route onto the editor to open it.

The plus beside a search result appends the place with the current drawing action. Zone centers only move the view. **Route tools** beside the route title can reverse the route, close a loop with a direct leg, or retrace a path using new travel guides. Retracing preserves existing encounters once.

### Review a difficult leg

Select a warning in **Route notes** to zoom to it. For a leg between 1 and 512 units, select its arrival point and choose **Find detour**. Taxi tries nearby guides on short legs and uses a bounded grid search for longer or more difficult paths. It checks known terrain, nearby grades up to 50% and selected object outlines. A blue line previews the suggestion. **Use detour** inserts the guides. **Keep as draft** leaves an unverified suggestion available for editing.

The desktop planner can check two to eight flagged legs together. Choose **Find detours** to rehearse the entire proposed route with all mandatory stops and fights preserved. **Use detours** stays disabled if the simulated character fails to arrive. Cancel to leave the plan untouched. Review bridges separately.

If standard steering cuts a corner into a tree, another mapped object or a steep bank, Taxi can replay the same route with tighter turns. **View events** lets you compare both attempts. The replay starts from the beginning, keeps the original stops and checks every movement step. Only a complete arrival can replace the blocked result. A bridge in that part of the route rules out this turn adjustment. Timed blockage tests keep their original steering schedule.

When a local detour needs several tight turns, the desktop editor can compare one simpler path. It selects the alternative only if it needs fewer guides, covers no more distance and finishes sooner without lowering minimum health or increasing the number of route recoveries.

When a trunk blocks an endpoint, Taxi may suggest moving an automatic-height travel point up to four units. Review the displacement and choose **Move start** or **Move destination** to accept. Fixed heights, stops and fights stay put. Taxi will not relocate both ends of the same leg.

### Rehearse with Taxi

**Repeated arrivals after shield loss.** In **Rehearse a route**, enter `2x7 @ 5!! +2x4` to model a missed heal, a failed shield and four late pairs. The CLI uses `--repeated --reinforce --last-stand --emergency --no-heal-response --no-emergency-response --hostiles 2 --waves-per-fight 7 --prolonged --damage-per-second 5 --late-hostiles 2 --late-delay .25 --late-delay 1.25 --late-delay 2.25 --late-delay 3.25 --scenario recovered` with a saved fight route. For mixed groups replace `--late-hostiles 2` with one `--late-count 1` or `--late-count 2` per delay. Add `--late-dps 1` for one extra HP per second per surviving reinforcement.

Each arrival needs a fresh reduction in the previous roster. The controller allows up to four new groups of one or two, at most four active targets and at most two outstanding strikes. It rechecks reach, damage, cooldown and a projected reserve strictly above 25% on every sample. The 5.5-second finishing window stays within the original hold. A new group never resets the timer. A rising loss rate, missing evidence or insufficient reserve halts the simulation.

For three to eight linked reversals under a continuous obstruction, the search spans up to 28 route units and 33 units of actual travel per reversal. It checks the original waypoints, swept terrain, branch separation and protected stops. Ambushes in a saved detour trial depend on measured motion. Stationary combat time cannot advance the turn count. Run `python -B -m scripts.check_chain_patrol` on LEGION to verify the mapped chain, denser guides, rounded corners, failed and expired shields and refusal cases.

**Late reinforcements and linked switchbacks.** On LEGION open **LinkedFailed.html** for a missed shield or **LinkedExpired.html** for an expired shield. Both use the private **Linked switchbacks.route.json** plan with one continuous barrier over the first pair of U-turns and a gap between the last two. **LinkedDouble.html** blocks both pairs continuously. Use **View events → Recovery → Reroute · 2 switchbacks** to frame the complete path. **Waves** shows when the late pair arrived and the revised HP reserve. **Health** shows the subsequent clear or stop.

In **Rehearse a route**, enter `4x3 @ 7!! +2` or `4x4 @ 7! +2`. The CLI accepts `--reinforce --late-hostiles 2 --late-delay 0.4` in addition to the shield-loss options below. Delay is measured from the last stand in 0.05-second steps. Group sizes 3–6 exercise refusal. Without `--reinforce` the injected pair also causes a stop. The default damage rate covers the whole encounter unless you add `--late-dps`.

Without `--repeated`, Taxi can accept one intact pair before clear, with at most four hostiles and two strikes remaining in total. It rechecks the original deadline and the projected reserve immediately. It grants no new protection or cooldown reset. A group arriving during postcombat rest interrupts recovery. In the missed-shield fixture a pair arriving after 0.25 seconds hits the 25% cutoff and stops the run. At 0.40 seconds the estimated reserve is 29% and the fight clears at 35% HP.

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

On LEGION, open `WatchPatrol.html` in the same folder to see two example fight areas and a simulated recovery. For your own plan, double-click **Rehearse a route** in the planner folder, then choose a saved JSON file. You can also run `pythonw scripts/rehearse_editor_route.pyw` with Windows Python and Tk. The default pauses at the first planned fight. Choosing recovery tests the controller against synthetic combat and health events. No ability is cast.

The launcher reuses identical pages in `artifacts/route-planner/replays`. Its cache targets six pages and 256 MiB, retaining the page being opened. Only stamped, unedited cache files with matching hashes are eligible for eviction. The cleaner skips saved routes, older exports, changed files, hard links and busy files. Run `python -B -m scripts.planner_storage` for a read-only estimate of storage used by Watch simulation reports. On local NTFS, `--compact` compresses eligible reports in place and checks their content hashes.

**Taxi model** toggles between the simple preview and the prerecorded controller path. **Play trace** follows the amber line. Red intervals show simulated holds. Select **View events** to jump to a turn, stop or recovery. Model time includes those holds. Changing the route hides the old trace. Save and rehearse again to update it.

The offline follower steers through guides and settles at required stops, carrying its ending pose forward. The editor build checks the plan digest against the selected map and samples the pinned terrain triangles when available. Standalone rehearsals without surface callbacks interpolate authored heights. Missing heights can block a span. Inspect `unusedAttacks` for injections after arrival, `lastObservedRelease` for feedback and `releasedAtEnd` for the in-memory backend. A recovery at the destination counts separately from actual movement resuming.

## Understand the map

The main-world map uses source X to the right, Z down and Y for height. Other worlds may reuse XZ. Place names are search aids. Approximate zone centers do not define boundaries. Local terrain and source body outlines cover only part of this world. The profile samples the terrain beneath the line and leaves gaps over unknown surfaces. Entering a height fixes Y while moving the point. Check **Update Y from terrain** to estimate it again. Saved numeric heights reopen fixed.

Amber dashes identify steep terrain or possible crossings of selected bodies. The local tree survey covers 120 placements. Trunks, low branches and fallen trees have walking-height outlines. A canopy alone is advisory. The search leaves a 0.6-unit margin around blocking outlines and the desktop simulation checks actual tree triangles through each movement step. Some other objects have only conservative boxes. An outline may include open space, multiple floors or an arch.

The local elevation grids include the riverbed. Without a water mask, Taxi withholds walking routes on ground at or below Y = 820 in these packs. The Watch example ends before the bridge. The terrain below the deck cannot supply deck height. Unmapped objects, water and dynamic obstacles still require independent verification.

The two verified geometry exports retain the source mesh's alternating diagonals. These use triangle heights and contours. Other grids use bilinear estimates. Incomplete cells remain unknown. Run the geometry packer with `--verify-diagonals` and optionally `--extended` to repeat the check on retained inputs.

**Layers → Inspect bridge deck** compares the 76 deck triangles with the terrain beneath them. Automatic waypoint height stays unknown over bridge outlines. With the matching eight-body mesh, the rehearsal switches between ground and deck at the bank intersections and checks a swept box against 1,481 remaining bridge triangles. The box extends 0.35 units in X and Z and 0.05 to 2 units above the modeled feet. The crossing permits at most 0.12 units of lateral Z error from the ridge. An independent centerline estimate left 0.152 units beyond the nearest modeled moving-object margin. Unknown motion, unmapped objects and live actor contact remain unverified.

The saved `taxi.route-plan/1` schema carries a route name, zone, map ID and hash, travel intent and two to 500 XYZ points. Height may be null. A fight has a 1–50 unit radius at a stop or destination. Taxi refuses unknown commands and documents claiming permission to execute. Fresh qualification of position, map, motion, survival and route clearance is required before online use.

## Build and inspect

Run from the Taxi root on LEGION. The desktop build needs the verified map layers, Python, Node.js, local `artifacts/route-planner/qa/node_modules/playwright-core` and Chrome or Edge. Verification used Python 3.14, Node 24 and Playwright Core 1.58.2. The shortcut targets the local `pythonw.exe` with `-I -B "C:\work\Rift_Taxi\scripts\start_planner.pyw"`. This avoids depending on Windows file associations. The hidden host uses local pipes and an isolated browser profile. The desktop page alone, opened as a regular HTML file, cannot request a new simulation.

After changing the editor, rebuild the private page. The next two commands check the startup route and the full workflow in separate temporary profiles. A browser check uses a separate folder for draft and save tests.

```powershell
python -I -B scripts/start_planner.pyw --build
python -I -B scripts/start_planner.pyw --check
node scripts/check_prototype.cjs (Get-Command python.exe | Select-Object -First 1).Source
```

The desktop host writes `draft.json` through an exclusive temporary file. If a forced shutdown leaves an autosave busy warning, use **Save route**, close all planner windows and move the leftover `artifacts/route-planner/draft.json.tmp` aside. Keep the previous draft and the saved routes.

For a standalone page, omit both optional map inputs to create a coordinate grid without private data.

```powershell
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --guide artifacts/watch-guide-1182-v1.json --out artifacts/route-planner/RiftTaxi.html --replace
python -B -m rift_taxi.plan_itinerary "path/to/my.route.json"
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --plan "path/to/my.route.json" --scenario recovered --out artifacts/route-planner/Replay.html
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --trial "path/to/my.trial.json" --out artifacts/route-planner/Trial.html
python -B -m rift_taxi.plan_rehearsal "path/to/my.route.json" --scenario persistent --out artifacts/route-planner/trace.json
```

The builder selects one of `tiles-world.json`, `tiles-silverwood.json` and `tiles.json`, in that order. Optional `geometry-extended.json` or `geometry.json` supplies the terrain and outlines. `places.json` adds the search index. The local packing scripts under `scripts/pack_planner_*.py` document their static inputs. Game assets stay outside Git.

To compare the local tree and object packs against their retained sources, supply the corresponding folders and seam index. The tree pack contains 21,424 triangles in 151 bodies with 136 near-ground outlines. The bounds pack supplies 150 boxes across 80 objects. Anchors without shapes cannot establish collision geometry.

```powershell
python -B -m scripts.pack_planner_trees $worldArtifacts $patchArchive --verify
python -B -m scripts.pack_planner_bounds $seamIndex --verify
```

Run the Python regression suite and the JavaScript checks with Node. The optional browser check needs an existing local playwright-core module and a Chromium executable. It runs headless in a temporary profile.

```powershell
python -B -m unittest discover -s tests -v
node --test tests/test_planner*.js tests/test_route*.js
$env:NODE_PATH = (Resolve-Path artifacts/route-planner/qa/node_modules).Path
node scripts/check_route_editor.cjs artifacts/route-planner/RiftTaxi.html "C:/Program Files/Google/Chrome/Application/chrome.exe"
```
