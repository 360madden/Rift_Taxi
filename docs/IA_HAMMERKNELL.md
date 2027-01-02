# Hammerknell Intrepid Adventures

Measure **personal credit for each completed adventure and the change in the player's XP**. Keep contributions, group completions, individual rewards and any observed end of a longer sequence separate. The offline practice environment exercises decisions and failure handling. It has no access to a game client or account.

## Try it locally

Use Python 3.14 from the checkout or replace `python -B taxi.py` with `rift-taxi` in an installed wheel.

```powershell
python -B taxi.py ia practice --scenario murdantix
python -B taxi.py ia practice --scenario murdantix --style melee --json
python -B taxi.py ia practice --scenario hammerknell
python -B taxi.py ia practice --scenario hammerknell-chain --json
python -B taxi.py ia practice --scenario hammerknell-group --json
```

The Windows practice selector offers the same choices. All four produce `SYNTHETIC_MODEL_ONLY` results with `gameInputSent=false`. Practice does no work on a live frame. Movement, activation and targeting rules are unchanged. No private journal, terrain file or client installation is required.

| Scenario | What to inspect |
| --- | --- |
| `murdantix` | Side route, door state, stair approach, new hazard, healing, attack ranges, defeat and the later matching event. |
| `hammerknell` | Independent cases for the supported assignments. Each begins in a fresh scene. A recorded quest never carries a target or supply into another. |
| `hammerknell-chain` | One example sequence with active decisions, separate player rewards and an explicitly simulated finale. |
| `hammerknell-group` | The same assignments with synthetic group completions during passive observation. Inspect actions, quest receipts and end credit independently. |

The two sequence examples use Lost Treasures of Hammerknell, Murdantix, Dark Idolatry, Inquisitor Garau and Akylios. Their order, timing, ten XP per example quest and seven XP for an additional example receipt are deliberately artificial. The last event in a journal, a boss death, a quiet tracker or another teleport prompt cannot establish a finale.

## How to measure success

