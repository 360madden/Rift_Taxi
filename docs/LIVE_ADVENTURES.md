# Live Instant Adventures

RIFT Taxi includes a RIFT 4.4 add-on in [rift_taxi/addon/RiftTaxi](../rift_taxi/addon/RiftTaxi). The game runs it locally. It uses public add-on events and Inspect functions. It has no dependency on a previous character, private maps, sibling tools, a service, the desktop planner or game memory addresses.

## Using it

Copy that folder into RIFT's AddOns directory. In RIFT, open **Options → Addons → Refresh**, verify **RIFT Taxi** is enabled and reload the interface. Keep the folder name and files together. `/rifttaxi` toggles the panel outside combat. A newly added character is detected when the add-on loads for that character. The offline practice selector has no authority here.

The panel identifies the player, shard, calling, level and location. The live counter advances about five times a second on a responsive client. The ability count includes passives. It identifies an active adventure using the quest's `instant` domain. A similarly named tutorial or personal quest cannot start it.

Join a normal Instant Adventure in RIFT. Watch the current objective, counter and any map indicator. A marker is advisory. Its distance is horizontal in RIFT coordinates and does not establish floor, zone continuity or a walkable path. Select the objective NPC and face it. A yellow neutral creature can qualify when its name matches an explicit kill instruction. The name check discards the location clause, compares whole words and handles plural family names with an adjective or age suffix. This is a limited English heuristic. Check the target before activating any ability.

The suggested slot follows the current learned abilities, ability target, range, cooldown, current cast, health, resources, focus limits and combo points. A hostile unit attacking the player or targeted by a fighting ally can also qualify. The add-on cannot see every obstruction or determine which way the player faces. RIFT controls actual casting. The fixed buttons require individual activation. **Stop** requests that the game stop attacking and casting.

Unknown ability effects, passive effects, manual ground targeting and recognized splash or movement abilities are excluded. The classifier uses English effect descriptions and can miss valid attacks. It does not determine a full rotation for every specialization. A secure lock freezes bindings. When changing roles in combat, wait for the new profile to bind outside combat. The status line is guidance, and a previously bound secure button can still be visible when no suggestion is available. The panel cannot steer, choose rewards, operate world objects or guarantee an encounter.

## Evidence

The add-on counts confirmed adventures from a matching `Event.Quest.Complete` for the current player, shard and zone. A journal counter, disappearance, temporary loss of observations or simulated result alone cannot produce a confirmed finish. The last sampled counter can lag the event. Taxi preserves that value.

Version 2 records outgoing damage on an eligible selected NPC separately from the subset with an exact learned ability ID. A final hit can still count for 0.4 seconds after the last observation of that NPC if the target cleared and the same objective remains active. Pet and group damage, target switches and late events can leave gaps. Direct damage is evidence of participation only.

RIFT saves the last observed book and journal, the latest 192 changes and up to 32 confirmations in the character's own `RiftTaxi.lua` on UI reload or logout. Keep those files private. After a reload, the panel starts a new session and displays prior confirmations only for the matching character. Saved data never determines the active character or supplies live quest credit. Gameplay automation can put a live account at risk under [gamigo's code of conduct](https://support.gamigo.com/en/support/solutions/articles/201000105505-code-of-conduct-overview).

## Live verification on 23 December 2026

The initial add-on in [0459e39](https://github.com/360madden/Rift_Taxi/commit/0459e3958caec7cdf218fcbafd8ec8b50cdeb65c) completed one supervised ordinary Instant Adventure on a rogue. RIFT scaled the player from 33 to 56. The operator used the client for movement and selection and individually activated Taxi's learned Swift Shot, Hasted Shot, Head Shot and Strafe buttons. The solo player died once during an interruption and recovered with Soul Walk. The tenth Leatherback triggered the in-game completion message, XP, currency and a matching `Event.Quest.Complete` for **Footfalls**. The final journal sample was 9/10. **After Images** appeared at 0/12. The operator declined travel, left the group and returned at full health and level 33.

The original journal captured only five identified hits for 38,331 damage. It missed opening hits on neutral creatures, channel ticks and some finishes. The subsequent targeting, damage and persistence corrections have replay coverage. The live result establishes assisted completion for one encounter. Autonomous travel, other callings and other encounter types still need separate live verification.

## Developer verification

From the repository root run `lua5.1 tests/live_addon.lua`. The same test runs on the installed wheel in the minimum-version hosted lane using the test-only Lua 5.1 interpreter in Lupa. The test models sparse quest objectives, transitions, interruption, event attribution, spell selection, mismatched owners, role changes, protected controls and missing observations. A green hosted run establishes software behavior on fixtures. It cannot demonstrate that a specific live adventure was completed.
