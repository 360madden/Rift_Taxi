# Live quests and Instant Adventures

RIFT Taxi includes a RIFT 4.4 add-on in [rift_taxi/addon/RiftTaxi](../rift_taxi/addon/RiftTaxi). The game runs it locally. It uses public add-on events and Inspect functions. It has no dependency on a previous character, private maps, sibling tools, a service, the desktop planner or game memory addresses.

For offline practice, see [Hammerknell and Murdantix](IA_HAMMERKNELL.md). After play, [review XP and personal credit](IA_DEVELOPMENT_HISTORY.md#review-xp-and-personal-credit) with an unchanged journal and private observations. A completed group quest can appear before arrival and does not establish the player's reward.

## Using it

Run `python taxi.py install-addon` or copy that folder into RIFT's AddOns directory. Use `python taxi.py install-addon --update` to back up and replace an older installation. In RIFT, open **Options → Addons → Refresh**, verify **RIFT Taxi** is enabled and reload the interface. Keep the folder name and files together. `/rifttaxi` toggles the panel outside combat. A newly added character is detected when the add-on loads for that character. The offline practice selector has no authority here.

The panel identifies the player, shard, calling, level and location. The live counter advances about five times a second on a responsive client. The ability count includes passives. It identifies an active adventure using the quest's `instant` domain. A similarly named tutorial or personal quest cannot start it.

### In-game commands

Type `/rifttaxi help` in the local game console. These commands work on the display only. They cannot start the Windows controller, enable the IA link or cast abilities.

| Command | Result |
| --- | --- |
| `/rifttaxi status` | Show the current character, full quest and objective, marker coordinates when available, contribution and next hint. |
| `/rifttaxi map` | In 0.7.19, compare all current search circles on the active IA objective while unlinked. The asterisk marks the suggested circle. See [map guidance](IA_MAP_DISCOVERY.md) for edge distance, terrain and historical locations. |
| `/rifttaxi recovery` | Read current HP, location, group and IA state. Show the next recovery step even with the panel hidden. |
| `/rifttaxi survey` | Report the optional [passive study](IA_DISCOVERY.md#passive-ia-survey), including rows, lists, errors and overflows. |
| `/rifttaxi survey check` | With the link off and panel hidden, preview the current unit search and its mode. This reads the player and current objective without listing nearby units or starting a timer. During a study it reports status. |
| `/rifttaxi survey on` | Check the current IA again and show the starting search name. A fresh player outside combat, working clock, hidden panel, link off and searchable objective allow a window of up to 60 real seconds. An unavailable search leaves the previous study intact. Repeating the command during the window cannot extend it. Each load starts disabled. |
| `/rifttaxi survey alert` | Request [one local prop notice](#one-prop-notice-after-teleport-in-0728) after changing zone. No survey starts. |
| `/rifttaxi survey here` | Consume a recent matching notice and recheck the current scene before manually starting the same capped survey. |
| `/rifttaxi survey off` | Cancel the notice, stop the survey and discard transient IDs. Keep this character's bounded local evidence for the next journal save. Showing the panel also ends the survey. |
| `/rifttaxi next` | Cycle to the next watched personal quest on the panel. |
| `/rifttaxi auto` | Resume automatic selection. |
| `/rifttaxi show`, `/rifttaxi hide` | Set panel visibility outside combat. With no argument, toggle it. Turn off **IA link** before hiding. |

The distance at the right of the title is horizontal. During passive IA search guidance, it reads **m to edge** or **Inside** followed by the area number. Other markers show distance to the marker itself. A long name can be shortened on the panel. Use `status` to see the original. A missing objective count stays unknown. An explicit zero is shown. The selector checks for a fresh player, role and quest sample and leaves the game's own watch list alone.

### Reading Standard and Intrepid guidance

From 0.7.22, **At departure** means to check the IA travel prompt before looking for targets. This requires an optional [reviewed waiting point](IA_MAP_DISCOVERY.md#stairs-and-departure-points). **Check floor** means an earlier measured site is above or below a reasonable direct approach.

**Smash open** refers to an object. A hand cursor and a cast can appear without a selected enemy. An explicit tool still takes precedence. For the Darktide Cultists instruction, **Possible match** asks you to check the selected Warblade's tooltip. The suggestion alone cannot enable an attack. A separate open bounty still uses its own target and count.

The panel distinguishes total tracked hits from hits matched to the objective. A **Group event** can occur without personal credit. The visible IA panel says **Check activity** after 15 continuous seconds without moving a metre, casting, changing selection or recording a hit. Standing still through repeated defense hits is normal. A party counter change or combat flag alone cannot reset the reminder. It never sends input, judges participation or recovers control after a pause.

On 0.7.23 a plain **Smash** task can also produce a private prop clue. Read the active tracker and checkbox before relying on a tooltip. A held tooltip in Hammerknell stayed at 8/15 as the tracker advanced to 14/15. Treat each new objective as a new search even if the room and model still look the same.

### Intrepid prop checks in 0.7.27

Use `/rifttaxi survey check` on the current task first. Two earlier marker-only instructions now have a passive search when the map shows an area. **Restored Glory** looks for a Desecrated Monument. **They Don't Make Them Like This Anymore!** looks for a Lost Weapon. A glimpse of a weapon cannot verify collection, delivery or personal credit.

The survey checks the exact English quest title, numeric slot 1 and the whole active line. The 15 Hammerknell instructions cover lanterns, eggs, weapon controls, explosive barrel pickups, treasure, stabilizers, monuments, totems, weapons, tomes and Death Spines. The Heart of Darkness has a separate **Seeds of Destruction** check. A missing area, a point alone or a placement tool disables these extra clues. A newly visible area can enable them on the next fresh sample. A new room or stage needs fresh evidence. A name inferred from the tracker remains a hypothesis until verified in the client.

The ordinary list tick can check the pointer once and reuse a normal detail slot. There is no new polling loop or permanent highlight scan. Preview uses no list. While the timer runs, the eight-row batch and 48-row-per-second limits still apply. An eligible neutral object must supply its own XYZ inside a current highlighted area. The private report retains up to four examples per stage with their observer and circle. A missing zone stays unknown unless a fresh detail confirms it. No private example supplies a target, movement command, inventory action, safe route or completion receipt.

### One prop notice after teleport in 0.7.28

1. Before joining, hide the panel, leave the IA link off and use `/rifttaxi survey alert` at full HP. This request lasts up to five minutes, including loading. No setting is saved.
2. After a change of zone, watch for **survey ready** followed by the search mode, subject, title and first instruction, ending in **Timer off**. The notice uses at least three consistent readings spanning 350 ms or more. It can recognize the 16 instructions above and both rooms for each of Barrel Bashers, Corrupted Rune Vessels and Some Disassembly Required. A defense, hunt, checked objective, tool step or missing area is unsuitable.
3. Independently verify the open tracker line, nearby named object or matching tooltip, stationary player, full health, floor, hazards and exit. A notice identifies the instruction only. It cannot see a model, certify a spawn or judge the route. Leave if the scene is unsafe or unsuitable.
4. Only for an authorized observation, use `/rifttaxi survey here` once within 30 seconds of the notice and before the original five minutes expire. This reads the player, cast bar, quest list and one quest detail again. A changed count since the last display tick can cause a refusal. So can a changed role, map, slot or quest, a gap of 350 ms, a shift over 24 m from the initial sample or loss of full health. An invalid notice cannot start another kind of survey. Never treat missing feedback as a refusal.

This moves the preview before the start command without spending any of the 60 seconds on setup. While waiting, the notice reuses the ordinary player samples and map. It cannot call the unit list, attach survey listeners, move the player, operate a prop or keep the player active. The same health and combat cutoffs apply after a manual start. Showing the panel, reloading or using `/rifttaxi survey off` clears the request. The original `survey check` and `survey on` remain available independently.

### Choosing a passive observation position

Check the objective and all current highlights from a safe location. Look for a clear view of named objective NPCs, check for unrelated events and patrols, and confirm a clear retreat toward the landing. Keep away from a blind corner or gateway when you would have to cross an active event to see the objective. A distance to the edge measures the search area only. In the [Aqueduct attempt](IA_MAP_DISCOVERY.md#aqueduct-field-check) a hostile reached the player almost 15 m outside the highlight. If no safe position is available, preserve setup evidence with zero timed seconds and leave the timer off.

Prepare the study and record the current start allowance while ungrouped. A reward can arrive before taking the teleport. If the task is unsuitable, leave promptly using the current menu text. A raid leader can see **Reset Instances** where **Leave Party** usually appears. Finish long reviews between groups. A checkpoint cannot leave a group during a pause. In one field check the game removed an inactive player while the Leave Party menu remained open. The next Join button looked available but the server temporarily refused entry. Recheck the roster, level and tracker before acting on an old menu. Respect the restriction and keep a denied request separate from an admitted visit.

### When a patrol reaches the observer

Since 0.7.16, the first observed player combat or measured zero HP stops a passive survey. Version 0.7.23 also stops on a measured drop in positive HP for the same player, zone, role and maximum HP. The console reports the stop. Take control immediately. The add-on cannot fight, move or leave the group for you. Even outside the highlight a boss can still deal damage. A stopped minute is spent. Preserve the elapsed time and journal.

### Guardian death and return to Sanctum

1. Check the live health bar and actual location first. Use `/rifttaxi recovery` for a fresh reading. A saved journal can still describe a corpse, and a return prompt can outlast the return. If alive in Sanctum, skip the teleport.
2. At zero HP use **Respawn** if shown. If a spirit is away from the angel, use **Return to Graveyard**. Right-click the **Messenger of the Vigil**. Choose **Resurrect me** and confirm **Resurrect** with the normal penalty for this route. There is no need to run to the body.
3. Check for positive HP on the same character. Resolve only the group joined for this test. Check the actual location again. When outside Sanctum, safely out of combat, and the current ability book shows **Soul Recall** bound to Sanctum and ready, cast it once. Allow the cast to finish. Verify arrival in Sanctum and positive HP separately. Preserve an existing party.
4. Leave the controller stopped. A new run requires separate admission. Respect manual takeover at every step.

**Recheck health after leaving.** Damage can persist after the group and quest disappear. A return to town with positive HP was followed by death. Check for continuing damage, combat and the resurrection penalty before declaring recovery. Returning to full HP under a temporary penalty can leave the normal maximum unrestored.

The 0.7.26 offline candidate recognizes Tavril Plaza in the observed capital zone. A mismatched zone yields a wait instruction. Sanctum Watch is the graveyard. When a player returns to another zone below full HP after an IA, the add-on warns once for that transfer. It watches the last unambiguous, living IA sample for up to 30 seconds using the existing update loop. A clock reversal, character or role change or ambiguous assignment clears the watch. No game command, additional unit lookup or scan runs.

The [private review](IA_DEVELOPMENT_HISTORY.md#measure-xp-per-minute) distinguishes the previous IA position, the first injured reading in the other zone, the death, the first positive HP and a recognized return. Client loading, incomplete samples or a UI reload can leave gaps. The guide cannot identify the damage source or verify safety at the next objective.

The IA panel can offer **Teleport** while the group still exists. Check the current action before clicking. For a test-only group, the character portrait's **Leave Party** command also exits the group. Verify the server's departure notice and recheck the current zone. A matching return offer can take this character to Sanctum without spending Soul Recall. Proceed only while away and check the destination after loading.

The link reports only the actual player's health for this stop. A dead target can still be a valid loot target. Missing health is a separate refusal. Even a matching group completion on a zero-HP frame cannot qualify the attempt. The guide uses English client labels and makes no clicks or casts. It cannot identify the contents of a native dialog. A missing ability book blocks Recall guidance while the live player can still supply a health and location check.

### Choosing a quest

* **Instant Adventures** take priority as soon as the journal identifies one. Join in RIFT. Multiple simultaneous adventure entries pause guidance until only one remains.
* **Next quest** cycles alphabetically through the character's watched or manually tracked personal quests. It changes only the Taxi panel. Use it outside combat. Clicking ordinary text on RIFT's own tracker can move the character when click-to-move is active.
* **Auto** clears that choice. Taxi follows a single manually tracked personal quest. Otherwise, selecting an eligible enemy matching one watched quest can focus it. Ambiguous matches wait for a selection. A new character, a new adventure or removing the selected quest clears the choice.

Taxi shows the next open objective and a map indicator if available. If several targets are outstanding, selecting a matching enemy brings that goal forward. For an interaction or delivery, use the named NPC or object in RIFT. **Ready to turn in** means the handoff is still outstanding. A marker's distance is horizontal in RIFT coordinates and does not establish floor, zone continuity or a walkable path.

### Combat

The live panel and `/rifttaxi status` show **DPS (5s)**. This is your qualifying damage in the last five seconds divided by five, including quiet time. Hits from other players, unrelated units and changes to a party counter do not count. A new quest, owner, zone or break in observation starts a fresh window. A burst that exceeds the display buffer shows `--` until the missing samples expire. The cumulative hit and damage totals stay separate. The rate is for display only.

Taxi can suggest a recently seen matching NPC within 120 m. It checks a rotating batch of up to 48 visible units per second plus the previous candidate. This can miss candidates. In passive mode, an eligible hunt detail farther away inside any current highlight can appear as **Seen** for that sample. **Historical** means a previous report. Both are display hints. Select the objective NPC and face it. A yellow neutral creature can qualify when its name matches an explicit kill instruction. The name check discards the location clause, compares whole words and handles plural family names with an adjective or age suffix. This is a limited English heuristic. Check the target before activating any ability.

The suggested slot follows the current learned abilities, ability target, range, cooldown, current cast, health, resources, focus limits and attack or combo points. Taxi looks for a repeatable ranged attack, a finisher, a high damage attack and a cheaper alternative. Slots may change outside combat. During an adventure, a hostile unit attacking the player or targeted by a fighting ally can also qualify. The add-on cannot see every obstruction or determine which way the player faces. RIFT controls actual casting. The fixed buttons require individual activation. **Stop** requests that the game stop attacking and casting.

An optional **Interrupt** button appears separately when the character knows a recognized instant single-enemy interrupt. A timed prompt requires an eligible engaged enemy with at least 0.35 seconds left on an interruptible cast and a ready ability. Check the cast before clicking. The button stays in place even when the prompt is absent. **Defend** identifies an unrelated attacker. **Assist** refers to another group member's ongoing fight during a combat, defense or escort objective.

Unknown ability effects, ambiguous spell names, passive effects, manual ground targeting and recognized splash or movement abilities are excluded. The classifier uses English effect descriptions and can miss valid attacks. It does not determine a full rotation for every specialization. A secure lock freezes bindings. When changing roles in combat, wait for the new profile to bind outside combat. The status line is guidance, and a previously bound secure button can still be visible when no suggestion is available. The panel cannot steer, choose rewards, operate world objects or guarantee an encounter.

In **0.7.7**, the add-on asks for the individual learned record when a ranged entry has no description in the bulk book. The ID, name, restrictions and costs must match. A missing effect stays unavailable. The bar uses the current character's information each time, including while the bound order is locked.

* A direct hit that can cover the target's remaining health takes priority over a long cast. A finisher can use an explicitly listed lower tier to end a fight. The estimate uses the lower end of a damage range. Mitigation and misses still matter.
* One point short of a full finisher, Taxi can favor a direct shot over a channel that would waste combo points. The book must explicitly confirm both point awards. The full finisher must improve on the earned tier and outrank the channel. This applies only when the target has more health than the three estimated hits combined and the shot leaves enough resources for the finisher and a ready interrupt. The next decision requires fresh points, costs and readiness. Nothing is queued.
* During an interruptible cast, Taxi checks whether the interrupt will come off cooldown within 1.5 seconds with at least 0.35 seconds left to react. It favors instant actions that leave enough resources. A cheaper earned tier or a short wait may be preferable to a channel. Only a fresh ready observation can offer the interrupt.
* Below 55% health an explicit instant attack that also heals the caster can take priority. Near the end of a fight a quick attack that keeps the interrupt funded can also take priority over a channel lasting at least two seconds. Below half health a ready interrupt favors keeping casts short even in longer fights. The existing self-heal and critical health limits still apply. A character without a recognized recovery ability may need assistance.
* Power, mana, energy, spirit and charge are checked separately. Invalid numeric costs exclude an attack. A missing balance cannot pay a positive cost.
* The companion allows one interrupt attempt per continuous offer. It can respond while waiting for an earlier attack to land. A hit or shared counter alone cannot immediately repeat an unchanged attack on the same target. The duplicate guard expires after 0.84 seconds or a new ability state. Every attempt still needs a confirmed target, button, hover and final read.

### Optional IA link

**IA link** enables a visible, one-way status grid for the Windows companion. It starts off after each UI load. Click the red button to turn it off. Enabling the display alone sends no game input. Keep other UI elements and the pointer off the grid. A failed checksum, ambiguous color or stale sequence cancels the observation. The link uses only the add-on's public observations. It includes short identity tags and position, so treat captures as private. Tags correlate observations within a session and provide no authentication.

While linked, **Target** requests a matching name. It prefers a recently visible NPC. A partial name can select the wrong unit. During defense the button can select a nearby fighting group member's hostile NPC. All casts require fresh, independent checks against the actual selected unit. Target selection itself conveys no credit or permission to attack.

On an instruction such as “Kill leaders of the Goblin War Council”, Taxi keeps moving toward the marker until it finds a candidate. It requires a complete singular role name and both actors inside the same objective circle for a direct match. A differently named boss can qualify for an assist inside the circle through a nearby fighting party member. An unrelated attacker on the road can justify defense. Neither assists nor defensive hits count as named objective hits.

If a selected attacker is close and the player is taking damage, waiting for a ready attack can deadlock. Taxi can now turn in place using a fresh travel direction and measured turn response, or an enabled stationary reading. It needs stable positions and rechecks the actual ability after turning. The panel highlights sustained refusals and records the first reason in the local journal. Repeated damage with no usable action on the same in-range attacker stops the run after eight seconds. A stop releases input. **If combat continues, take control immediately.** A return teleport can fail while fighting.

On build 1185 the native question layout reported loaded on an empty screen. Taxi checks active services such as banking and mail separately. It cannot identify all dialogs or chat focus. Verify a clear scene and stop for any unexpected dialog. The specific outbound question below has its own opt-in reader. The new grid and the older journal are separate. Neither the display nor a past journal can start a journey.

## One-adventure trial on Windows

Use the add-on and companion from the **same package**. Update the complete add-on folder, including `link.lua`, and reload the UI before enabling the link. Companions from before 0.7.8 cannot read this grid. The add-on alone does not move the character. The separate Windows command can send real input. [Gamigo's rules](https://support.gamigo.com/en/support/solutions/articles/201000105505-code-of-conduct-overview) prohibit gameplay automation and the account can be penalized.

For a supervised trial, join one adventure through the game. Either accept the initial travel and check the destination or use the travel option below. Use an unobstructed foreground client, default W forward and A/D turn bindings, a clear walkable area and no chat or unrelated modal window. Keep the cursor and other windows clear of the grid. **Hold F12** or create a file called **STOP** in the preview directory to interrupt. Moving the pointer manually, losing focus or switching characters also stops the run. A brief keystroke can be missed. The red link button turns off the grid. Disabling it cannot cancel an ability already accepted by the game.

### Windows launcher

Use the [command-line quick start](QUICKSTART.md) for ordinary use. Run `python taxi.py ia practice` to simulate an encounter locally or `python taxi.py ia preview` with **IA link** on to read the current objective. Neither sends game input. `python taxi.py ia start` uses the launch checks below and accepts an optional exact `--character Name@Shard` restriction.

On Windows with Python 3.11 or newer and Tk, run `python taxi.py ui` or the original `python scripts/start_adventure.pyw` shortcut. The window opens on **Preview**. Each tab shows a copyable PowerShell command. **Practice** works with the game closed. The launcher checks the add-on files in the Windows Documents folder, including redirected Documents. **Add-on folder** selects a different installed `RiftTaxi` directory. The check compares files on disk. Reload the UI after an update.

1. Join an ordinary adventure in RIFT and accept the initial travel. Leave **IA link** off. Make sure the character is in a clear area.
2. Open **Run one IA**. Select the time limit and game UI scale. Leave **Character** blank to use the active player. Choose **Start one IA**. Return to the intended game window within five seconds.
3. Between five and thirty seconds after starting, click the center of **IA link** once, then release the mouse. The same checks as the command below apply. Leave RIFT in the foreground.

**Hold F12** to stop. Closing the launcher during a run requests a stop and waits for the controller to report release. The launcher never starts another quest by itself. **Run folder** opens the private files for that attempt under `artifacts/ia-runs`. The results distinguish the group's event, the last sampled count, direct player hits and release status. If release is uncertain, check W, A, D and the left mouse button before continuing. Run `python scripts/start_adventure.pyw --check` to verify the installation without displaying the window or starting a trial.

The launcher and everyday CLI own a private pipe to their child process. Losing the launcher or closing that pipe requests cancellation even if a STOP file cannot be written. The separate release worker still owns emergency input release. `python taxi.py ia history` lists recent attempts and `python taxi.py ia last` shows the latest evidence, including whether the controller exited successfully.

### Start on the current character

For advanced direct use without the launcher, leave **IA link** off and run the command below on the game machine. Use a fresh output directory each time. This command enables real input after the launch gesture.

```powershell
python -m rift_taxi.ia --start-current artifacts/ia-run-01 --seconds 300
```

Switch to the intended RIFT window within five seconds. The companion checks that foreground window once. Between five and thirty seconds after launch, click the center of **IA link** and release there. Leave the mouse alone after the click. A link that was already on, another foreground app, a click outside the toggle or a changed actor cancels launch. The companion verifies the current character, actor, link, zone and active adventure twice before handing off to the controller. An optional `--character "Name@Shard"` adds an exact name check.

On a slow Windows start, the companion can wait up to 12 seconds for the independent release worker's first reply. That time counts against the trial. No key is reserved while waiting. Taxi checks the scene, pointer and controls between polls and requires two new updates after the worker is ready. A character change or a quest that finishes during startup cancels admission. The result then shows `admitted: false` with zero actions. The 350 ms freshness limit and 700 ms active release deadline still apply.

Launch from a terminal with `python -m rift_taxi.ia` or use a saved script with a `__main__` guard. Windows reopens the script to start the independent release process. A command piped into `python -` can read the grid, but cannot start the worker. Run any dry check from the same entry point as the trial.

Taxi detects the character from the current game session and reads the active role's book. It does not need a per-character configuration. If the player switches characters, use a new launch after arrival. The driver never transfers control across logins. A linked adventure keeps the learned row available before combat even during a non-kill objective. For those objectives, an unrelated hostile qualifies only while actually attacking the player.

### Travel before the first action

**Resolve the offer promptly.** If a fresh launch stops, check the group and travel question in RIFT immediately. Waiting outside the adventure for a counter reset can lead to removal and a temporary queue block. Once controls are released, either join the group yourself or leave from a safe location. Check for a separate return offer if you already traveled.

Both the one-command launch and a separate `--observe --teleport` require zero from the first readable sample. A later zero cannot override an earlier shared kill, a different player, a changed link or a new group completion during that preview. For read-only details about an adventure already underway use `python taxi.py ia preview`.

For an already accepted trip, use `python taxi.py ia start --fresh --minutes 6` to require a visible zero on the same counted objective through the first gameplay input. A completed journal row, progress on another row or a missing reading for another counted goal also prevents a fresh start. For example, a group at 0/9 and 1/2 is already underway. Later progress during the run is expected. A stage that has already disappeared from the journal cannot be checked.

The 0.7.8 grid reports this check without exposing other quest text. In `ia preview --json`, `otherObjectivesClear` is false if another row rules out a fresh start. Older grids report null and support ordinary previews and runs. Fresh starts, outbound teleport and full-hunt verification require evidence for the other rows.

With a fresh IA and its initial question still open, use `python taxi.py ia start --teleport --minutes 6`. Keep the panel centered and **IA link** off until the usual launch gesture. This enables one real outbound click. Windows needs its English OCR language component. Taxi reads the central question area locally, confirms a supported IA question with **Teleport** and **Ignore**, checks the live character, counter, focus and pixels again, and presses only the recognized positive label. Ambiguous or changed text stops the launch. The clock includes recognition and loading.

RIFT can enlarge **Teleport** when the pointer arrives. Leave the pointer still. After moving it, Taxi waits for two distinct updates and checks the original question and **Ignore**. For an enlarged label it reads the whole question again, limiting the button scan to the space the enlarged text can occupy. It keeps the original point only if it lies inside both readings. The clock and zero-credit checks continue throughout. In `travel/result.json`, `hoverVerified` records use of this extra check. Check `clicked` and `arrived` separately for the outcome.

The current reader recognizes the whole announcement “Your Adventure in Iron Pine Peak awaits!” and similarly formatted English place names. It also accepts a single named shard, as in “Your Adventure in Iron Pine Peak on Wolfsbane awaits!” A line break before the shard is fine. A different shard on hover cancels travel. It reads the white title and gold buttons separately. The button labels by themselves also occur on “Return to Sanctum?” and cannot authorize travel. Taxi never presses **Ignore** or answers a return prompt. A failed recognition leaves the decision to the operator.

After releasing the mouse, Taxi waits up to 30 seconds within the original limit for relocation and two advancing stable samples. If the group advances during loading, Taxi can still confirm the destination. It records the first disqualifying sample in `lostZero` and the stable arrival pair in `prior` and `landing`. An arrival with `lostZero` ends the attempt without field controls, even if a later sample reads zero again.

Movement requires the original character, actor, link, quest and counted objective at zero, a new foreground check and a separate release worker. The motion controller still stops on a zone change. Joining, later offers, leaving the group and return travel remain separate. If travel fails, check RIFT promptly. Open **Instant Adventure** with the period key and look for **Teleport**. Recheck the group and objective before proceeding.

For a two-command launch add `--teleport` to **both** commands below. The preview alone sends no input. It writes `departure.json` instead of a movement admission. The travel receipt in `travel/` is separate from the destination's `admission.json` and `trial/` files. A travel click alone never counts as a gameplay contribution. After a stop, `ia last` distinguishes no attempted click, uncertain release, unconfirmed arrival and a confirmed transfer before admission failed. A stopped transfer cannot be resumed with a new clock.

### Stationary facing

Enable **IA link**, leave the player still and use `python taxi.py ia preview --facing` for a read-only check. With an eligible selected target, the report includes the angular separation in degrees. The bearing starts at +Z and increases toward −X. The optional Windows reader opens the pinned client read-only for the local player's position and ability orientation. It supports the exact tested 1185 executable. The default uses the visible grid alone.

For an explicitly armed launch, add `--facing` to `ia start` or the direct `--trial` command. A separate preview never enables this for a run. For example, `python taxi.py ia start --teleport --sight --facing --minutes 6` checks the reader before travel and opens a new one at the destination. The [Winterguard Legions attempt](#winterguard-legions-25-december-utc) stopped at the origin.

Taxi requires the same actor, a position within 1/64 unit of the grid, a sample at most 50 ms old and agreement within half a degree between two orientation matrices in the same component. Missing or inconsistent data stops the attempt. Taxi samples with controls released, avoids forward settling and remeasures a stationary turn before the next action. It can face a ready enemy without a forward probe. A walking leg still needs real position changes. The reading does not establish camera direction, independently verified body yaw or a clear shot.

After an in-place A/D turn Taxi waits at least 140 ms from key release. Two new positions must agree within 0.06 units at least 75 ms apart. Taxi checks movement, identity and time limits throughout the wait. It stops if the motion has not settled within 600 ms. It then needs a fresh pair of orientation readings before acting. The private log records the actual turn edges, each wait and any rejected self sample. Decision revision 3 replays the same checks and retains the earlier timing rules for old recordings.

### Local line of sight

**RIFT does not confirm enemy visibility in the grid.** The add-on's documented `blocked` reading covers group members. `--sight` estimates what lies between the observed player and a selected enemy, identified interaction or exact placement site. Facing, ability readiness, observed damage and quest credit remain separate. The JSON field `lineOfSight` stays null.

| Task | Command |
| --- | --- |
| Practice from zero with a built-in fictional map and simulated orientation | `python taxi.py ia practice --scenario snow-furies --sight --facing` |
| Review ordinary attacks in an earlier trial, including a stopped one | `python taxi.py ia last --sight` or `python taxi.py ia last --folder PATH --sight --json` |
| Preview the current selection with the link on and no input | `python taxi.py ia preview --sight --facing` |

An explicitly armed `ia start` or direct `--trial` also accepts `--sight`. Add `--facing` for the separate stationary reader. Both live options require the supported build 1185. With `--teleport`, Taxi checks the installation before accepting the offer and loads the arrival neighborhood after travel. Missing or altered files stop an explicit map request. A valid pack can still have an unmapped destination. The default controller and ordinary targeting remain available there.

* **Open** means the sampled segments missed the modeled terrain and surfaces. **Blocked** means obstacles intersected the full sample set. The reported distance is the first obstruction on the center line. **Uncertain** includes partial cover, approximate bounds and conflicting terrain splits. **Unknown** includes missing terrain, mismatched floors and missing targets.
* Taxi can look for another angle before the first shot. An exposed edge can hide the chest behind a hanging obstacle. A low fence can leave too little room to aim over it. Both cases can favor moving before combat. Neither counts as a definite block or delays an emergency interrupt. Taxi rechecks the actual recipient through hover.
* The path to usable range has its own body clearance check. On a bend, search and steering agree that any point within 0.35 horizontal units is already reached. If a small stopping offset hides the next segment, Taxi searches from the measured location. A selected enemy with a ready attack can prompt a stationary correction down to 0.8 horizontal units with a fresh `--facing` sample.
* With sight and facing, a selected interaction target can justify a straight exit from a shallow portal ramp. Taxi waits for two stable readings and turns on the pad first. The first four units use a local check of the floor, body and head clearance. At a flat seam, a low trailing edge may clear behind the player. The rest of the route must pass the ordinary terrain test. A marker alone cannot use this exception.
* Search runs in short steps with controls released. Travel toward a firing or interaction position has a 60-unit, 24-second limit. In combat the limit is four units and five seconds with no continuous forward hold. The existing movement, identity, health, target, release and trial limits still apply. Geometry never issues a click, verifies an item or supplies a missing ability.
* `ia last --sight` checks the stored geometry at the original damage buttons. A rise in the player's hit counter on the same selection within two seconds is a timing observation. Another cast or ongoing effect can contribute. The review discloses intervening casts and incomplete observations. It leaves the result unchanged. Verification of a sight-enabled completion separately replays the decisions with the same pinned map.

The private layer covers 199 surveyed tiles from build 1182. It uses two-unit height cells and posed obstacle faces. Some objects have only approximate bounds. Changed scenery, instances, overpasses, moving obstacles and server collision can differ. The map stays under `~/.rift-taxi/sight-v1` and is excluded from packages. See the [local builder and field check](../scripts/ia_field/README.md#private-sight-layer).

### Preview before starting

For a separate read-only check, enable the link first. The first command reads the foreground RIFT client and creates a new local directory. The second command enables real input. Run it from a launcher that keeps RIFT in the foreground, only after checking the scene, quest and character. The preview expires after 90 seconds and can be consumed only once. `--current-character` requires the exact actor observed during the preview.

```powershell
python -m rift_taxi.ia --observe artifacts/ia-preview
python -m rift_taxi.ia --trial artifacts/ia-preview --current-character --seconds 300
```

For an explicit process, add `--pid 12345` or `--pin path/to/desktop.json` to observation or one-command startup. For a nondefault game UI scale, add `--ui-scale` with the scale ratio to the same command. To require an exact name in a two-step trial, replace `--current-character` with `--character "Name@Shard"`.

The trial binds one process, window, add-on session, actor, zone and IA. It stops on the matching completion event, adventure loss, death, stale observations, a safety limit or the wall clock limit of at most 600 seconds. It never queues or chains adventures. Review group departure and return in RIFT. The private preview contains an admission record. Its `trial` directory contains observation and action events, the independent release ledger and a summary. Keep raw files out of Git. Click counts measure attempts. Review the game's confirmed quest event, objective counters and attributed damage separately.

**Start at rest.** During startup and between moves, displacement of more than 0.45 units from the last stationary position stops the run. The check includes vertical changes and accumulates slow drift from the same reference point. A targeting or combat click cannot reset that reference. After an unexpected movement stop, check for autorun, follow, click-to-move or a forced displacement in the game. Taxi cannot identify the cause or cancel motion from other sources. Monitoring ends when the controller exits.

* **Movement** holds W on eligible open approaches and steers with A or D during travel. It estimates travel direction and steering response from X/Z displacement. With `--facing`, a stationary turn can also establish which way the turn keys rotate the character. The controller adds up the measured segments through bends and checks for two settled positions after releasing movement. A sharp reversal, difficult terrain or close maneuver can still call for a stationary turn or short probe. Unsafe grades, continued drift, unreliable steering, repeated obstructions and excessive displacement stop the trial. With `--sight`, Taxi can brake when measured travel drifts toward cover, even if it originally saw a clear path. It retains a usable straight bearing after braking so it can turn without another forward probe.
* **Hunt markers** give a search direction. With `--sight`, outside a known-height search circle, a measured heading toward a nearby mapped face and a clear three-unit alternative allow one short turn before contact. This uses the existing recovery budget. Approximate bounds and missing cells cannot trigger that turn. A marker never establishes a firing position or a safe crossing.
* **Obstacle recovery** can use two nearby stalls on the same approach to keep moving along a fence. On a moderate slope, a confirmed stall and measured turn response can justify a short step across the approach. Check the ground again before resuming a run. A change of target, objective or readiness clears that history. Each lateral search is limited to eight units and eight seconds. Three stalled probes in succession stop the trial. Taxi allows up to five recoveries on an unresolved stage and fifteen across the whole trial. A new allowance requires a recent local attempt and journal progress, plus a matching hit for combat. Changing targets alone does nothing. Travel and time limits stay cumulative.
* **Combat** uses eligible, learned slots and waits for matching button hover, objective and target evidence. If a redrawn Target, Interact, Recover or Quest button reports no hover, Taxi can move the pointer off and back once. This does not press Stop or extend the one-second deadline. A cooldown in range no longer prompts an approach. After an unanswered cast, Taxi checks facing, then can try a short reposition for cover. Late hits cancel the correction. Four failed attempts stop the trial.
* **Recovery** uses the separate Recover control only for an unambiguous instant self-heal with a recognized English description and the current caster as the observed recipient. Below 55% health, Taxi can try at most twice, at least four seconds apart. It rechecks the role, resources and cooldown. If a heal fails, a valid defensive attack can still be used in combat at 35% health or above. A player without a qualifying spell rests between fights until at least 80% health. Below 35%, attacks and movement pause. Death ends the run. The driver cannot choose a resurrection option.
* **Escorts** can follow a living friendly NPC named in an explicit Escort or Follow objective. The game must supply a unit specifier that resolves to that NPC and passes the owner check. The guide is a moving destination only. Once acquired, a lost guide takes precedence over the static end marker and Taxi waits for a new observation. Nearby fights can temporarily take priority. Progress for both the guide and player within eight units of each other can keep a long escort active within the trial limits.
* **Travel** recognizes explicit directions such as “Travel to” and follows a nearby journal marker. Fixed destinations must be reachable within the trial's limits of 210 horizontal units and 24 elevation units from the starting scene, with at most 320 measured horizontal units of travel.
* **Large areas** can have a center outside that radius and a nearby boundary. For a kill, defense or named interaction, Taxi can aim just inside a well-defined area and cease the approach on entry. It uses the original start and the same travel and height limits. The center must have a reported elevation and the radius cannot be saturated. This never substitutes for a travel destination, guide, placement or proof of walkable ground.
* **Uphill hunts** can begin just outside the search circle while its center is over 24 units higher. If the center is within 210 horizontal units and the targeting control is available for a kill or defense, Taxi can search the near side. The fixed stopping distance allows at most 40 units of progress toward the center from the starting point. The planned stop must be at least eight units inside the circle. The search ends on a measured elevation change of 18 units or an earlier limit. A new target requires its own checks.
* **Mapped hunt entry** uses `--sight --facing` together when a high kill or defense marker would otherwise be unreachable. Taxi checks for a clear lane to a point ten units inside the circle, trying nearby angles if the radial route is blocked. It needs matching terrain for the whole lane within 18 vertical units of the original landing. It steers while running and checks the actual descent and braking room before continuing down a steeper slope. Missing coverage, an obstruction or a new target can interrupt the run.
* **Target searches** recognize “Track and kill” in 0.7.9. Ordinary tracking and instructions that require tools stay separate. Shared kill counts cannot refresh three unsuccessful selections at an unchanged hunt marker. A new candidate or movement can reopen selection. If no new opportunity appears for 30 seconds after the third failed stationary search on an incomplete counted hunt, Taxi stops.
* **Placement** can show a **Quest** button if the objective matches both the name and the effect of a newly granted spell. Taxi needs observations of the same player, role and zone before and during the adventure. Only an out-of-combat, untargeted, resource-free use within three units of a point marker with known elevation qualifies. The add-on records an attempt when the button is clicked. It waits for the objective count to rise and excludes previously attempted sites before ranking remaining eligible points. The driver independently checks progress and site separation.
* **Interactions** include named pickups, containers, deliveries, eligible loot, repairs and rescues. A named selection, fresh evidence and the correct button must agree before input. A marker by itself cannot confirm an object or grant credit.
* **Input release** uses a separate process with a per-session mutex and a 700 ms lease. Each key or left button has its own reservation. A running turn must have a second reservation covering both W and exactly one steering key. Steering releases first. A refused or unobserved release retains emergency coverage. No clicks occur while moving. Taxi leaves the game's autorun toggle alone because it cannot observe or independently clear it.

### Fetching, looting and using quest tools

Use `python taxi.py ia practice --scenario supplies` for a local rehearsal. The controller receives simulated observations and chooses every movement and action. To exercise the real Lua add-on, the installed-wheel test in `tests/check_live_addon.py` also runs the supply course through a simulated client. It checks five callings, including a variant where selection clears after a kill. The [working prompt](IA_PROMPT.md) lists the development goals.

| Journal instruction | Evidence before acting |
| --- | --- |
| Collect, gather, harvest, retrieve or open | Exact named unit or container, including a direct plural. A prop without health fields must be fully visible, neutral and within a precise 3D objective marker. |
| Decorate a named object | Keep the full name. “Unadorned Yule Trees” can match “Unadorned Yule Tree” only with an eligible unit or precisely marked prop. A required implement needs a matching new grant. |
| Loot an item from a named creature | Eligible living hostile source for combat. Only a corpse explicitly assigned to the character can receive the loot attempt. An automatic journal update can advance the task without a click. |
| Kill, collect and deliver in one instruction | After each drop, check the actual quantity in the quest bag. Once stocked, ignore remaining sources and approach the exact friendly recipient even if the journal still reads 0/1. |
| Bring, deliver, give or return | Check every required quantity from one quest bag sample. Each item in a mixed delivery needs an explicit count. Choose the first missing supply, including a single matching open collection objective listed after the hand-in. Select the exact friendly recipient only once stocked. |
| Destroy a structure | Use learned attacks on an eligible target. A matching friendly device or verified prop calls for interaction. An explicit tool instruction rules out ordinary attacks. |
| Fetch a tool and use it | Follow an explicit pickup or one matching source objective. Wait for the new grant after collection. Require a unique, resource-free ability with matching name, effect, current target, eligibility and range. Recheck the Quest button at three units or closer. |
| Deliver Wassail to thaw out Frozen Guards | Look for a newly granted targeted ability whose effect thaws a Frozen Guard. Verify a living friendly guard, the actual ability target, cost, readiness and range. A count of eight refers to guards. A full bag alone cannot authorize a cast. |
| Assemble the Boxes of Decorations | Preserve the contents phrase when looking for a Box of Decorations. A healthless prop needs an exact name and a tight marker with elevation. An explicit tool requirement still needs its own grant. |

The last two instructions were observed in game. Their target names, tool details and responses are simulated. Taxi waits when it cannot verify the required tool or unit. After a counted use it schedules the next unit scan within the usual one-second wait, as soon as the counter changes or the wait ends.

An IA may grant a tool before the portal opens. Version 0.7.10 can recheck one previously matched targeted grant across a single zone change within 30 seconds. The same player, role, link, objective, total and zero count must remain. The destination must independently supply the same ability ID, name and effect. A missing or changed grant revokes the match. The character's private change log can retain a single temporary ability name and short description for diagnosis. A candidate in this log never enables a button.

If several independent kills are open, the same unit scan can identify another available target. Taxi uses that objective's journal key, marker and count. It verifies the actual selection before combat and leaves compound, escort and mixed objectives in their original order. A nearby unit does not prove credit.

An item already in the quest bag can prevent a second hunt or pickup while the ability is pending. Casting still requires the matching grant. For example, after a guard drops a powder keg, Taxi waits for its effect on the named gate. Another nearby guard cannot replace that check.

The installed-package check covers twelve variants for each of five callings. They include retained or cleared selections, props, delivery listed first, mixed supplies, fetching a tool and two open enemies with only the second initially available. Four variants combine hunting with a delivery or tool use under a single journal entry, each tested with manual and automatic loot. Eight separate checks withhold inventory information, items, loot rights, grants or the completion event. None may produce a completed run.

These decisions use the English journal. A released click records an attempt. The add-on suppresses repeated interaction with that unit for the same objective. A new stage or a second matching unit can still be handled. A missing quest bag, insufficient items, unavailable loot rights or missing targeted grant produces a specific wait reason. The controller stops after 30 seconds without a usable interaction, subject to the overall trial bounds.

The inventory read uses [RIFT's quest bag](https://support.gamigo.com/en/support/solutions/articles/201000105467-can-t-locate-items-in-inventory). The test doubles follow the published PTS references for the [quest slot](https://www.seebs.net/rift/pts/utility_item_slot_quest.html), [item list](https://www.seebs.net/rift/pts/inspect_item_list.html), [item detail](https://www.seebs.net/rift/pts/inspect_item_detail.html) and [unit loot owner](https://www.seebs.net/rift/pts/inspect_unit_detail.html). Live exposure of each object and effect still needs verification. Taxi cannot operate scenery absent from the unit list and selection, spend inventory items, choose a ground cursor, confirm a trade or select an arbitrary dialogue response.

### Rehearsing journal objectives

Run `python taxi.py ia practice --scenario drill`, substituting `probe`, `defense`, `council`, `winterguard`, `gustriders` or `snow-furies` for the other exercises. Add `--style melee` to compare reach. The offline package checks feed the recorded English instructions to the add-on, then pass the resulting color grid to the local controller. Spells, eligible units, timing and credit are simulated. Try `python taxi.py ia practice --scenario snow-furies --style ranged --facing` for the simulated stationary reader, then omit `--facing` to compare. Neither exercise accesses RIFT.

| Adventure | What the offline check requires |
| --- | --- |
| Drilling for Gems | Place one drill at an eligible site. Wait for an exact gem within three units of that point in 3D. Collect it and wait for the counter to change before placing another drill. Repeat to 8/8. |
| Gnar Gems | Verify that the newly granted Gnar Probe uproots the selected Gorging Monarch. Hunt the named sources and loot ten individually assigned drops. Ignore unowned corpses. |
| Planar Defense | Recognize “Close an Earth Rift in Freemarch” as a combat event. Test a nearby ally and an approach from outside the area using its recorded radius and distance. Assist against verified threats, count defensive hits separately and wait for the completion event. |
| Goblin War Council | Respond to a caster approaching from behind while no spell is usable. Resume travel at 0/2 and defeat two simulated leaders. The encounter models a facing requirement and two example names. The actual leaders were never seen during the trial. |
| Winterguard Assassins | Follow a high area marker, get around a corner, then find and defeat eight enemies. |
| Rimetaloned Gustriders | Defend against a wildcat at 1/6, resume the hunt, round cover on the way to the third patrol and finish six regular enemies plus the empowered target. Only the final quest event ends the exercise successfully. |
| Snow Furies | Start at 0/8. Handle a shorter effective spell range, a sloped obstruction, patrol motion and eight targets. The optional stationary orientation comes from the model. |

The saved drill marker was about 40 units above the player, outside the current approach limit. The test with that height stops. The saved journal did not establish that the game exposes a suitable grant, a selectable gem or a specific number of defensive waves. The successful rehearsals use reachable sites and modeled responses. Missing pickups, an incompatible probe effect and an idle ally cannot produce a completed run.

### Checking continuous movement

Run `python taxi.py ia practice --scenario movement` without RIFT. The local driver follows a synthetic guide at 10 Hz. It exercises key overlap and the release state in memory. The [3D viewer](../scripts/motion_preview/README.md) uses original scenery and a procedural running gait. Practice does not establish physical movement, quest credit or safety in a new scene.

The initial forward hold lasts at most 200 ms. On an open leg with more than four units to both the stopping point and the travel limits, a fresh stationary update with the same destination can extend that initial wait to 260 ms **from the original key press**. Each fresh, eligible displacement can then authorize up to 200 ms more. The driver checks foreground, user takeover, the deadline and expected key state throughout. Neither a frozen grid nor an advancing clock alone can sustain movement. Changes to the character, zone or adventure still stop the run.

Use `python taxi.py ia last --verify` to cross-check a successful uninterrupted trial. The audit matches each held interval, renewal, running turn and release with the local decision and independent ledger. A superseded steering reservation without a press contributes no action. Older short-step trials still report their original holds and zero running turns. These checks measure key time and consistency of the recorded positions. They cannot establish the game's body animation or determine the final blow.

### Obstructions and facing

On a stable approach to a selected objective, named interaction or tool site, Taxi can recognize a stall during an existing forward hold. It checks for earlier closing progress, a fresh stationary sample and settled positions after release. A final delayed translation cancels that inference. The controller can turn away and try a short lateral approach. A new goal, hit, readiness change or transition into combat cancels that offset. The measured path, grade, recovery count and time limits still apply.

A character sliding along a face can still be moving quickly. In pursuit of a selected enemy outside attack range, Taxi compares two adjacent steps with the previous free speed and measured turn response. The target must stay put through the turn and both steps. If the speed loss and side motion agree, Taxi releases forward, waits for settling and attempts a lateral turn. A projected exit angle can never calibrate the turn rate. The detour still has at most eight seconds and eight units of travel. Two unreliable turn measurements still stop the approach.

During a ranged retry on a slope, Taxi keeps the position changes immediately after releasing W. Two consistent downhill deflections can justify turning along the edge within the existing recovery budget. A small patrol shift can retain the same exit point. A different target or abrupt jump discards it. A deflection cannot reverse a measured turn-key direction.

With stationary readings enabled, Taxi waits for a new heading after forward movement settles. It checks clearance with a short step after a recovery turn. Otherwise the direct bearing can point straight back into the obstacle. If a step succeeds and the flank then stalls at a corner, Taxi can change the angle within the same time and distance limits.

Before a ready attack, a recent measured direction can justify turning in place. If a nearby attacker is behind the player and a cast goes unanswered, Taxi can correct the angle without walking a circle around the attacker. For an unchanged ranged objective, two unanswered casts can justify a diagonal approach. Each retry has a separate closing allowance of at most eight units or a third of learned range, whichever is smaller. An uphill approach can keep its forward bearing. The fourth unanswered attempt stops the trial. A turn or a movement estimate cannot authorize a cast.

The 0.6.6 link checks both client and serialized positions for actions with a three-unit limit. If rounding changes which side of maximum attack range a selected unit appears to be on, the grid can convey the precise comparison while no attack is ready. This can prevent a false cooldown wait or a needless approach. The previous reader rejects the two new range observations, so keep both components together.

The 0.7.6 link can report an explicit range refusal from a learned ranged attack with no minimum distance. This is a no-click observation. Two consecutive refusals from the same healthy, unchanged hunt outside combat can permit a short approach in the outer 40 percent of learned reach. The player can follow gradual patrol motion during that hold. A jump, hit, ordinary wait or ready action ends the correction. The allowance is eight seconds and at most eight units or one third of learned range, whichever distance is smaller. An ordinary zero-action sample cannot start it.

For a local development check, the [IA field rehearsal](../scripts/ia_field/README.md) pairs the shipped Lua and Python code with numerical terrain. Its full scenario map stays in the simulator. An armed controller with `--sight` can use the installed local scene. The review distinguishes movement, blocked actions, quest effects, defensive attacks and the matching end event.

### Steep approaches and creature groups

With both `--sight` and `--facing`, a hunt marker can guide a search before an enemy is visible. A solid obstruction between the landing and the near side of the search area can prompt a single bend. Taxi checks both segments and steers through the bend while holding forward. An unknown cell cannot justify a detour. An enemy, damage, loss of ground agreement or a change of task can end the hold.

Inside a high hunt area, a descending floor can put the center above the grade limit. Taxi can still survey the unfinished part of the original approach. The same radial stop and height budget apply. On short downhill steps a surface directly underfoot may support the player. Taxi checks only the part crossed by the body, keeping the full surface for shots. A stopped marker approach checks for a wall before pressing forward again.

On an open kill or defense objective, Taxi can try a short traverse after two uphill measurements on similar bearings. The first can come from a running approach that encounters an incline. It requires a valid area containing the player, room to move sideways and enough remaining travel budget. A changed marker, nearby unit, combat or a new objective ends the detour. There are at most two traverses in a run. Unsettled movement, unsafe grades, falls and unexpected displacement still stop the trial.

When an IA requests a two-word family followed by “Creatures”, Taxi waits for an actual visible hostile with those two words and a single noun. Both actors must be inside the same objective circle. The target button uses the observed exact name. A new scan rechecks the candidate between batches, and selecting a same-name unit cannot transfer the previous one's eligibility. This rule can miss enemies with unrelated names. It cannot tell whether a particular mob will award credit.

### Dousing objectives

In 0.6.4 Taxi recognizes instructions to douse fires using nearby water barrels. It searches only for an exact, eligible unit and requires an in-range selection and confirmed hover to interact. A bonfire, hostile hunter or generic location cannot trigger that interaction. If RIFT represents barrels as scenery only, the driver cannot use them. After 30 seconds with no input while seeking an interaction, the search stops even when group counts keep rising. A full counter still waits for the quest event. An unrecognized task outside combat prevents admission.

## Evidence

Run `python taxi.py ia last --verify` to cross-check an uninterrupted completion against the admission, frame log and independent release ledger. Add a run ID or `--folder` to select a different attempt. Verification reads local files and uses the decision policy without opening RIFT or sending inputs. It checks the character and quest, advancing clocks, command eligibility, original proposals, released controls, observed hits and the matching in-run event. A managed launch also needs a successful child exit. Missing evidence or a decision incompatible with the installed policy can prevent verification. Local files cannot authenticate themselves or exclude help from another player. A run with travel must also show a separate one-click release ledger, the same client and quest, relocation, two stable arrival frames at zero and one shared deadline. A facing-enabled run requires the saved measurements in decision order. The verifier does not reconstruct the dialog image.

The original report and the offline check are separate. With `--json`, look under `verification`. A true `allKillStepsMatched` requires zero at preview and first sample plus a match at every step of each observed kill counter. The check never rewrites the files.

For a single counted interaction objective, `ia last --verify` also shows **Use steps**. Each match requires one released use on a distinct eligible target, an empty selection and a single increment within four seconds on the add-on clock. The bound quest event can close the last pending step. A skipped count, repeated recipient or two attempts for one step cannot supply a match. The JSON fields are `interactionStepsMatched`, `interactionStepTotal` and `allInteractionStepsMatched`. Full coverage requires a fresh start and an unbroken objective. Even 8/8 shows a sequence of actions and shared progress. RIFT may grant credit from other players.

For a counted hunt, `python taxi.py ia last --verify-hunt` requires `allKillStepsMatched` to be true. It returns 1 for an otherwise consistent replay with incomplete or unavailable coverage and 2 when the replay fails. The original `--verify` still permits partial coverage. Both options check recorded travel, recoveries and missed casts when those totals are present. Neither can exclude group help.

For successive counted hunts in one quest, `killStageCounts` keeps each fully matched line separate. For example, `[6, 1]` means six distinct enemies followed by one more on a new objective. Each line must start at zero. The next open line can replace a full counter, so a switch can close one remaining step only with a fresh hit and an empty target. Returning to an old line, selecting a new unit immediately, reusing a recipient, losing a count or switching to a different kind of task prevents this result. A matching quest event is still required. This check covers only objectives the grid actually displayed.

For a single counted kill objective, `killStepsWithHits` measures advances preceded by a released attack, a matching direct hit and the target clearing or reaching zero health. Each step needs a different eligible NPC. The counter must advance by exactly one. An in-run completion can supply the last increment when only one remained. The hit must be within four seconds of the cast and the counter within four seconds of the hit. A reset makes the measurement unknown. Mixed objectives and earlier receipts omit it.

Zero or unknown coverage for a measured kill objective returns exit code 1 even when the game confirms the group event. Partial coverage can confirm participation. To evaluate a full run, check for a zero starting count, all steps with hits, the matching quest event, confirmed input release and no manual help. Shared counters cannot identify who dealt the final blow.

The add-on counts confirmed adventures from a matching `Event.Quest.Complete` for the current player, shard and zone. A journal counter, disappearance, temporary loss of observations or simulated result alone cannot produce a confirmed finish. The last sampled counter can lag the event. Taxi preserves that value. Personal turn-ins only count for the current guided quest and have a separate session log. A missed event leaves the completion unconfirmed.

In `trial/result.json`, `completed` records the matching group quest event. A group event with zero controller actions leaves the command unsuccessful. The `observations` section reports the first and last sampled objective counts, distinct selected objective NPCs and the changes in the player's hit counters during this run. The first and last counters may describe different stages. Earlier hits and the next quest are excluded. A reset, saturated counter, inconsistent delta or insufficient samples leave the hit values unknown. A successful group event can have zero player hits. The heal, cast, interaction and placement counters are attempts. Check the actual game journal for effects.

After a movement feedback stop, Taxi can check for a late group event only once the worker has closed and every input has been released. That read-only window ends at the earlier of the original deadline or 350 milliseconds after the last active sample. `lateQuestEvent` records a fresh matching event separately. The stopped run retains its reason, `completed: false` and nonzero exit code. User cancellation, a lost window, a stale grid or an uncertain release prevents the check.

Journal format 2 records outgoing damage on an eligible selected NPC separately from the subset with an exact learned ability ID. Starting with add-on 0.4.0, `objectiveHits` and `objectiveDamage` count the subset against NPCs matching an explicit kill instruction. Hits attributed to defense or assists only enter the general totals and, where applicable, the learned ability totals. A final hit can still count for 0.4 seconds after the last observation of that NPC if the target cleared and the same objective remains active. Pet and group damage, target switches and late events can leave gaps. Direct damage is evidence of participation only.

RIFT saves the last observed book and journal, the latest 192 changes and up to 128 IA confirmations in the character's own `RiftTaxi.lua` on UI reload or logout. Keep those files private. After a reload, the panel starts a new session and displays prior confirmations only for the matching character. Saved data never determines the active character or supplies live quest credit. Gameplay automation can put a live account at risk under [gamigo's code of conduct](https://support.gamigo.com/en/support/solutions/articles/201000105505-code-of-conduct-overview).

### Completion evidence for later development

Save an [offline map and timeline](IA_DEVELOPMENT_HISTORY.md#review-positions-offline) with `python -B taxi.py ia research --report NEW.html`. Treat it as a private copy of the recorded observations.

Use [IA development history](IA_DEVELOPMENT_HISTORY.md) to index saved events, passive observations, stage locations and finished launcher receipts offline. After importing a saved journal, use `--survey ID` for the search record or `--stage ID` for locations. An observer position alone cannot locate a target. `python -B taxi.py ia research --sync` reads settled local sessions. Add an existing saved journal with `--journal`. Include failed approaches and transfer stops when comparing changes. An event records the link epoch or an explicit link-off state when known.

Starting with 0.7.12, an IA confirmation can retain the first and last observed objective slot, instruction, actual counter, player position, marker and selected combat target position with its role. The separate finish position comes from the player at the event. A disappearing target or an objective already removed from the journal can leave the last useful observation earlier than the event. Keep unknown heights unknown. A marker records an area and can move. An attacker's position cannot identify an interaction. An observation alone gives no route or personal credit.

These fields reuse the normal change records without another scan or frame subscription. The [completion event](https://www.seebs.net/rift/pts/event_quest_complete.html) is settled before the optional [server time](https://www.seebs.net/rift/pts/inspect_time_server.html) is read in Unix seconds. The frame clock still measures the observed interval. Time spent waiting for a transfer can be present and joining partway through can shorten the interval. Older entries may have only the frame times and totals. The buffer previously held 32 IA confirmations. Personal turn-ins retain their separate 32-entry limit.

Version 0.7.24 introduced [optional XP readings](IA_DEVELOPMENT_HISTORY.md#xp-readings-around-an-ia-quest) to the same IA entries. [Inspect.Experience](https://www.seebs.net/rift/pts/inspect_experience.html) provides the player bar. [Accumulated experience updates](https://www.seebs.net/rift/pts/event_experience_accumulated.html) flag a change, coalesced into at most one additional read per second on the existing sample loop. The add-on also reads at the first recorded frame of a quest, its matching finish and once shortly afterward if still valid. Rapid quest changes can add boundary reads. Without an active IA or pending follow-up the frame loop never queries the bar. It reuses [the quest detail](https://www.seebs.net/rift/pts/inspect_quest_detail.html) for the listed reward. No additional unit or quest scan runs.

The 0.7.25 offline candidate also handles [Save.Begin](https://www.seebs.net/rift/pts/event_addon_savedvariables_save_begin.html) for RiftTaxi only. Outside IA it checks the [player identity, zone, level and mentoring state](https://www.seebs.net/rift/pts/inspect_unit_detail.html) before and after one optional experience read. A [server timestamp](https://www.seebs.net/rift/pts/inspect_time_server.html) binds this reading to the save. The callback does no new quest lookup or search for nearby units. A missing or stale observation supplies no endpoint. Check the [save interval](IA_DEVELOPMENT_HISTORY.md#read-the-xp-bar-from-the-two-saves) separately from individual completions.

This works independently of the panel, link and survey. Missing APIs leave gaps. A listed reward, level-scaled character, XP gain or group event alone cannot establish individual credit. Confirm the end of a longer sequence independently. Keep recorded positions and earnings private.

## Live trial records

### Live verification on 23 December 2026

The initial add-on in [0459e39](https://github.com/360madden/Rift_Taxi/commit/0459e3958caec7cdf218fcbafd8ec8b50cdeb65c) completed one supervised ordinary Instant Adventure on a rogue. RIFT scaled the player from 33 to 56. The operator used the client for movement and selection and individually activated Taxi's learned Swift Shot, Hasted Shot, Head Shot and Strafe buttons. The solo player died once during an interruption and recovered with Soul Walk. The tenth Leatherback triggered the in-game completion message, XP, currency and a matching `Event.Quest.Complete` for **Footfalls**. The final journal sample was 9/10. **After Images** appeared at 0/12. The operator declined travel, left the group and returned at full health and level 33.

The original journal captured only five identified hits for 38,331 damage. It missed opening hits on neutral creatures, channel ticks and some finishes. The subsequent targeting, damage and persistence corrections have replay coverage. The live result establishes assisted completion for one encounter. Autonomous travel, other callings and other encounter types still need separate live verification.

Later that session, 0.3.1 cycled the four watched personal quests on the same character. **Immolation Avenged** showed Kill Bile and the learned action bar. Both introductions displayed their dialogue objectives with the attack row hidden. **Singed Hives** showed the outstanding delivery with its marker. All four observations had identical player coordinates and zero damage. Auto returned to idle. There was no personal quest turn-in. Before the selector was added, a click on the game's tracker passed through to the ground and moved the character a short distance within Sanctum Watch. Version 0.3.2 loaded there with the full calling and level visible below the selector.

Version 0.4.0 loaded on that rogue. Its order was **1 Swift Shot, 2 Hasted Shot, 3 Strafe, 4 Head Shot**, plus **Deaden** below the row. Slots 3 and 4 exchanged positions since the trial. Use the displayed labels on each character. Switching to Group Finder hid the attack and interrupt buttons and prompted dialogue. This was an idle interface check. No interrupt or second adventure was attempted.

The packaged policy also replayed both captured ability books, all four personal objectives and 38 IA journal changes offline. Its name matcher accepted 17 Leatherback observations and excluded one unrelated Rotfed Ripjaw. The other 20 records had no target name. Multiple observations can describe the same creature. Replaying the event preserved the final 9/10 sample and the next quest at 0/12.

### Dustwind Howlers, 23 December UTC

The next supervised ordinary IA on build 1185 used the 0.5.1 add-on and the Windows companion. One rogue scaled from 33 to 50. The group completed **Gnar Gems** while the character was still in Sanctum, with zero recorded hits. The operator accepted the initial travel to Dustwind Hills for **Dustwind Howlers**. The first active observation there was 3/8. The companion selected three distinct Enthralled Howlers, walked and turned, then used the learned Swift Shot, Hasted Shot and Strafe controls. The journal confirmed the group completion at a last sampled 7/8 with **20 objective hits and 21,006 damage**. Three hits for 5,180 damage also matched a learned ability ID. This is direct participation. The journal cannot identify who secured the final kill.

Three separately admitted segments were needed. A steep uphill step ended the first. A missing hover on a redrawn Target button ended the second. The third used the tested pointer recovery twice, then stopped on a displacement check during cooldown. The completion event arrived about 0.09 seconds after the final recorded sample. The result of each segment remains stopped. The 279 recorded samples span 28.55 seconds of active trials. All 32 inputs had matching releases. Twenty W presses totaled 5.59 seconds, about 19.6% of active time. The observed X/Z path totaled 36.62 units. A and D each turned once, with no simultaneous forward input.

The driver sent no further input. **Drilling for Gems** appeared automatically. Movement, combat and party progress continued with the driver closed and are excluded from Taxi's results. The operator left the group, took the return teleport and reloaded at Sanctum Watch. The same character was at full health, level 33, with no active IA and the link off. The corrected cooldown, terrain and settling behavior has been tested offline. This encounter still needs a continuous live run to verify autonomous completion.

### Back to the Ashes, 24 December UTC

The ordinary IA started at 0/5 in Cape Jule. RIFT scaled a level 33 rogue to 52. With 0.6.4 the local companion chose all 28 inputs, including 19 forward steps, four turns and five unsuccessful Target clicks. The character reached a rock face. After a slide the companion stopped at 13.38 seconds with no held inputs, no casts and no progress. No completion event occurred. The party was left and the return teleport restored the original position at full health.

The 0.6.5 navigator diverges from that recording before the slide. The paired test now exercises both turn conventions, five synthetic creatures and healing on a modeled ridge. These checks do not establish that the game exposes the same enemies or that the detour works on that map.

### Den of Danger, 24 December UTC

After initial travel to Freemarch, the 0.6.5 companion on Windows ran continuously from 0/3 to the matching quest event in 109.19 seconds. It moved, targeted, used a level-scaled rogue's learned attacks and defended against two attackers. There were 37 direct hits on the three Wolf Dens (11, 13, 13) and 20 defensive hits. The saved journal confirmed 57 hits and 4,434 damage. All 106 decisions matched their release records. There was no operator steering, selection or combat during the quest.

The last active sample showed 2/3 with 4% health remaining on the third den. RIFT cleared the target and confirmed the quest together in the next update. The original report matched two steps. Rechecking that same recording now matches all three. The terminal update can confirm a target clear only on an idle quest grid, within the original hit window. It contributes no new hits or counters. The shared event cannot prove final blows.

The driver stopped while the game still reported combat. The group was left without pursuing the next adventure. During cleanup an operator cleared an attacker with one shot after the return teleport was refused. The return restored the starting spot at full health. Joining, initial travel, safe departure and return were outside the controller. This one completion does not establish general navigation, unattended recovery after shutdown or other adventure types.

### Goblin War Council, 25 December UTC

**Group completion only.** The 0.7.4 add-on saw the objective at 0/2 in Silverwood. By the first frame of the local run, the party was at 1/2. Taxi tried Target once and held forward for 5.37 seconds with two turns while running. It traveled 32.67 units. A Goblin Flameweaver attacked about 100 units short of the 20-unit objective circle.

Taxi saw the same selected attacker with no usable action for 617 updates over 64 seconds. The group's matching completion event stopped the five-minute trial after 70.34 seconds. All four inputs were released. Taxi attempted zero casts. The run and saved journal both show zero player hits and zero objective hits. The command exited unsuccessfully. RIFT advanced to another IA with the driver closed and removed the inactive character from the group. Combat initially blocked the return teleport. After combat cleared, the return restored the original position in Sanctum of the Vigil at full health. The link was switched off. Setup and cleanup were separate from the measured run.

Replaying the original observations with the corrected controller first changes the decision at 7.20 seconds. A nearby attacker was about 108 degrees off the measured travel direction. Taxi proposes a 0.28-second stationary turn. The original recording cannot establish why RIFT withheld readiness or whether that turn would have restored it. The revised controller and 0.7.5 add-on have only been tested offline on this case.

### Winterguard Assassins, 25 December UTC

**The live run stopped at 0/8.** The 0.7.5 add-on was installed and verified after reload. During setup an operator accepted transport for an ordinary hunt already at 4/11. Leaving the group removed the level increase from 33 to 60. A nearby enemy killed the character before the return teleport. After Soul Walk and return, a second hunt at 1/11 was declined before travel. Neither used the driver. Check progress before travel and move clear of hostiles before leaving a scaled group. A current out-of-combat reading cannot establish safety after the level changes.

The measured run used a fresh featured hunt at the Chancel of Labors. The character was alone and scaled to 35. After setup, the local controller alone handled decisions and inputs. It moved 37.10 units in 9.97 seconds of the 360-second limit. Three name searches produced no target. Taxi recorded 96 samples, zero invalid updates, zero casts and zero hits. It stopped after two turns without reliable course feedback. All 12 inputs were released. The operator left the party and returned to the exact starting position in Sanctum at full health, then turned off the link.

The position trace changed direction and slowed sharply while only forward was held. The controller interpreted a slide as a turn, then steered back into the wall. Replaying the same observations first changes the decision at 7.58 seconds. The new controller calls for releasing forward and waiting for settled measurements before turning. The recording cannot show how RIFT would have responded to that choice.

The controller now checks two adjacent displacements against the speed and direction before contact. A confirmed slide within a known combat search circle can use a short lateral approach on the observed side. A high center on gently rising ground can warrant an earlier traverse on the current side before the height limit. Both use the existing eight-unit, eight-second flank allowance. Changes of subject or readiness cancel the aim. The terrain, unreliable-turn and trial limits still apply.

Run `python taxi.py ia practice --scenario winterguard` or add `--style melee`. This offline exercise passes only simulated frames to the local driver. The marker and objective resemble the field observation. The wall, visibility, spawns, damage and timing are hypotheses. A separate Lua client simulation checks actual add-on target selection and ability choice. Reaching 8/8 offline does not establish a live clear.

### Winter Yetis preview, 25 December UTC

The featured adventure began at 0/8 in Kestrel's Cry Ravine. Two read-only samples showed the same position, a center about 142.5 horizontal units away and 36.3 higher, and a radius of 140. The player returned to the exact starting point in Sanctum at full health without starting the controller. The old decision code would wait after three unanswered selection attempts because it evaluated the height of the center as a condition for any movement.

The uphill search now checks for a reachable part of the circle before proposing a move. A local simulation using the journal wording tests selection of a Winter Yeti, eight distinct targets and the separate completion event. It uses invented positions, line of sight and combat effects. No live casts or kills were observed in this preview.

### Rimetaloned Gustriders, 25 December UTC

**The live retry reached 2/6.** The empowered objective also remained open. The local driver began at zero in the Yule Village and controlled all movement, selection and combat during the measured interval. It defeated two Gustriders, fought a Frostpaw Wildcat between them and selected a third Gustrider. Of 52 recorded player hits, 28 were on the hunt targets. Both counter steps had direct hit evidence. The character was alone in the group.

At 66.70 seconds of the 360-second maximum, the second unreliable turn measurement stopped the run. The log shows 47.827 units of movement, 28 cast attempts, 642 valid frames, zero invalid frames and 65 released inputs. The operator saw a stack of presents beside the character after release. The operator waited for full health, left the group and returned to the exact starting position in Sanctum. The link was off after the UI reload. No live completion event arrived.

Offline replay reproduced the stop. After a running turn, two slower steps deflected about 41 and 43 degrees from the projected course. The old controller treated that motion as the result of steering and reversed the turn. The new controller releases forward instead at 65.04 seconds. Only that decision is observable on replay. Obstacle dimensions, the response to the new turn, later targets and the empowered fight have been tested in simulation only.

### Snow Furies, 25 December UTC

**The live hunt stopped at 3/8.** The 0.7.5 client was at zero before and after travel to Whitefall. The initial reader missed the actual announcement, so the operator accepted the outbound prompt. The local controller then ran without outside control. It selected four targets, attempted 32 casts and recorded 42 objective hits for 11,667 damage in the journal. Health stayed at or above 93 percent. The controller stopped at 128.77 seconds of the 360-second allowance after two turns without reliable course feedback. All 77 input reservations cleared. There was no matching completion event.

After shutdown the operator left the group and accepted the return prompt. The player reached the exact departure position at full health. The link was off after reload. The revised reader recognized the saved outbound question and rejected the return question in a local replay. Neither automatic travel nor a full clear was demonstrated in this attempt.

The old grid did not say why a ranged attack was unavailable. Replaying a new range refusal there is a simulation. The original observations show a downhill deflection near the fourth target. Only the recorded path is known. A different route, the remaining targets and the effect of fresh stationary aim are model tests.

In a separate offline comparison on the Watch and Den courses, all 41 directional cases finished with and without simulated stationary readings. With readings, wrong-direction rejections dropped from 19 to zero and forward presses from 688 to 572. Combined time increased about 6.5 percent. The 29 mapped cases were clean. The 12 cases without map guidance needed recovery and still had 24 blocked effects. These maps do not model the live Whitefall encounter.

### Winterguard Legions, 25 December UTC

**Travel stopped before any input.** The 0.7.7 add-on was installed and reloaded. The build 1185 client showed 0/9 Storm Legion Invaders and 0/2 Winterguard Commanders. The six-minute launch required a fresh counter, stationary facing and local sight. The stationary sample and map check succeeded. Taxi could not recognize the outbound offer. The group advanced while the character remained in Sanctum. The operator left the group, confirmed the original position and full health, and disabled the link. No movement, combat or quest completion was recorded for this attempt.

In offline replay, Windows split the positive label into two incorrect words. The gold lettering was three pixels higher than on the earlier offer. Filtering the dim button edge before OCR restored the exact reading on both offers. The return prompt still failed the outbound check. The paired test now exercises both counters with a separate attacker, a wall and a simulated firing cone. It uses invented spawns and effects. Automatic travel and a full live clear still need confirmation.

### Winterguard Assassins hover, 25 December UTC

**Recognized the prompt and stopped before clicking.** The initial Winterguard Legions and Take the Power Back offers already showed progress. Neither was used. Winterguard Assassins at Dayblind Hollows opened at 0/8. The six-minute test used the same 0.7.7 add-on with sight and stationary facing. The pointer reached Teleport, then the check rejected the changed text mask. The release worker shut down without a reservation. Shared progress after shutdown is excluded. The operator left the party, verified no displacement and full health, and turned the link off.

The regular label measured 49 by 12 pixels. On hover the white lettering occupied 52 by 13 pixels and the border pulsed. Both captured highlights passed a second exact Windows OCR reading in offline tests. The return question remained ineligible. Those tests used simulated clicks and arrivals.

### Winter's Chill, 25 December UTC

**Stopped before clicking.** The six-minute retry on `3a04754` opened at 0/9 Deadwater Abyssal and 0/2 Blackcloud Cyborgs with sight and stationary facing enabled. The outbound question was recognized. The second reading of the highlighted button failed. No click was reserved or sent. The worker finished with nothing held. Both earlier group completions predated this launch. Neither is a Taxi result. The character left the group at the original location in Sanctum with full health and the link off.

The exact rejected frame was not saved. With the same question still open after shutdown, the previous reader mistook a pulsing edge for an extra word in 8 of 63 samples. Some correctly read frames also failed comparison at a different brightness. The revised reader passed 65 recorded highlights at 21 positions in Windows OCR replay. It still refused the recorded return prompt. Four offline simulations used the retained rogue abilities, the two quest descriptions and simulated targets, cover, mouse input and relocation. Live outbound travel and completion remain unverified.

### Kingsward prompt, 26 December UTC

With 0.7.8 loaded, the first offer arrived at 4/5. The group advanced while the character remained in Sanctum. No trial started. Windows read the exclamation mark as a lowercase L on two outbound offers. The companion now preserves the light gap above the dot. Recognition still requires the exact sentence and both controls.

Offline Windows replay checked six saved dialogs at six offsets, including the return dialog. All 36 classifications matched. All 130 hover comparisons passed. Half combined Kingsward titles with earlier illuminated controls, so these checks do not establish a live teleport.

### Anima Deconstructed, 27 December UTC

The single 360-second allowance ended at +46.35 s. The cross-shard Cape Jule trial on `faad730` and 0.7.10 reached 0/5 at +9.33 s. Two turns and two defensive casts yielded eight player hits, zero objective hits, no selections, no interaction and no forward movement. Shared progress reached 1/5. Both ledgers ended empty. Strict completion verification failed.

Among 354 field frames there were 59 attacker publications and 295 markers. The marker was 211.81 away in XZ, 105.66 above the player with radius 50. No terrain-backed entry qualified. A marker or shared counter cannot identify the object. See [discovery evidence](IA_DISCOVERY.md). Replay the original with `python -B taxi.py ia last --folder artifacts/live-ia-20261227-0419/field --sight --json` and separately with `--verify`.

Later offline analysis tied five attacker frames to a Voracious Terrormaw. The exact quest key agrees with [Anima Deconstructed −87313993](https://rift.magelo.com/en/quest/-87313993/Anima-Deconstructed). There was no recorded automaton. Sampling every ground cell touching the circle puts even the lowest corner 51.59 above the landing. The 24-unit travel guard still rules out area entry with the recovered terrain.

### Frostpaw Threat, 26 December UTC

**Automatic outbound teleport verified. Group completion only.** The 0.7.8 add-on and companion revision `aaeaf62` started at 0/9 with the other journal rows clear. Sight and stationary facing were enabled. Taxi recognized the outbound question, rechecked the illuminated button, clicked once and confirmed arrival within 4.55 seconds of starting. The trial had a six-minute limit and ended at about 110 seconds on the matching completion event.

The last visible counter was 8/9. All 21 target selections failed. Travel after arrival, confirmed targets, casts and hits were all zero. The group event and the earlier credit from Sanctum cannot establish a personal clear. The travel and trial workers released their inputs. The operator left the group after shutdown, accepted the return to Sanctum, confirmed full health at the original position and turned off the link.

The marker was 215.7 horizontal units away and 31.84 units higher. The near edge of its 140-unit circle was only 75.7 units away. Taxi rejected the entire area based on the center and reopened its selection budget on shared kills. The updated approach and retry rules above were tested offline. The separate **Light the Way** instruction to lead travelers to safety remains unsupported. It did not enter the trial.

The candidate passed 493 synthetic hunts and 71 empty scenes on the local Iron Pine terrain with no modeled body contacts. Each empty scene used one forward hold. A separate simulation paired the packaged Lua and Python with the saved rogue ability book, recorded landing and heading, and invented enemies. Both steering directions covered about 63 units in one forward hold, recorded 18 objective hits on nine distinct targets and passed the independent hunt verifier. Removing a release record invalidated the replay. These results do not establish server behavior.

### Storm Legion, 26 December UTC

**Outbound teleport passed. The local trial stopped at 0/6.** The 0.7.9 add-on was installed and reloaded. During setup, shared progress in an earlier group led to an inactivity removal and a temporary restriction on joining. A later offer already at 3/6 was declined before travel. Neither entered the trial.

At 01:07 UTC the one authorized six-minute attempt on `19306b9` began at zero with sight and stationary facing. The journal showed six Storm Legion Invaders and a Winterguard Commander. Taxi clicked the verified outbound button once at 3.18 seconds and confirmed arrival at 4.77 seconds. A target search found no enemy. An in-place turn lasted 192 ms. Taxi stopped at 6.33 seconds on inconsistent stationary facing. There was no forward motion, cast or hit. Both workers released all inputs. After shutdown the operator left the party, returned to the original Sanctum position at full health and turned off the link.

The first new frame followed the turn release log by 40 ms. The rejected matrices were not saved. A separate stationary observation later showed a 33.34° change at unchanged coordinates. That observation cannot establish the exact disagreement at failure. Replaying the original sequence now reaches a wait on that frame. A hypothetical later stable publication paired with the separate reading gives the measured turn direction.

Two simulations paired the installed Lua and Python with the recorded landing, orientation, local terrain and a saved 41-ability rogue book. Enemy locations, combat responses, the teleport and later journal events were modeled. Each direction of steering cleared the simulated 6+1 hunt with 14 objective hits and two defensive hits. Both passed strict replay and rejected a missing travel release record. The real trial remains incomplete.

### Something for the Chill, 26 December UTC

**Taxi teleported from 0/8. The field trial never started.** The six-minute maximum attempt began at 05:28:53 UTC on `b9f5d1c` with the 0.7.9 add-on. Both sight and facing were enabled. In setup, Assemble With Care was already at 2/8. A later group advanced past Winterguard Legions before the new Wassail objective appeared at zero.

The local controller recognized the two-line cross-shard offer, checked the enlarged button, clicked once and released it about 2.86 seconds into travel. The group advanced while the game loaded. The zero check ended the attempt after about four seconds, before the old reader could record a stable arrival. The original travel receipt still says `arrived: false`. A separate observation showed the Chancel of Labors at 1/8. The later read-only preview confirmed the same actor, link and objective at 2/8 there. No movement, target selection, cast, use or quest event was recorded by the field controller. The operator left the group after shutdown, returned to the exact Sanctum origin at full health and disabled the link.

The journal called for delivering Wassail to thaw Frozen Guards. The old add-on reported missing delivery items. The displayed learned count changed from 51 to 50 across travel. The available evidence cannot identify the temporary ability or prove how to use it in RIFT.

The 0.7.10 package passed 12 simulated transfers through the CLI and replay verifier. They used the recorded starting orientation and terrain, invented recipients, simulated ability data and modeled quest updates. Two additional transfers with a shared increment recorded the arrival and refused movement. A separate 48-case check varied speed, update timing, turn direction and layout. All completed eight simulated interactions. Forty-four needed eight forward holds and four used one extra hold near a ramp edge. Live completion remains unverified.

## Blood on the Roots, 26 December UTC

**No teleport click.** The installed 0.7.10 add-on showed a fresh 0/8 for “Kill Blackroot Treants in Grove of the Ancients” after reload. The six-minute run requested sight, facing and outbound travel. The departure recorded stationary facing. No destination sight check, movement, combat or completion occurred.

The operator ran the dry check from a file but started the trial from piped Python. Windows tried to reopen `<stdin>` when spawning the release worker. That child exited before reporting ready. The controller refused input. The group reached 1/8 and then 2/8 while the player was still in Sanctum. The operator left the group, checked the unchanged starting position and full health, and disabled the link.

A file-based launch passed the dry check. The CLI now checks whether Python can reopen a script before taking the travel preview. Monitored startup detects a dead worker without waiting out the full timeout. A disconnected startup pipe also stops the launch. These checks never grant input or retry an offer.

The installed add-on and companion cleared eight simulated targets behind a wall for five callings and both turn directions. A nearer lookalike received no hits. The simulated client independently checked line of fire and facing. The quest text and starting count came from RIFT. The landing, terrain, unit names and combat results were modeled.

### Turning on sloped ground

A clear line down the middle of a route can miss a steep patch on the inside of a bend. With sight and measured facing, decision revision 5 checks two additional lines from the current position to points 0.32 units either side of the proposed endpoint. The original 0.45-unit sweep stays in place. The narrower checks fit inside it. Both route search and shortcut selection use the same rule for ordinary approaches to combat objectives. Braking, defense, task interactions and older recordings keep their previous checks.

The installed companion and add-on replayed a simulated Blackroot hunt on nine sampled Gloamwood approaches in both turn directions. All 18 runs passed strict CLI verification before and after the change. The simulated player pressed forward 78 times instead of 90. Intervals where the terrain model could not confirm clearance fell from 48 to zero. Neither version recorded a modeled collision.

Another 54 controller runs varied starting heading. All cleared eight targets. Forward presses fell from 271 to 245 and uncertain intervals fell from 127 to zero. Total distance rose about 3%. These trials used local terrain data with invented landings, stationary targets and modeled damage. They do not establish the real Grove landing, server collision or live quest credit.

## Developer verification

For a new run, the start event includes the last startup sample and its observation time. The first logged frame can repeat that sample. Both the controller and verifier require two advancing updates after startup before using a facing measurement or proposing an action. The verifier still reads older logs using their original starting state.

From the repository root run `lua5.1 tests/live_addon.lua` and `python -B -m unittest discover -s tests -p "test_ia_*.py"`. The minimum-version hosted job runs the packaged Lua code in Lupa and passes its original packets to the installed Python decoder and decision policy via `tests/check_live_addon.py`. It also checks button positions against the add-on frames.

The mixed-objective simulation travels to a camp, takes an attack, heals, defends, rests and places two tools. The no-credit variant waits without reusing a tool and stops after 90 seconds without progress. The placement and recovery cases use synthetic abilities. The sampled live rogue has no recognized instant self-heal. The subsequent **Drilling for Gems** objective has no verified tool activation or pickup. These simulations cannot establish a live finish.

The paired test in `tests/paired_adventure.py` and `tests/live_encounter.lua` reads the add-on's actual rendered cell colors in a simulated UI. The driver receives those samples, cursor events and mock OS state. The Winterguard Legions case adds synthetic stationary orientation and a two-triangle wall. The fake game responds to the macro on the hovered button. Five synthetic callings each face two enemies, free a captive and deploy beacons at two sites whose markers persist. Two more cases exercise a failed heal and a change of character during movement. A separate escort simulation loses sight of the guide, helps an ally and catches up. Real line of sight, the game's command parser, permissions, terrain and UI timing still require a live encounter.