[Gamigo's overview](https://support.gamigo.com/en/support/solutions/articles/201000105424-rift-instant-adventures) describes daily bonus XP per completed adventure quest, scaling and a chance of other rewards. [CADRIFT's levelling guide](https://www.cadrift.net/gameplay/character/levelling/) describes repeated travel, groups and bosses. Neither establishes a universal credit radius, a minimum hit count or a guaranteed separate payout for the entire sequence.

1. Keep an unmentored character XP reading just before entry and another at the end. Retain intermediate readings across level-ups. A mentor level change can look much larger than actual progress. [Compare the bars in two saves](IA_DEVELOPMENT_HISTORY.md#read-the-xp-bar-from-the-two-saves) when available.
2. Match each shared completion to its full quest key, observer zone and occurrence using the journal. Preserve the final player coordinates, any matching objective hits, and the exact tracker slot. A late join can have an entire line checked off already.
3. Record a personal reward or explicit denial for that occurrence separately. A positive participation message can arrive in town and later be revoked. No recorded damage is compatible with credit. Missing evidence stays unknown. A reward with no XP breakdown can confirm credit without explaining the bar change.
4. Keep the total net XP, itemized quest XP, additional confirmed XP and unresolved difference visible. Combat, exploration and group activity can all happen in the same measurement window. Avoid counting one award as both a final quest and an additional bonus.
5. When there is an explicit end to a longer sequence, record it and its individual outcome separately. Stop on withdrawal, removal, a warning, loss of identity, death or uncertain recovery. Preserve earlier confirmed events.

Use the [private outcome command](IA_DEVELOPMENT_HISTORY.md#review-xp-and-personal-credit) for Standard or Intrepid journals. It never opens the history database or writes to the journal. Run the [development archive](IA_DEVELOPMENT_HISTORY.md#everyday-use) separately to preserve maps and stage evidence.

## Missing floor on the approach to Murdantix

The two-level offline entrance now models the upper and lower rooms and the four-metre-wide ramp as separate triangle pairs. A [floor check](IA_MAP_DISCOVERY.md#floor-coverage-for-a-room-approach) can reject an edge even when there is no body obstruction. With two metres missing in the middle of the ramp, the player can approach the gate. The planner then stops on the upper level with no contact, attack or completion. The separate movement model would also stop a step across the opening.

```python
from rift_taxi.ia.hammerknell import CASES
from rift_taxi.ia.hammer_lab import Conditions, exercise

boss = next(c for c in CASES if c.title == "Murdantix")
gap = exercise(boss, conditions=Conditions(stair_gap=True))
assert not gap["gameEvent"] and gap["contacts"] == gap["objectiveHits"] == 0
assert exercise(boss)["modelCompleted"]
```

The room is synthetic. The private game geometry has no authority to open a door or start a journey.

## Assignment coverage

The [catalogue](../rift_taxi/ia/hammerknell.py) recognizes 63 English titles across 71 room or wording variants, with 90 distinct combinations of title, slot and instruction. Two variants are for tracker recognition only. The two practice styles cover the other 61 titles in 69 variants, exercising 89 slots and 88 distinct combinations. Two variants share a second instruction. The January 2 practice archive contains 81 of those 88 combinations. Seven secondary lines come from public quest comparisons. A very short first-slot record can appear before the tracker settles on a checked barrel collection and an open use step. Never infer inventory from this transition. Coverage applies to this sample. New variants, translations and game builds need fresh evidence.

[Spawns of Murdantix](https://rift.magelo.com/en/quest/762300541/Spawns-of-Murdantix) is a counted hunt. The January 2 journal recorded “Kill Spawns of Murdantix” in slot one from 0/8 through 7/8 before a group completion in town. XP stayed unchanged. The tracker identifies neither a room nor a unit. The [singular NPC](https://rift.magelo.com/en/npc/1910482244/Spawn-of-Murdantix) is one of several [similarly named creatures](https://rift.magelo.com/en/npcs/search?q=Murdantix). Keep the hunt separate from the Great Hall boss. The offline recognizer sets `Kind.KILL` with no boss flag, room or target names. The simulator skips this hunt.

The first slot of [Bonfire of Forbidden Works](https://rift.magelo.com/en/quest/328640660/Bonfire-of-Forbidden-Works) reads “Burn piles of books in the Halls of Knowledge”. On January 2, 2027, the tracker showed 0/11, 8/11, 9/11 and 10/11 while the character remained in town. A quest action icon was visible. The tool name, how to use it, a prop name and physical locations remain unverified. The offline recognizer returns the room with `Kind.UNKNOWN` and no target names. The simulator skips this variant. Burning Cognizance appeared next in the same room. This single transition establishes neither a fixed order nor personal credit.

[Corrupted Rune Vessels in the Throne of the Rune King](https://rift.magelo.com/en/quest/521926319/Corrupted-Rune-Vessels) and its Mason's Corridor variant share a title and singular practice prop. The full first instruction distinguishes them. The Throne case matched the public wording on January 2, 2027. The observed count advanced from 13/15 to 14/15 in town and the group event followed before another update. No vessel position, gate state, player interaction or personal credit follows from that event.

| Task | Decision exercised |
| --- | --- |
| Named bosses | Match a fresh hostile to the assigned name. [Murdantix](https://rift.magelo.com/en/quest/196906250/Murdantix) is in the Great Hall. The paired [Rune King Molinar assignment](https://rift.magelo.com/en/quest/935542965/Rune-King-Molinar) requires both the king and Prince Dollin in either order. |
| Multiple targets | [Inquisitor Garau](https://rift.magelo.com/en/quest/1203653830/Inquisitor-Garau) has separate crawler, construct and boss lines. Skip finished slots. Resist selecting an unrelated closer unit. |
| Different wording | One [Cultists quest](https://rift.magelo.com/en/quest/970700647/Abyssal-Darktide-Cultists) requests Cultists, [another](https://rift.magelo.com/en/quest/1367529839/Abyssal-Darktide-Cultists) requests Minions. A differently named Warblade needs the current Cultists tooltip and progress in the model. The live add-on retains its existing advisory only. |
| Encounter mechanics | Test a time-limited interrupt of Devour on an eligible [Akylios](https://rift.magelo.com/en/quest/1861851103/Akylios). [Historical Intrepid hotfix notes](https://riftgrate.wordpress.com/2015/05/13/rift-3-2-hotfix-6/) inform the exercise. They do not calibrate current damage, cast timing, waves or positioning. |
| Defense | Confirm membership in the active wave. An invader banner can appear before the Wardstone assignment ends. Keep assisted damage distinct from hits on the named target. |
| Interactions | Test two matching fresh hover samples and a modeled prop cast for a keg or vessel, supply before use for [Death Icons](https://rift.magelo.com/en/quest/1578971973/Dark-Idolatry), a lootable corpse for ore, and a separate delivery after picking up a weapon. A cancelled cast supplies nothing. |
| Replacements | Validate the next destination and two advancing samples. Discard the previous selection and pending cast. A group event can preempt an action. A missing quest event stops the exercise. |

The earlier review matched all 79 then-known local Hammerknell quest IDs to a public title and observed instruction. The additional checks cover [An End to the Pain](https://rift.magelo.com/en/quest/1246102943/An-End-to-the-Pain), [Painstalker Broodmother](https://rift.magelo.com/en/quest/-92800535/Painstalker-Broodmother), both lines of [Runeburst Umbrals](https://rift.magelo.com/en/quest/1838948823/Runeburst-Umbrals) and [Unholy Growths in the Library of the Runemasters](https://rift.magelo.com/en/quest/635276667/Unholy-Growths). Treat exact full local keys as private. Use the public records for wording, with no imports of NPC spawns, reward amounts or route coordinates. The public [raid listing](https://rift.magelo.com/en/zone/1056255872/Hammerknell-Fortress), [Chronicle](https://rift.magelo.com/en/zone/2069368566/Intrepid-Chronicle-Hammerknell-Fortress) and [Valeri Prime quest](https://rift.magelo.com/en/quest/1779334336/Valeri-Prime) illustrate why a shared room name or a similar boss name is insufficient.

### Ten additional Intrepid variants, 1 January 2027

The [quest records](#assignment-coverage) support the English instructions. Search and interaction details in the model remain hypotheses unless there is separate field evidence.

- [Vladmal Prime](https://rift.magelo.com/en/quest/2074234411/Vladmal-Prime) belongs to the Boundless Quarry. Keep Valeri Prime in the Great Hall separate. [Burning Cognizance](https://rift.magelo.com/en/quest/587464211/Burning-Cognizance) names the Halls of Knowledge. The [Ebon Runewings](https://rift.magelo.com/en/quest/1194302357/Ebon-Runewings) label gives no room.
- For [Barrel Bashers](https://rift.magelo.com/en/quest/910223320/Barrel-Bashers) and [Some Disassembly Required](https://rift.magelo.com/en/quest/-56632947/Some-Disassembly-Required), Mason's Corridor and the Halls of Ingenuity have separate assignments. A match in the latter cannot establish which side of a gate to use in the former.
- [Stoneborn Harbor defense](https://rift.magelo.com/en/quest/1408449272/Abyssal-Assault-Stoneborn-Harbor) and [Library defense](https://rift.magelo.com/en/quest/444872596/Onslaught-of-Death-The-Library-of-the-Runemasters) each need evidence of current wave membership. The additional names seen in the Halls of Ingenuity stay there.
- [More Than Mere Rocks](https://rift.magelo.com/en/quest/584323800/More-Than-Mere-Rocks) names Rich Ore. Rehearse a double hover and an observed effect only in a scene that supplies a matching object. Echolocation Mining instead names a source enemy.
- On the [Harbor supply crate assignment](https://rift.magelo.com/en/quest/1702809988/You-Don%27t-Want-to-Know-What%27s-in-the-Box), collection was checked and use was at 7/15. The remaining eight modeled uses consume eight supplies. A checked group slot alone gives the player none. With one verified barrel and no further supply, the rehearsal stops after one use. A separate resupply fixture requires fresh evidence every time.
- [Bug Stompers](https://rift.magelo.com/en/quest/1871252778/Bug-Stompers) requires jumping. The [other observed version](https://rift.magelo.com/en/quest/962547067/Bug-Stompers) also named the Mausoleum, but travel landed in the Halls of Knowledge. An attempt toward the left web drew an attack and health continued to fall after the return to town. Neither observation supplies a nest position.

In the Bug Stompers rehearsal an identified nest must be on clear, supported floor. The model alternates two synthetic locations, checks body clearance through the arc, and waits for a confirmed effect before advancing. A shared event can interrupt the flight. A landing gives no personal quest receipt. The 0.8-second flight and model gravity are illustrative. There is no jump button or nest target on the live link.

The offline comparison covered 141 matching stage records across 103 full quest keys. Of those stage records, 108 were recorded while still in town and 33 were in Hammerknell. At this checkpoint all 51 distinct instructions in the 21 newest journal saves resolved. Private comparison SHA-256 `52b762760b13f5d9fa46b7cffde0b7264d015a192e3928d85e00a250cd6d8d60`.

### Dark Idolatry and the next assignment

The [two barrel instructions](https://rift.magelo.com/en/quest/308272922/Dark-Idolatry) and [both Corpse Harvester objectives](https://rift.magelo.com/en/quest/1900227420/Corpse-Harvester) matched the observed variant on 1 January 2027. A [linked NPC](https://rift.magelo.com/en/npc/1019599307/Corpse-Harvester) supplies a name. Its spawn and the availability of a prop require current evidence.

On two visits the landing already showed 8/11. For a collection check, look back toward the entrance after passing the arch in the Halls of Knowledge. The **Explosive Barrels** tooltip matched the collection line by the rubble. The tracker named the Mausoleum for the subsequent Death Icons. The collection line was already checked, so the tooltip supplied identity only. A quest point near the observer cannot establish the prop position.

On one visit the group finished just over a second after the last 10/11 progress change. A hunt started roughly half a second after completion and reused the same highlighted area. Combat followed at the observer's position. The other visit led to a different hunt. Clear the old objective, reassess the threat and verify the active instruction before continuing. Avoid starting a timed survey late in a stage. Keep observing health after leaving, including in town.

### Library and Halls of Shaping

Unholy Growths uses the same purple spine objective in two rooms. The exact tracker line selects which room to search. On one Library arrival the initial corridor read Halls of Knowledge. Approaching the doorway made it open. An upright violet spine just beyond it later collapsed and lost its glow as the group progressed. A Cursed Delver attacked at the upper stair. The earlier clear approach did not remain safe.

Stop on the near side to check the opening, prop state and threats before crossing. Aiming at the distant green disk from the doorway carried the observer past the prop and down to the central floor. Align with the middle of the stairs before climbing. A collapsed object, another player's selection or a matching silhouette is insufficient for a fresh interaction. Record any XP independently. The group advanced from zero to five of eight in this sample without a recorded quest finish.

## Approach and safety

Coordinates use XYZ in metres with Y vertical. [Map guidance](IA_MAP_DISCOVERY.md) explains horizontal distance to the edge of the highlighted areas. A marker is a search region. Its elevation may be well above the observed floor. The [offline approach graph](../rift_taxi/ia/approach.py) accepts independently supported directed edges and checks body clearance, stair entry, gates, active obstacles and reach. There is no inferred connection between two surfaces stacked at the same XZ.

- Evaluate all supplied circles. A current local vertical probe can distinguish the player's observed floor from a staircase at the same XZ. Keep the source marker and the witnessed height separate. Reject missing or competing support. This cannot locate an object.
- Static surfaces are checked during construction. Search a room only after a goal, obstacle or passage change. A historical hint can improve a candidate's score by at most 3 m. It cannot bypass a closed door, an unavailable direction, wrong height, missing support or range.
- Treat an opening door and a descending lift as dynamic. Keep a near-side stop. Feed the next waypoint only after the previous motion settles. Distinguish a click intercepted by a player or corpse from no movement, movement away and an unexpected climb. None alone proves a collision.
- At the end of travel, require an independently verified candidate with the correct role and occurrence. A lantern, rubble, pillar, corpse or door on the right tile alone supplies no action. Keep the two-second missing-target stop and the 150-second limit confined to the practice environment.

The synthetic long entrance reflects an observed horizontal separation of about 97.3 m and an 11.75 m drop to the Murdantix marker. All waypoints, solids, actor dimensions, waits, enemy positions, damage and cast timings are fixtures. Other exercises use a short final approach with successive candidates at a shared modeled location. A fresh admission represents a new scene. No live transfer, navmesh, boss kill, timed prop action, recovery or XP farming is demonstrated by those fixtures.

## Reproduce the checks

```powershell
python -B -m unittest discover -s tests -p "test_ia_hammer*.py" -v
python -B -m unittest discover -s tests -p "test_ia_window.py" -v
```

To reproduce a partially completed assignment programmatically, pass counters in original tracker order. A missing count uses the small synthetic default. A full count on first sight cannot manufacture a completion. The available failure fixtures and mixed chains are shown in [the lab tests](../tests/test_ia_hammer_lab.py).

```python
from rift_taxi.ia.hammerknell import CASES
from rift_taxi.ia.hammer_lab import exercise

task = next(c for c in CASES if c.title == "Tomb Scavengers")
result = exercise(task, progress=((16, 16), (3, 4)))
assert result["alreadyDone"] == [1]
assert result["defeated"] == ["Crypt Overseer"]
assert result["gameEvent"] and not result["gameInputSent"]
```

A new live observation needs the current objective, verified arrival, a safe position and the appropriate scope described in [live adventures](LIVE_ADVENTURES.md). Keep all intervention decisions outside passive sampling.
