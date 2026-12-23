-- Run from the repo root with Lua 5.1, or Lupa's lua51 on the installed wheel.
-- This offline harness passes synthetic tables to the same functions that
-- handle RIFT observations. Nothing in this file opens the game or a socket.
local taxi = {}
assert(loadfile("rift_taxi/addon/RiftTaxi/RiftAddon.toc"))()
assert(Identifier == "RiftTaxi" and Email and Environment == "4.4")
assert(table.concat(RunOnStartup, ",") == "objectives.lua,model.lua,combat.lua,client.lua,actions.lua,panel.lua")
local function loadModule(name)
    assert(loadfile("rift_taxi/addon/RiftTaxi/" .. name .. ".lua"))({}, taxi)
end
loadModule("objectives")
loadModule("model")

local function player(id)
    return {id=id, name="Example", zone="z1", shard="World", calling="rogue",
        health=95, healthMax=100, energy=50, coordX=2, coordY=0, coordZ=2}
end
local function quest(id, done, required)
    return {id=id, name="Defend the road", domain="instant", objective={
        [3]={description="Kill the scouts", count=required, countDone=done}}}
end
local function sample(at, who, journal)
    return {at=at, player=who, quests=journal, abilities={}, learned=0}
end
local p = player("u1")
local function observe(at, list, who)
    return taxi.observe(sample(at, who or p, list))
end
local q = quest("q1", 0, 3)
local regular = quest("q2", 0, 2)
regular.domain = nil
assert(observe(1, {regular, q}).quest.id == "q1")
assert(taxi.current.objective.countDone == 0)
assert(not taxi.finish("q2", p, 1.01))
assert(not taxi.finish("q1", player("u2"), 1.02))
assert(observe(2, {quest("q1", 2, 3)}).progress == 2)
assert(observe(3, {quest("q1", 3, 3)}).finished == 0)
assert(taxi.finish("q1", p, 3.05))
assert(not taxi.finish("q1", p, 3.06))
assert(observe(3.1, {regular}).finished == 1)
assert(observe(3.2, {regular}).quest == nil)
assert(observe(3.3, {quest("q1", 1, 3)}, player("u2")).finished == 0)
assert(not taxi.finish("q1", p, 3.4))
assert(not taxi.finish("q1", player("u2"), 55))
assert(observe(56, {quest("q1", 1, 2)}).progress == 0)
assert(observe(56.1, {}).quest == nil)
assert(not taxi.finish("q1", p, 56.2))
local failed = quest("q1", 1, 1)
failed.failed = true
assert(not observe(56.3, {failed}).quest)
assert(not taxi.finish("q1", p, 56.4))
local sparse = {id="q3", name="Escape", domain="instant", objective={
    [5]={description="Free the prisoner"}, [1]={description="Unlock",complete=true}}}
assert(observe(57, {sparse}).objective.description == "Free the prisoner")
assert(observe(57.2, {sparse, q}).ambiguous)
assert(not taxi.finish("q3", p, 57.3))
assert(observe(58, {q}).quest.id == "q1")
taxi.invalidate()
assert(not taxi.finish("q1", p, 58.1))
print("Live quest identity and transitions passed")

-- Synthetic ability names prove the policy isn't keyed to a character,
-- hotbar or calling. RIFT returns legacy id as well as a canonical idNew.
loadModule("combat")
local function attack(id, text)
    return {id=id, name="Example "..id, rangeMax=30, costEnergy=20,
        target="mob", description=text}
end
local bolt = attack("A1", "Deals 123 to 125 Water damage. Awards 1 Combo Point.")
local finisher = attack("A2", "Deals additional damage per Combo Point.\n1 Point: 40 damage\n5 Points: 500 damage")
local splash = attack("A3", "Deals 520 damage to up to 4 enemies.")
local unsafe = attack("A4", "Deals 999 damage.")
unsafe.name = "Example\nsay no"
local function fight()
    local s = sample(61, p, {q})
    s.target = {id="mob", relation="hostile", name="Scout", coordX=10, coordY=0, coordZ=2,
        health=500, healthMax=500, availability="full", zone=p.zone}
    s.abilities = {A1=bolt,A2=finisher,A3=splash,A4=unsafe}
    taxi.observe(s)
    s.slots = taxi.profile(s.abilities)
    return s
