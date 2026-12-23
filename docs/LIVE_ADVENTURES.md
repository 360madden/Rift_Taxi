# Live Instant Adventures

RIFT Taxi includes a RIFT 4.4 add-on in [rift_taxi/addon/RiftTaxi](../rift_taxi/addon/RiftTaxi). The game runs it locally. It uses public add-on events and Inspect functions. It has no dependency on a previous character, private maps, sibling tools, a service, the desktop planner or game memory addresses.

## Using it

Copy that folder into RIFT's AddOns directory. In RIFT, open **Options → Addons → Refresh**, verify **RIFT Taxi** is enabled and reload the interface. Keep the folder name and files together. `/rifttaxi` toggles the panel outside combat. A newly added character is detected when the add-on loads for that character. The offline practice selector has no authority here.

The panel identifies the player, shard, calling, level and location. The live counter advances about five times a second on a responsive client. The ability count includes passives. It identifies an active adventure using the quest's `instant` domain. A similarly named tutorial or personal quest cannot start it.

Join a normal Instant Adventure in RIFT. Watch the current objective, counter and any map indicator. A marker is advisory. Its distance is horizontal in RIFT coordinates and does not establish floor, zone continuity or a walkable path. When a matching hostile NPC is selected, the suggested slot is recalculated from current learned abilities, ability target, range, cooldown, current cast, health, resources and combo points. A fighting ally's target or the hostile unit attacking the player can also qualify. RIFT controls actual casting. The fixed buttons require individual activation. **Stop** requests that the game stop attacking and casting.

Unknown ability effects, passive effects, manual ground targeting and recognized splash or movement abilities are excluded. The classifier uses English effect descriptions and can miss valid attacks. It does not determine a full rotation for every specialization. A secure lock freezes bindings. When changing roles in combat, wait for the new profile to bind outside combat. The status line is guidance, and a previously bound secure button can still be visible when no suggestion is available. The panel cannot steer, choose rewards, operate world objects or guarantee an encounter.

## Evidence

The add-on counts confirmed adventures from a matching `Event.Quest.Complete` for the current player, shard and zone. It records objective changes and distinguishes the character's observed direct damage from group credit. Damage events are not kills. Pet damage, delayed hits after a target switch and abilities missing a resolvable ID can be missed. A journal counter, disappearance, temporary loss of observations or simulated result alone cannot produce a confirmed finish.

RIFT saves the last observed book and journal, the latest 192 changes and up to 32 confirmations in the character's own `RiftTaxi.lua` on UI reload or logout. Keep those files private. After a reload, the panel starts a new observation session. Saved data never determines the active character. Gameplay automation can put a live account at risk under [gamigo's code of conduct](https://support.gamigo.com/en/support/solutions/articles/201000105505-code-of-conduct-overview).

## Developer verification

From the repository root run `lua5.1 tests/live_addon.lua`. The same test runs on the installed wheel in the minimum-version hosted lane using the test-only Lua 5.1 interpreter in Lupa. The test models sparse quest objectives, transitions, interruption, event attribution, spell selection, mismatched owners, role changes, protected controls and missing observations. A green hosted run establishes software behavior on fixtures. It cannot demonstrate that a specific live adventure was completed.
