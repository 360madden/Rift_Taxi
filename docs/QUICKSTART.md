# RIFT Taxi on your PC

Use Python 3.11 or newer. Open PowerShell in the folder containing `taxi.py`. No account, API key, model download or AI desktop tool is needed to run Taxi. The Windows window uses Tk from the standard Python installer. The terminal and practice commands work without Tk.

## Start with the game closed

```powershell
python taxi.py
python taxi.py ia practice
python taxi.py ia practice --style melee
python taxi.py ia practice --scenario supplies
python taxi.py ia practice --scenario drill
python taxi.py ia practice --scenario probe
python taxi.py ia practice --scenario defense
python taxi.py ia practice --scenario council
python taxi.py ia practice --scenario winterguard
python taxi.py ia practice --scenario gustriders
python taxi.py ia practice --scenario snow-furies --sight --facing
python taxi.py ia practice --scenario movement
python taxi.py status
```

The first command shows the short guide. Practice shows the local controller working through a blocked path, two enemies, a self-heal and a rescue. Compare the hit distances and total travel between ranged and melee. To see how it handles missing quest credit, run `python taxi.py ia practice --scenario missing-credit`. This deliberately ends with exit code 1. Simulations send no game input and create no adventure history.

**Try a supply run** with `python taxi.py ia practice --scenario supplies`. Fetch two crates, deliver them, fight wolves for pelts, collect both drops and make the second delivery. Then clear a den, disable a beacon, repair a console, use a powder keg, rescue a scout and defeat the commander. Add `--style melee` or `--json`. This exercises local decisions on simulated observations. The [installed add-on checks](LIVE_ADVENTURES.md#fetching-looting-and-using-quest-tools) separately test inventory and ability discovery.

**Try an ambush** with `python taxi.py ia practice --scenario council`. The attacker starts behind the player and the model withholds spells until the player turns. The counter should still read 0/2 after the attacker falls. The two leaders bring the total to six hits, four on named targets. Try `--style melee` to see the difference in approach distance.

**Try Winterguard Assassins** with `python taxi.py ia practice --scenario winterguard`. This uses the local driver and simulated controls. The first name search fails. Watch Taxi detect a slide, clear the corner and find eight enemies. Try `--style melee` for a closer approach. Add `--json` to check the eight distinct targets, 16 hits, eight matched counter steps and final release. The wall and enemies are simulated.

**Try the village hunt** with `python taxi.py ia practice --scenario gustriders`. Taxi fights off a wildcat at 1/6, goes around cover on the way to the third patrol and finishes the empowered enemy after 6/6. The simulated wildcat adds eight defensive hits without advancing either objective. Look for `6/6, 1/1` and the separate completion event. Add `--json` to inspect `killStageCounts`, travel, detours and release.

**Try other journal objectives** with the same command. Use `drill` for eight placements and eight gem pickups, `probe` for a targeted tool followed by ten creature drops or `defense` for four simulated waves. Check **Items held** after collection and **Combat** for hits on named targets versus all hits. Each run needs a separate simulated completion event.

**Check movement** with `python taxi.py ia practice --scenario movement`. Taxi follows a simulated guide through three bends using position updates ten times per second. Look for one forward press, turns while running and confirmed release at the end. The percentage is the share of the first-to-last forward interval with W down. Add `--json` for exact counts and simulated hold times.

**Watch the run** by opening `taxi-motion.html` from the portable bundle. Choose **Compare** for a side-by-side view, **Side** to check footwork or **Overhead** to follow the trail. Drag the timeline to pause. The corner button hides controls and Escape brings them back. See the [offline viewer guide](../scripts/motion_preview/README.md) for the optional source build.

Use `python taxi.py commands` to browse the full index, `python taxi.py commands route` to search it or `python taxi.py help ia start` to inspect a command. A spelling suggestion never runs a command for you.

If you installed the wheel, replace `python taxi.py` with `rift-taxi` or `python -m rift_taxi`. The wheel has no Python runtime dependencies outside the standard library. For offline route planning, try `python taxi.py local journey --start entrance --destination bank`. This uses a small demonstration map.

## Optional Windows window

Open `python taxi.py ui`. Every tab shows the equivalent PowerShell command. Select **Copy command** or press **Ctrl+Shift+C**. Opening a tab, editing settings or copying a command sends no game input.

If the add-on is missing or out of date, **Preview** and **Run one IA** show a setup command. The window never executes that command. After installing and reloading, press **F5** to refresh the file check. **Practice** remains available offline.

| Shortcut | What it does |
| --- | --- |
| Ctrl+1 | Preview the current character and objective after switching to RIFT. |
| Ctrl+2 | Configure one supervised adventure. Starting requires a separate action. |
| Ctrl+3 | Review private local results. Press F5 to refresh. |
| Ctrl+4 | Choose a practice scenario. Compare melee and ranged in any combat scenario. |
| Esc | Cancel a pending preview or request a stop when Taxi has focus. |

## Set up a read-only preview

1. Run `python taxi.py status` to compare the bundled and installed add-on versions and all ten files. For a first install, run `python taxi.py install-addon`. To replace an older copy, finish any running adventure, then run `python taxi.py install-addon --update`. The updater prints the location of the backup it makes before replacing changed Taxi files. A matching installation is left alone.
2. Enable **RIFT Taxi** in RIFT's add-on list and reload the game UI. Check the version on the panel against `python taxi.py --version`. For a different RIFT directory, append `--addon 'D:\RIFT\Interface\AddOns\RiftTaxi'` to `status`, `install-addon`, `ui` or `ia start`. The installer expects an existing **AddOns** folder. The window has an **Add-on folder** button for locating the installed files.
3. In RIFT, turn **IA link** on. Run `python taxi.py ia preview` and switch to RIFT within five seconds. Keep the grid visible and clear. Use `--delay 10` for a longer switch or `--scale 80` for an 80% game UI scale. This is the in-game percentage, independent of Windows scaling.
4. Check the health, objective and shared progress. A valid sample can show the source of a target or marker, observed reach and an available ability slot, interrupt, heal, interaction or tool. The in-game panel has the actual names. The preview identifies blockers such as AFK, open services or multiple adventures. Turn **IA link** off again before a separate start.

For a large search area, **to edge** shows how far you are from its boundary. An amber message identifies an unrecognized task or a missing interaction target. A combat bar can be ready even when the objective is unsupported. If the game only offers scenery, stop the run and check the surroundings.

Check the counter **before accepting travel**. A hunt already in progress cannot demonstrate the whole objective. Before leaving a scaled party, get clear of nearby enemies. Your level can drop before the return teleport takes effect, even if the game showed you out of combat.

Taxi reads the active player's learned abilities through RIFT's add-on APIs. Leave **Character** blank to use the foreground player. To restrict a preview or start to one character, add `--character 'Name@Shard'`. Changing characters, zones or link sessions during a run stops it. Start a fresh preview on the new character.

Inside the game, use `/rifttaxi status` for the full text behind shortened labels. `/rifttaxi next` and `/rifttaxi auto` change which watched quest the panel follows. `/rifttaxi help` lists all panel commands. These commands cannot start gameplay.

## One supervised Instant Adventure

Use the **0.7.10** add-on and matching companion. Version 0.7.8 also supports the counter checks for fresh starts and outbound teleport. Reload the RIFT UI after updating. Leave the grid fully visible. Press the period key to close the Instant Adventure window if it covers the grid. Leave the outbound question open. The preview warns if the selected line shows zero but Taxi cannot confirm the other objectives. The panel and `/rifttaxi status` show your five-second [personal damage rate](LIVE_ADVENTURES.md#combat) during a quest.

| Where you are | Command |
| --- | --- |
| At the objective after accepting travel | `python taxi.py ia start --fresh --minutes 6` |
| At the initial English IA prompt, **Teleport** and **Ignore** visible | `python taxi.py ia start --teleport --minutes 6` |
| Require a zero start with outbound travel, installed sight maps and stationary facing | `python taxi.py ia start --fresh --teleport --sight --facing --minutes 6` |

Both teleport commands include recognition, the click and loading in the same six minutes. Taxi checks for a stable arrival at zero before it can move. **If it stops, check the prompt, group and position in RIFT immediately.** Leaving the group and accepting a return trip are separate. See [travel and recovery](LIVE_ADVENTURES.md#travel-before-the-first-action).

On the supported Windows build 1185, add `--facing` for a read-only check of your character's ability direction while stationary. Try `python taxi.py ia preview --facing` with the link on for an input-free reading. See [stationary facing](LIVE_ADVENTURES.md#stationary-facing) for limits. For an offline run with no game or desktop access, use `python taxi.py ia practice --scenario snow-furies --style ranged --facing`.

The Snow Furies practice map comes with Taxi. With a [private local sight layer](LIVE_ADVENTURES.md#local-line-of-sight), use `python taxi.py ia last --sight` to inspect recorded attempts offline. In a read-only preview, `--sight --facing` shows modeled cover and the angle to the current target. Each live launch needs its own options.

**Real input can put the game account at risk.** Only start a deliberately supervised test. Join one IA in RIFT, check the scene and leave **IA link** off. Stand still with W forward and A/D turn. Close chat and all dialogs except the initial question when using `--teleport`. For an ordinary run at a clear destination without the zero requirement, use the following command.

```powershell
python taxi.py ia start --minutes 5 --scale 100
```

Switch to the intended RIFT window within five seconds. After that countdown, click **IA link** once within the next 25 seconds and leave the pointer still. The local controller checks the active character, actor, objective and controls. It can approach, select, fight, recover and try supported interactions. The limit is 1–10 minutes or `--seconds 1` through `--seconds 600`. Starting a run never queues the next adventure.

Start with autorun and follow off. On an open approach Taxi holds W and steers with A or D when the position updates support it. It releases for actions, hazards, lost feedback and arrival. Leave the movement keys alone while it runs. The release worker can lift held keys. It cannot verify the state of a game autorun toggle.

**Hold F12 in RIFT to stop.** Ctrl+C in the launching terminal or closing the launcher also requests a stop. If needed, use `python taxi.py ia stop` in a second terminal from the same installation. When several recent attempts are unfinished, give the exact ID from `ia history`. A stop request alone does not confirm release. Check the result and verify W, A, D and the left mouse button if release is uncertain.

## Read the result

```powershell
python taxi.py ia last
python taxi.py ia last --verify
python taxi.py ia last --verify-hunt
python taxi.py ia history --limit 10
python taxi.py ia last --json
```

`ia last RUN_ID` selects a previous attempt. `ia last --folder 'D:\Taxi\older-attempt'` reads a folder containing `trial/result.json` or `travel/result.json`. If travel stopped before a trial, `ia last --sight` shows the travel result and reports that there is no trial to review. JSON returns `"sight": null`. Check the click and release status before responding to any remaining prompt.

The history distinguishes a group event, personal hits, late credit and release. Shared progress alone cannot establish individual damage or uninterrupted autonomous completion.

Use `--verify` on a successful run to check its original frames, decisions and input releases offline. Add a run ID or `--folder` to check a specific run. The original result stays intact. Check **Coverage** separately from the group event. If the last update showed combat, check the game before trying to teleport.

Use `--verify-hunt` for a counted hunt, including a sequence of counted kill objectives. Exit 0 requires each counter from zero, a direct hit on a different eligible target for each step, its clear and the matching quest event. A switch between counters must show an empty target. An otherwise valid replay with partial or unavailable coverage returns 1. An unverifiable run returns 2. The shared journal cannot rule out help from other players.

When available, **start** and **last count** show the first and last shared objective readings. They can refer to different stages. If the game reports credit without any controller input, Taxi marks the run unsuccessful. An attack attempt does not prove damage.

For a counted kill objective, look for **kill steps with hits**. A result of 5/5 means five distinct targets had direct hit evidence followed by matching progress. Check that the start was 0/5 and the group quest was confirmed in the same run. Zero matched steps or an unreliable measurement fails the run. Mixed objectives may have no such comparison. The game's shared event alone cannot establish solo credit.

Use `--json` on `status` or a specific `ia` command for a single document. Exit code 0 means the command succeeded, 1 means a run or simulation fell short of its success checks and 2 means a command or setup error. A successful history lookup can describe a failed run. Check the result fields before acting.

Keep receipts private. Source runs live under `artifacts/ia-runs` and wheel installations use `~/.rift-taxi/ia-runs`. They can contain process, character and location data. Practice never writes a run.