end
local s = fight()
assert(#s.slots == 2)
local function pick(state)
    local i = taxi.decide(state)
    return i and state.slots[i].id
end
assert(pick(s) == "A1")
p.combo = 5
assert(pick(s) == "A2")
finisher.currentCooldownRemaining = 0.5
assert(pick(s) == "A1")
p.energy = 1
assert(not pick(s))
p.energy = 50
for key, value in pairs({outOfRange=true,unusable=true,target="other",currentCooldownPaused=true,
        currentCooldownRemaining=1,rangeMax=3,costMana=1}) do
    local old = bolt[key]
    bolt[key] = value
    assert(not pick(s), key)
    bolt[key] = old
end
for key, value in pairs({player=true,pvp=true,health=0,zone="other",relation="friendly",
        availability="partial",name="Unrelated beast",owner=true}) do
    local old = s.target[key]
    s.target[key] = value
    assert(not pick(s), key)
    s.target[key] = old
end
s.casting = true
assert(not pick(s))
s = fight()
s.abilities.A1 = nil
assert(not pick(s))
s = fight()
s.quest = nil
assert(not pick(s))
s = fight()
s.target.name = "Foe"
s.groupTarget = true
assert(pick(s) == "A1")
s.groupTarget = false
assert(not pick(s))
s.player.health = 15
s.groupTarget = true
assert(not pick(s))
s.player.health = 95
assert(not taxi.hit({caster="other",target="mob",damage=7,abilityNew="A1"}, p, 61.13))
assert(taxi.hit({caster=p.id,target="mob",damage=7,abilityNew="A1"}, p, 61.14))
assert(taxi.finish("q1", p, 61.2))
local last = s.log[#s.log]
assert(last.hits == 1 and last.damage == 7 and last.lastAbility == bolt.name)
taxi.invalidate()
assert(observe(63, {}, p).finished == 1, "brief invalidation must not erase receipts")
print("Ability gating and character-specific damage passed")

-- The live Footfalls quest named a family in the plural and two distinct
-- yellow NPCs gave credit. RIFT omits relation for neutrals. Do not relax
-- the exclusions for pets or treat location words as eligible families.
local function encounter(label, name, relation)
    local frame = fight()
    frame.objective = {description=label}
    frame.target.name, frame.target.relation = name, relation
    return frame
end
local kill = "Kill Leatherbacks in Ruinous Passage 9/10"
p.combo, finisher.currentCooldownRemaining = 0, nil
for _, name in ipairs({"Roaming Leatherback","Leatherback Calf","Leatherback"}) do
    local frame = encounter(kill, name)
    assert(pick(frame)=="A1", name.." should qualify before combat")
    frame.target.relation="hostile"
    assert(pick(frame)=="A1")
end
assert(pick(encounter("Defeat the 5 Mountain Drakes near camp 1/5","Mountain Drake"))=="A1")
assert(pick(encounter("Kill 5 wolves in the forest", "Wolf"))=="A1")
for _, name in ipairs({"Leatherback Hunter","Leather","Ruinous Passage","Rotfed Ripjaw",
    "Leatherbacked","Calf","Baby Leatherback Hunter","Leatherback's Master"}) do
    assert(not pick(encounter(kill, name)), name)
end
for _, label in ipairs({"Rescue the Leatherbacks", "Kill scouts near Leatherbacks",
    "Collect Leatherback hides", "Talk to Leatherback", "Kill a Leatherback Hunter",
    "Defend the Leatherback from wolves"}) do
    assert(not pick(encounter(label, "Leatherback")), label)
end
for k, v in pairs({owner="someone",player=true,pvp=true,availability="partial",
        relation="friendly",tagged="other",health=0,zone="elsewhere"}) do
    local frame = encounter(kill,"Leatherback Calf")
    frame.target[k] = v
    frame.groupTarget, frame.attacker = true, true
    assert(not pick(frame), k.." must exclude neutral targeting")
end
local frame = encounter(kill,"Roaming Leatherback")
frame.player.afk = true
assert(not pick(frame))
frame.player.afk = nil
bolt.focusMin, frame.player.focus = 20, 19
assert(not pick(frame))
frame.player.focus = 20
assert(pick(frame)=="A1")
bolt.focusMin, frame.player.focus = nil, nil
bolt.currentCooldownRemaining=2.1
assert(select(2,taxi.decide(frame)):find("2.1",1,true))
bolt.currentCooldownRemaining=nil
frame.target.coordX=50
assert(select(2,taxi.decide(frame)):find("range",1,true))
print("Neutral families, location exclusions and readiness feedback passed")

-- Real damage to the selected objective can arrive before the relation
-- flips or after the final blow has cleared the target. The optional
-- spell ID is evidence for the ability only, never a proxy for the caster.
taxi.invalidate()
frame = encounter(kill, "Leatherback Calf")
local function damage(when, id, name, amt)
    return taxi.hit({caster=p.id,target="mob",damage=amt or 10,abilityNew=id,abilityName=name}, p, when)
end
assert(damage(61.01,nil,"Extra effect"))
assert(damage(61.02,"other","Channel effect"))
assert(damage(61.03,"A1",bolt.name))
assert(damage(61.04,"A1","Mismatched"))
assert(not damage(61.05,"A1",bolt.name,0))
assert(not damage(61.06,"A1",bolt.name,math.huge))
assert(not taxi.hit({caster=p.id,target="other",damage=17},p,61.07))
assert(not taxi.hit({caster="ally",target="mob",damage=17},p,61.08))
assert(frame.contribution.hits==4 and frame.contribution.learnedHits==1)
assert(frame.contribution.lastAbility==nil)
assert(frame.contribution.damage==40 and frame.contribution.learnedDamage==10)
assert(not damage(63,nil,nil))
local invalid = encounter(kill,"Rotfed Ripjaw","hostile")
assert(not damage(61.1,"A1",bolt.name))
assert(not taxi.finish("q1",player("outsider"),61.2))
taxi.invalidate()
local open = sample(65,p,{q})
open.target={id="mob",relation="hostile",availability="full",name="Scout",health=1}
bolt.legacyId = "old-bolt"
open.abilities={A1=bolt}
taxi.observe(open)
local dropped = sample(65.2,p,{q})
dropped.abilities=open.abilities
taxi.observe(dropped)
assert(taxi.hit({caster=p.id,target="mob",ability="old-bolt",damage=11},p,65.22))
assert(dropped.contribution.lastAbility==bolt.name and dropped.contribution.learnedHits==1)
assert(not damage(65.75,"A1",bolt.name), "do not extend a dropped target forever")
assert(taxi.finish(q.id,p,65.8))
assert(dropped.log[#dropped.log].learnedDamage==11)
assert(not damage(65.81,"A1",bolt.name))
bolt.legacyId=nil
taxi.invalidate()
print("Separate damage and spell attribution passed")

-- Exercise the production entry point with a minimal mock of RIFT's
-- event loop. Editing secure bindings under lock fails this harness.
local now, locked = 90, false
local frames, handlers = {}, {}
local methods = {}
for _, k in ipairs({"SetPoint","SetWidth","SetHeight","SetMouseMasking","SetSecureMode",
    "SetBackgroundColor","SetFontColor","SetFontSize","SetLayer"}) do
    methods[k] = function() end
end
function methods:SetText(text) self.text = text end
function methods:SetVisible(visible) self.visible = visible end
function methods:GetVisible() return self.visible end
function methods:EventMacroSet(event, text)
    assert(not locked and event == "click")
    self.macro = text
end
local function make(_, name)
    local f = setmetatable({visible=true}, {__index=methods})
    if name then frames[name] = f end
    return f
end
UIParent = make()
UI = {CreateFrame=make, CreateContext=make}
Event = {UI={Input={Mouse={Left={Click="click"}}}}, Addon={SavedVariables={Load={End="saved"}}},
    System={Update={End="tick"}}, Quest={Complete="complete"}, Combat={Damage="damage"}}
Command = {Event={Attach=function(event, f) handlers[event]=f end}, Slash={Register=function() return {} end}}
local who = player("u3")
who.availability, who.level = "full", 12
local mob = {id="mob", name="Scout", health=80, coordX=8, coordY=0, coordZ=2, availability="full",
    relation="hostile", zone="z1"}
local ids = {player=who.id, ["player.target"]=mob.id}
local learned = {A1=true}
local details = {A1=bolt}
local journal = {q1=true}
Inspect = {
    Shard=function() return {name=who.shard} end,
    System={Secure=function() return locked end},
    Time={Frame=function() return now end},
    Unit={Lookup=function(key) return ids[key] end,
        Detail=function(id) if id == who.id then return who elseif id == "mob" then return mob end end,
        Castbar=function() return nil end},
    Quest={List=function() return journal end, Detail=function() return q end},
    Ability={New={List=function() return learned end,
        Detail=function(id) if type(id)=="table" then return details end return details[id] end}},
}
loadModule("client")
loadModule("actions")
loadModule("panel")
handlers.saved(nil, "RiftTaxi")
local function tick()
    now = now + .25
    handlers.tick()
end
tick()
assert(taxi.current and taxi.current.bound,frames.RiftTaxiLine2.text)
assert(frames.RiftTaxiAction1.macro == "cast Example A1")
assert(frames.RiftTaxiAction5.macro == "stopcasting\nstopattack")
assert(frames.RiftTaxiLine6.text:find("Use 1",1,true))
assert(RiftTaxiJournal.player.id == who.id and RiftTaxiJournal.learned == 1)
locked = true
handlers.damage(nil, {caster=who.id,target=mob.id,damage=25,abilityNew="A1"})
tick()
assert(taxi.current.contribution.damage == 25)
handlers.complete(nil,{q1=true})
journal = {}
tick()
assert(RiftTaxiJournal.completions[1].hits == 1)
journal = {q1=true}
learned = {A2=true}
details = {A2=finisher}
tick()
assert(not taxi.current.bound and frames.RiftTaxiAction1.macro=="cast Example A1")
locked = false
tick()
assert(taxi.current.bound and frames.RiftTaxiAction1.macro=="cast Example A2")
who.id = "u4"
tick()
assert(not taxi.current and not frames.RiftTaxiAction1.visible)
ids.player = who.id
tick()
assert(taxi.current.finished == 0)
assert(RiftTaxiJournal.player.id == "u4")
print("Live interface, rebind, lock and receipt checks passed")

-- The indication circle is not clearance to walk. Track guidance separately
-- from actual quest events and reject a completion from a disappeared quest.
q.objective[3].indicator={{x=5,z=6,radius=2},{x=40,y=15,z=1}}
q.objective[3].description = "Kill the scouts 0/3"
tick()
local mark = taxi.nearest(taxi.current)
assert(mark.distance == 5 and mark.elevation == nil and mark.radius == 2)
assert(RiftTaxiJournal.changes[#RiftTaxiJournal.changes].done == 0)
q.objective[3].countDone=1
q.objective[3].description = "Kill the scouts 1/3"
tick()
assert(taxi.current.progress == 1, "embedded progress labels change with the count")
local n = #RiftTaxiJournal.changes
assert(RiftTaxiJournal.changes[n].done == 1)
assert(RiftTaxiJournal.changes[n-1].done == 0, "no frame aliasing")
tick()
assert(#RiftTaxiJournal.changes == n)
handlers.complete(nil,{q1=true})
journal = {}
tick()
assert(RiftTaxiJournal.completions[1].source=="Event.Quest.Complete")
assert(RiftTaxiJournal.changes[#RiftTaxiJournal.changes].kind=="confirmed")
print("Live indicator and changing objective descriptions passed")

-- A reload must preserve historical confirmations for this same character
-- without rearming a target, counting a new finish or trusting a saved book.
local saved = RiftTaxiJournal
local function reload(previous)
    taxi, frames, handlers = {}, {}, {}
    RiftTaxiJournal = previous
    for _, file in ipairs(RunOnStartup) do loadModule(file:match("^(%a+)%.lua$")) end
    handlers.saved(nil, "RiftTaxi")
    tick()
    assert(taxi.current,frames.RiftTaxiLine2.text)
    return RiftTaxiJournal
end
local restored = reload(saved)
assert(#restored.completions==1 and restored.completions[1].name==q.name)
assert(taxi.current.finished==0 and not taxi.current.quest)
assert(frames.RiftTaxiLine5.text:find("Previous",1,true))
assert(#reload(restored).completions==1, "a second reload duplicated the result")
saved.version=1
saved.completions[2]={id="untrusted", name="No confirmation", source="journal-complete"}
assert(#reload(saved).completions==1)
who.id="u5"
ids.player=who.id
assert(#reload(saved).completions==0)
assert(not frames.RiftTaxiLine5.text:find("Previous",1,true))
who.id="u4"
ids.player=who.id
assert(#reload({version=99,player=who,completions=saved.completions}).completions==0)
assert(#reload({version=2,player=false,completions={false}}).completions==0)
print("Character-local historical receipts passed")

-- Finish immediately after a neutral turns hostile. No extra sample is
-- required to accept the final hit, and the last counter stays at its
-- observed value if the server replaces the quest before a 3/3 sample.
journal, learned, details = {q1=true}, {A1=true}, {A1=bolt}
mob.relation = nil
q.objective[3].countDone, q.objective[3].description = 2,"Kill the scouts 2/3"
ids["player.target.owner"] = "owner"
tick()
assert(not pick(taxi.current))
ids["player.target.owner"]=nil
tick()
assert(pick(taxi.current)=="A1")
handlers.damage(nil,{caster=who.id,target=mob.id,ability="secondary",damage=15})
handlers.complete(nil,{q1=true})
assert(RiftTaxiJournal.completions[1].damage==15)
assert(RiftTaxiJournal.completions[1].learnedHits==0)
assert(RiftTaxiJournal.changes[#RiftTaxiJournal.changes].done==2)
journal={}
tick()
assert(taxi.current.finished==1 and not taxi.current.quest)
print("Production event order and optional effect IDs passed")
