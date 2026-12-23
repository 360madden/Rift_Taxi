# Live quests and Instant Adventures

RIFT Taxi includes a RIFT 4.4 add-on in [rift_taxi/addon/RiftTaxi](../rift_taxi/addon/RiftTaxi). The game runs it locally. It uses public add-on events and Inspect functions. It has no dependency on a previous character, private maps, sibling tools, a service, the desktop planner or game memory addresses.

## Using it

Copy that folder into RIFT's AddOns directory. In RIFT, open **Options → Addons → Refresh**, verify **RIFT Taxi** is enabled and reload the interface. Keep the folder name and files together. `/rifttaxi` toggles the panel outside combat. A newly added character is detected when the add-on loads for that character. The offline practice selector has no authority here.

The panel identifies the player, shard, calling, level and location. The live counter advances about five times a second on a responsive client. The ability count includes passives. It identifies an active adventure using the quest's `instant` domain. A similarly named tutorial or personal quest cannot start it.

### Choosing a quest

* **Instant Adventures** take priority as soon as the journal identifies one. Join in RIFT. Multiple simultaneous adventure entries pause guidance until only one remains.
* **Next quest** cycles alphabetically through the character's watched or manually tracked personal quests. It changes only the Taxi panel. Use it outside combat. Clicking ordinary text on RIFT's own tracker can move the character when click-to-move is active.
* **Auto** clears that choice. Taxi follows a single manually tracked personal quest. Otherwise, selecting an eligible enemy matching one watched quest can focus it. Ambiguous matches wait for a selection. A new character, a new adventure or removing the selected quest clears the choice.

Taxi shows the next open objective and a map indicator if available. If several targets are outstanding, selecting a matching enemy brings that goal forward. For an interaction or delivery, use the named NPC or object in RIFT. **Ready to turn in** means the handoff is still outstanding. A marker's distance is horizontal in RIFT coordinates and does not establish floor, zone continuity or a walkable path.

### Combat

Taxi can suggest a recently seen matching NPC within 120 units. It checks a rotating batch of up to 48 visible units per second plus the previous candidate. This can miss candidates. Select the objective NPC and face it. A yellow neutral creature can qualify when its name matches an explicit kill instruction. The name check discards the location clause, compares whole words and handles plural family names with an adjective or age suffix. This is a limited English heuristic. Check the target before activating any ability.

The suggested slot follows the current learned abilities, ability target, range, cooldown, current cast, health, resources, focus limits and attack or combo points. Taxi looks for a repeatable ranged attack, a finisher, a high damage attack and a cheaper alternative. Slots may change outside combat. During an adventure, a hostile unit attacking the player or targeted by a fighting ally can also qualify. The add-on cannot see every obstruction or determine which way the player faces. RIFT controls actual casting. The fixed buttons require individual activation. **Stop** requests that the game stop attacking and casting.

An optional **Interrupt** button appears separately when the character knows a recognized instant single-enemy interrupt. A timed prompt requires an eligible engaged enemy with at least 0.35 seconds left on an interruptible cast and a ready ability. Check the cast before clicking. The button stays in place even when the prompt is absent. **Defend** identifies an unrelated attacker. **Assist** refers to another group member's ongoing fight during a combat, defense or escort objective.

Unknown ability effects, ambiguous spell names, passive effects, manual ground targeting and recognized splash or movement abilities are excluded. The classifier uses English effect descriptions and can miss valid attacks. It does not determine a full rotation for every specialization. A secure lock freezes bindings. When changing roles in combat, wait for the new profile to bind outside combat. The status line is guidance, and a previously bound secure button can still be visible when no suggestion is available. The panel cannot steer, choose rewards, operate world objects or guarantee an encounter.

### Optional IA link in 0.5.0

**IA link** enables a visible, one-way status grid for the Windows companion. It starts off after each UI load. Click the red button to turn it off. Enabling the display alone sends no game input. Keep other UI elements and the pointer off the grid. A failed checksum, ambiguous color or stale sequence cancels the observation. The link uses only the add-on's public observations. It includes short identity tags and position, so treat captures as private. Tags correlate observations within a session and provide no authentication.

While linked, **Target objective** requests a matching name. It prefers a recently visible NPC. A partial name can select the wrong unit. During defense the button can select a nearby fighting group member's hostile NPC. All casts require fresh, independent checks against the actual selected unit. Target selection itself conveys no credit or permission to attack.

On build 1185 the native question layout reported loaded on an empty screen. Taxi checks active services such as banking and mail separately. It cannot identify all dialogs or chat focus. Verify a clear scene before a trial and stop if a dialog appears. The new grid and the older journal are separate. Neither the display nor a past journal can start a journey.

## Evidence

The add-on counts confirmed adventures from a matching `Event.Quest.Complete` for the current player, shard and zone. A journal counter, disappearance, temporary loss of observations or simulated result alone cannot produce a confirmed finish. The last sampled counter can lag the event. Taxi preserves that value. Personal turn-ins only count for the current guided quest and have a separate session log. A missed event leaves the completion unconfirmed.

Journal format 2 records outgoing damage on an eligible selected NPC separately from the subset with an exact learned ability ID. Starting with add-on 0.4.0, `objectiveHits` and `objectiveDamage` count the subset against NPCs matching an explicit kill instruction. Hits attributed to defense or assists only enter the general totals and, where applicable, the learned ability totals. A final hit can still count for 0.4 seconds after the last observation of that NPC if the target cleared and the same objective remains active. Pet and group damage, target switches and late events can leave gaps. Direct damage is evidence of participation only.

RIFT saves the last observed book and journal, the latest 192 changes and up to 32 confirmations in the character's own `RiftTaxi.lua` on UI reload or logout. Keep those files private. After a reload, the panel starts a new session and displays prior confirmations only for the matching character. Saved data never determines the active character or supplies live quest credit. Gameplay automation can put a live account at risk under [gamigo's code of conduct](https://support.gamigo.com/en/support/solutions/articles/201000105505-code-of-conduct-overview).

## Live verification on 23 December 2026

The initial add-on in [0459e39](https://github.com/360madden/Rift_Taxi/commit/0459e3958caec7cdf218fcbafd8ec8b50cdeb65c) completed one supervised ordinary Instant Adventure on a rogue. RIFT scaled the player from 33 to 56. The operator used the client for movement and selection and individually activated Taxi's learned Swift Shot, Hasted Shot, Head Shot and Strafe buttons. The solo player died once during an interruption and recovered with Soul Walk. The tenth Leatherback triggered the in-game completion message, XP, currency and a matching `Event.Quest.Complete` for **Footfalls**. The final journal sample was 9/10. **After Images** appeared at 0/12. The operator declined travel, left the group and returned at full health and level 33.

The original journal captured only five identified hits for 38,331 damage. It missed opening hits on neutral creatures, channel ticks and some finishes. The subsequent targeting, damage and persistence corrections have replay coverage. The live result establishes assisted completion for one encounter. Autonomous travel, other callings and other encounter types still need separate live verification.

Later that session, 0.3.1 cycled the four watched personal quests on the same character. **Immolation Avenged** showed Kill Bile and the learned action bar. Both introductions displayed their dialogue objectives with the attack row hidden. **Singed Hives** showed the outstanding delivery with its marker. All four observations had identical player coordinates and zero damage. Auto returned to idle. There was no personal quest turn-in. Before the selector was added, a click on the game's tracker passed through to the ground and moved the character a short distance within Sanctum Watch. Version 0.3.2 loaded there with the full calling and level visible below the selector.

Version 0.4.0 loaded on that rogue. Its order was **1 Swift Shot, 2 Hasted Shot, 3 Strafe, 4 Head Shot**, plus **Deaden** below the row. Slots 3 and 4 exchanged positions since the trial. Use the displayed labels on each character. Switching to Group Finder hid the attack and interrupt buttons and prompted dialogue. This was an idle interface check. No interrupt or second adventure was attempted.

The packaged policy also replayed both captured ability books, all four personal objectives and 38 IA journal changes offline. Its name matcher accepted 17 Leatherback observations and excluded one unrelated Rotfed Ripjaw. The other 20 records had no target name. Multiple observations can describe the same creature. Replaying the event preserved the final 9/10 sample and the next quest at 0/12.

## Developer verification

From the repository root run `lua5.1 tests/live_addon.lua`. The same test runs on the installed wheel in the minimum-version hosted lane using the test-only Lua 5.1 interpreter in Lupa. The test models sparse quest objectives, transitions, interruption, event attribution, spell selection, mismatched owners, role changes, protected controls and missing observations. A green hosted run establishes software behavior on fixtures. It cannot demonstrate that a specific live adventure was completed.
