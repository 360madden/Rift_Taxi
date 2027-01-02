-- Run from the repo root with Lua 5.1, or Lupa's lua51 on the installed wheel.
-- This offline harness passes synthetic tables to the same functions that
-- handle RIFT observations. Nothing in this file opens the game or a socket.
local taxi = {}
-- Optional values returned to the installed-wheel Python harness at
-- the end of this chunk. Standalone Lua still runs every assertion.
local samplesForPython = {}
local historyForPython = {}
assert(loadfile("rift_taxi/addon/RiftTaxi/RiftAddon.toc"))()
assert(Identifier == "RiftTaxi" and Email and Environment == "4.4")
assert(table.concat(RunOnStartup, ",") == "objectives.lua,tasks.lua,mapdata.lua,map.lua,model.lua,combat.lua,utility.lua,recovery.lua,experience.lua,client.lua,discovery.lua,survey.lua,actions.lua,link.lua,panel.lua")
local function loadModule(name)
    assert(loadfile("rift_taxi/addon/RiftTaxi/" .. name .. ".lua"))({toc={Version=Version}}, taxi)
end
loadModule("objectives")
loadModule("tasks")
loadModule("mapdata")
loadModule("map")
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
loadModule("utility")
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
-- A finisher with no combo points must not hide the builder failure.
-- Neither a missing recipient nor a rejected ability can become a cast.
do
    local old,combo=bolt.target,p.combo
    p.combo=0
    for key,value in pairs({target="wrong",currentCooldownPaused=true,unusable=true}) do
        local previous=bolt[key]
        bolt[key]=value
        local index,reason=taxi.decide(s)
        local what=({target="target",currentCooldownPaused="paused",unusable="unusable"})[key]
        assert(not index and reason:lower():find(what,1,true),key.." masked by "..reason)
        bolt[key]=previous
    end
    bolt.target=nil
    local index,reason=taxi.decide(s)
    assert(not index and reason:lower():find("target",1,true))
    bolt.target,p.combo=old,combo
end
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
assert(not pick(s), "require a fighting enemy for group assistance")
s.target.combat = true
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
-- Blood on the Roots names a unit and a region with two nouns.
-- Preserve the whole unit name for the blind search and the cast.
do
    local line="Kill Blackroot Treants in Grove of the Ancients"
    local subject=taxi.killSubject({description=line,count=8,countDone=0})
    assert(subject=="blackroot treants" and taxi.searchName(subject)=="blackroot treant")
    assert(pick(encounter(line,"Blackroot Treant","hostile"))=="A1")
    for _,other in ipairs({"Treant","Blackroot","Blackroot Treant Keeper",
            "Blackroot Sapling","Grove of the Ancients","Ancient Treant"}) do
        assert(not pick(encounter(line,other,"hostile")),other)
    end
end
-- The Kingsward journal uses "Track and kill". Tracking alone does
-- not authorize an attack and a required tool still takes precedence.
local huntLabel="0/5: Track and kill Mutant Berserkers"
local huntSubject=taxi.killSubject({description=huntLabel})
assert(huntSubject=="mutant berserkers" and taxi.searchName(huntSubject)=="mutant berserker")
assert(pick(encounter(huntLabel, "Mutant Berserker"))=="A1")
assert(not pick(encounter(huntLabel, "Mutant Berserker Trainer")))
for _,label in ipairs({"Track Mutant Berserkers","Track and free Mutant Berserkers",
        "Track and kill Mutant Berserkers using a trap", "Track and kill Mutant Berserkers with bombs",
        "Collect tracks and kill Mutant Berserkers"}) do
    assert(not pick(encounter(label,"Mutant Berserker")),label)
end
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
-- Keep actual channel values so the paired driver test can consume
-- the UI grid without calling the publisher's packet encoder directly.
function methods:SetBackgroundColor(r,g,b)
    self.rgb=math.floor(255*r+.5)*65536+math.floor(255*g+.5)*256+math.floor(255*b+.5)
end
function methods:SetPoint(anchor,parent,relative,x,y)
    if anchor=="TOPLEFT" and relative=="TOPLEFT" then
        self.left,self.top=(parent.left or 0)+x,(parent.top or 0)+y
    end
end
function methods:SetWidth(width) self.width=width end
function methods:SetHeight(height) self.height=height end
function methods:SetWordwrap(enabled) self.wrap=enabled end
function methods:EventAttach(event,func)
    assert(event=="click" or event=="enter" or event=="leave")
    self[event]=func
end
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
-- On build 1185 Question:GetLoaded stays true with no visible prompt.
-- Do not confuse a loaded object with an interaction.
local question = {GetLoaded=function() return true end}
local interactions={}
UI = {CreateFrame=make, CreateContext=make, Native={Question=question}}
Event = {UI={Input={Mouse={Left={Click="click"},Cursor={In="enter",Out="leave"}}}},
    Unit={Availability={Full="full",Partial="partial",None="none"},Detail={Zone="zone"}},
    Addon={SavedVariables={Load={End="saved"},Save={Begin="saving"}}},Experience={Accumulated="experience"},
    System={Update={End="tick"}}, Quest={Complete="complete"}, Combat={Damage="damage"}}
local slashEvent={}
Command = {Event={Attach=function(event, f) handlers[event]=f end},
    Slash={Register=function(name) assert(name=="rifttaxi") return slashEvent end}}
-- Simulate RIFT's current event callback shape. Capture local console
-- output only. No chat, targeting or spell function is provided here.
local function slash(args)
    local original, out=print,{}
    print=function(text) out[#out+1]=text end
    local ok,err=pcall(handlers[slashEvent],slashEvent,args)
    print=original
    assert(ok,err)
    return table.concat(out,"\n")
end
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
    Time={Frame=function() return now end,Real=function() return now+100 end},
    Unit={Lookup=function(key) return ids[key] end,
        Detail=function(id) if id == who.id then return who elseif id == "mob" then return mob end end,
        Castbar=function() return nil end},
    Quest={List=function() return journal end, Detail=function() return q end},
    Ability={New={List=function() return learned end,
        Detail=function(id) if type(id)=="table" then return details end return details[id] end}},
}
loadModule("recovery")
do
    -- Arrival in a city and surviving a return are different checks.
    -- The tested Plaza shares its zone with the rest of the capital.
    local city=player("returning")
    city.zone,city.locationName="z487C9102D2EA79BE","Tavril Plaza"
    local s=sample(0,city,{})
    s.abilities.home={id="home",name="Soul Recall",
        description="Returns you to your recall point in Sanctum."}
    local function advice() return taxi.recoveryGuide(s,city)[1] end
    assert(advice():find("Alive in Sanctum",1,true),"Plaza credited as away")
    city.zone="unconfirmed"
    assert(advice():find("Wait",1,true),"mixed transfer suggested a second recall")
    city.locationName="Sanctum Watch"
    assert(advice():find("Cast Soul Recall",1,true))
    city.zone="z487C9102D2EA79BE"
    assert(not advice():find("Alive in Sanctum",1,true))
    city.locationName,city.health="Tavril Plaza",0
    assert(advice():find("Respawn",1,true))
    city.health=nil
    assert(advice():find("Wait",1,true))
end
do
    -- Exercise the lost interval between dropping the IA and a death in
    -- town. Use a private instance so no incident leaks into the panel.
    local function rehearsal()
        local api={sameOwner=taxi.sameOwner}
        assert(loadfile("rift_taxi/addon/RiftTaxi/recovery.lua"))({},api)
        local person=player("late")
        person.role,person.locationName,person.zone=1,"Hall","z0000000100000002"
        local activeQuest=quest("q0000000300000004",1,3)
        local function read(at,active)
            local s=sample(at,person,{})
            if active==true then s.quest,s.index=activeQuest,3
            elseif active=="two" then s.ambiguous=true
            elseif active=="ordinary" then s.personal=regular end
            return api.observeRecovery(s,false),s.recoveryGuide
        end
        return person,read
    end
    local original,lines=print,{}
    print=function(text) lines[#lines+1]=text end
    local person,read=rehearsal()
    person.health,person.healthMax=12000,15000
    assert(not read(10,true))
    person.zone,person.locationName,person.coordX="z487C9102D2EA79BE","Tavril Plaza",75
    person.health,person.healthMax=nil,nil
    assert(not read(14) and #lines==0)
    person.health,person.healthMax=87,100
    assert(not read(15))
    person.health=77
    assert(not read(18))
    person.health=0
    local incident,guide=read(25)
    assert(incident and guide and guide[1]:find("Respawn",1,true),"death after IA exit was missed")
    assert(not incident.quest and not incident.slot and incident.down.at==25)
    assert(incident.down.zone==person.zone and incident.down.x==75)
    local prior=assert(incident.afterIA)
    assert(prior.quest=="q0000000300000004" and prior.slot==3 and prior.at==10)
    assert(prior.zone=="z0000000100000002" and prior.x==2 and prior.health==12000 and prior.healthMax==15000)
    assert(incident.returnedHurt.at==15 and incident.returnedHurt.health==87)
    assert(incident.returnedHurt.zone==person.zone and incident.returnedHurt.x==75)
    assert(lines[1]:find("Check health",1,true) and #lines==4,"missing or repeated warning")
    assert(read(26)==incident and #lines==4)
    person.locationName,person.coordX,person.health="Sanctum Watch",40,50
    assert(read(55)==incident and incident.alive.at==55 and not incident.home)
    person.locationName,person.coordX="Sanctum of the Vigil",88
    assert(read(98)==incident and incident.home.x==88)
    assert(incident.down.x==75 and incident.alive.x==40 and incident.afterIA.x==2)
    historyForPython[6]={version=2,at=98,player=player("late"),recovery=incident}
    person.health=0
    local old,stale=read(99)
    assert(old==incident and not stale)
    for _,case in ipairs({"id","name","shard","calling","role","clock","late","two","ordinary"}) do
        local p,step=rehearsal()
        assert(not step(10,case=="ordinary" and "ordinary" or true))
        if case=="late" then
            for i=11,40 do assert(not step(i)) end
        elseif case=="two" then assert(not step(11,"two"))
        elseif case=="clock" then assert(not step(14))
        elseif case~="ordinary" then p[case]="other" end
        p.health=0
        assert(not step(case=="late" and 40.01 or 12),case)
    end
    local p,step=rehearsal()
    assert(not step(1,true))
    p.health=0
    local direct=assert(step(3,true))
    assert(direct.quest=="q0000000300000004" and direct.slot==3 and not direct.afterIA)
    local same,again=rehearsal()
    same.locationName=""
    assert(not again(1,true))
    same.health=0
    local late=assert(again(31))
    assert(late.afterIA and not late.quest and not late.returnedHurt)
    assert(not late.down.location and not late.afterIA.location,"empty location on a transfer")
    print=original
end
loadModule("experience")
loadModule("client")
loadModule("discovery")
loadModule("survey")
loadModule("actions")
Inspect.Interaction=function() return interactions end
loadModule("link")
loadModule("panel")
handlers.saved(nil, "RiftTaxi")
local function tick()
    now = now + .25
    handlers.tick()
end
tick()
assert(taxi.current and taxi.current.bound,frames.RiftTaxiLine2.text)
assert(frames.RiftTaxiAction1.macro == "cast Example A1")
assert(frames.RiftTaxiLine5.text:find("0 DPS (5s)",1,true))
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
q.rewardExperience,q.rewardExperienceGuild=37,500
Inspect.Experience=function() return {accumulated=101,needed=200} end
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
-- One coarse server time at an actual IA event can be archived. Frame
-- time is still the only clock used for freshness and elapsed duration.
local serverReads=0
Inspect.Time.Server=function() serverReads=serverReads+1 return 1782215000 end
handlers.complete(nil,{other=true})
assert(handlers.saving,"missing save boundary")
handlers.saving(nil,"RiftTaxi")
assert(not RiftTaxiJournal.saveXP,"in an IA")
assert(serverReads==0)
handlers.experience(nil,138)
Inspect.Experience=function() return {accumulated=138,needed=200} end
taxi.linkEpoch=765432
handlers.complete(nil,{q1=true})
taxi.linkEpoch=nil
journal = {}
tick()
assert(RiftTaxiJournal.completions[1].source=="Event.Quest.Complete")
do
    local c=RiftTaxiJournal.completions[1]
    assert(c.experience.listed==37 and c.experience.pulses==1)
    assert(c.experience.first.accumulated==101 and c.experience.finish.accumulated==138)
    assert(not c.experience.follow and not c.experience.credit)
    assert(serverReads==1 and c.serverTime==1782215000 and c.addonVersion==Version,
        "missing archive time or add-on version")
    assert(c.linkEpoch==765432, "event must retain the link session at confirmation")
    assert(c.firstStage.done==0 and c.lastStage.done==1 and c.lastStage.total==3,
        "do not fill the last sample with group credit")
    assert(c.lastStage.label=="Kill the scouts 1/3" and c.lastStage.index==3)
    assert(c.lastStage.marker.x==5 and c.lastStage.marker.y==nil and c.lastStage.marker.z==6)
    assert(c.lastStage.feet.x==who.coordX and c.lastStage.feet.y==who.coordY
        and c.lastStage.feet.z==who.coordZ, "record player separately from indicator")
    assert(c.lastStage.feet.x~=c.lastStage.marker.x)
    assert(not c.lastStage.target and not c.lastStage.player and not c.lastStage.x)
    assert(c.lastStage.marker~=RiftTaxiJournal.changes[#RiftTaxiJournal.changes].marker)
end
Inspect.Time.Server=nil
assert(RiftTaxiJournal.changes[#RiftTaxiJournal.changes].kind=="confirmed")
print("Live indicator and changing objective descriptions passed")

-- A reload must preserve historical confirmations for this same character
-- without rearming a target, counting a new finish or trusting a saved book.
for i=1,5 do tick() end
assert(RiftTaxiJournal.completions[1].experience.follow.accumulated==138)
do
    -- One optional read when this add-on is saved outside IA. It must
    -- describe this sample and cannot persist through a failed recheck.
    local book,frame=RiftTaxiJournal,taxi.current
    local raw,reads,details=Inspect.Unit.Detail,0,0
    Inspect.Unit.Detail=function(id)
        details=details+1
        return raw(id)
    end
    Inspect.Time.Server=function() return 1782215006 end
    local function read()
        reads=reads+1
        return {accumulated=142,needed=200,rested=999}
    end
    Inspect.Experience=read
    handlers.saving(nil,"OtherAddon")
    assert(reads==0 and not book.saveXP and details==0)
    handlers.saving(nil,"RiftTaxi")
    local xp=book.saveXP
    assert(xp and xp.accumulated==142 and xp.needed==200 and not xp.rested)
    assert(xp.at==now and xp.serverTime==1782215006 and xp.level==12 and xp.unmentored)
    assert(reads==1 and details==2)
    historyForPython[4]={version=2,at=book.at,player=book.player,saveXP=xp}
    handlers.saving(nil,"OtherAddon")
    assert(book.saveXP==xp)
    Inspect.Time.Server=function() return 1782215066 end
    Inspect.Experience=function() return {accumulated=166,needed=200} end
    handlers.saving(nil,"RiftTaxi")
    historyForPython[5]={version=2,at=book.at,player=book.player,saveXP=book.saveXP}
    Inspect.Experience=read
    local function refused()
        book.saveXP=xp
        handlers.saving(nil,"RiftTaxi")
        assert(not book.saveXP and taxi.current==frame and RiftTaxiJournal==book)
        assert(book.completions[1].experience.follow.accumulated==138)
    end
    who.mentoring=true
    refused()
    who.mentoring=nil
    who.level=65
    refused()
    who.level=12
    who.zone="transition"
    refused()
    who.zone="z1"
    who.availability="partial"
    refused()
    who.availability="full"
    local t=now
    now=t+.36
    refused()
    now=t-.01
    refused()
    now=t
    assert(reads==1)
    Inspect.Experience=function() error("unavailable") end
    refused()
    Inspect.Experience=function() who.mentoring=true return read() end
    refused()
    who.mentoring=nil
    Inspect.Experience=function() who.shard="elsewhere" return read() end
    refused()
    who.shard="World"
    Inspect.Experience=function() return {accumulated=201,needed=200} end
    refused()
    Inspect.Experience=read
    Inspect.Time.Server=function() error("clock unavailable") end
    refused()
    Inspect.Time.Server=nil
    refused()
    Inspect.Unit.Detail=raw
    book.saveXP=xp
end
-- Subsequent checks run without either optional capability.
Inspect.Experience,Event.Experience,q.rewardExperience,q.rewardExperienceGuild=nil,nil,nil,nil
local saved = RiftTaxiJournal
local function reload(previous)
    taxi, frames, handlers = {}, {}, {}
    RiftTaxiJournal = previous
    for _, file in ipairs(RunOnStartup) do loadModule(file:match("^(%a+)%.lua$")) end
    handlers.saved(nil, "RiftTaxi")
    if previous and previous.saveXP then error("old bar survived a fresh load") end
    tick()
    assert(taxi.current,frames.RiftTaxiLine2.text)
    return RiftTaxiJournal
end
local restored = reload(saved)
assert(not restored.saveXP)
Event.Addon.SavedVariables.Save=nil -- optional event missing on later reloads
assert(#restored.completions==1 and restored.completions[1].name==q.name)
assert(restored.completions[1].lastStage.done==1 and restored.completions[1].firstStage.done==0)
assert(restored.completions[1].serverTime==1782215000 and restored.completions[1].addonVersion==Version)
assert(restored.completions[1].linkEpoch==765432 and not taxi.linkEpoch)
assert(restored.completions[1].experience.pulses==1)
assert(restored.completions[1].experience.follow.accumulated==138)
assert(restored.completions[1].experience.first~=saved.completions[1].experience.first)
assert(restored.completions[1].lastStage~=saved.completions[1].lastStage)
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
do
    -- A bad optional clock or injected nested fields cannot erase a valid
    -- historical receipt or import controls. The live counter stays zero.
    local c=saved.completions[1]
    c.serverTime=-1
    c.firstStage.index={}
    c.experience.finish.at=c.at+1
    c.lastStage.target="other-player"
    c.lastStage.marker.extra="other-player"
    c.lastStage.feet.id="other-player"
    local safe=reload(saved).completions[1]
    assert(safe and not safe.serverTime and not safe.firstStage and not safe.lastStage.target)
    assert(not safe.experience)
    assert(not safe.lastStage.marker.extra and not safe.lastStage.feet.id and taxi.current.finished==0)
    -- Keep the latest 128 events without allowing a reload to manufacture
    -- a new finish. Personal turn-ins remain entirely separate.
    local model={}
    for _,file in ipairs({"objectives","tasks","mapdata","map","model"}) do
        assert(loadfile("rift_taxi/addon/RiftTaxi/"..file..".lua"))({},model)
    end
    local who=player("retained")
    who.zone="z0000000000000001"
    local state
    for i=1,131 do
        local key=string.format("q%016x",i)
        local task=quest(key,0,3)
        task.objective[3].indicator={{x=i+10,z=6,radius=2}}
        who.coordX=i
        state=model.observe(sample(i,who,{task}))
        local arrived=player(who.id)
        arrived.zone,arrived.coordX=who.zone,i+1
        assert(model.finish(key,arrived,i+.1))
        -- Exercise a populated XP history at the same time as the
        -- largest completion and placement rings. No ceiling adjustments.
        state.log[#state.log].experience={listed=5,pulses=1,
            first={at=i,accumulated=100,needed=200},prior={at=i+.05,accumulated=102,needed=200},
            finish={at=i+.1,accumulated=107,needed=200},follow={at=i+1.7,accumulated=115,needed=200},
            overlap=true}
    end
    assert(#state.log==128 and state.log[1].id=="q0000000000000004" and state.log[128].id=="q0000000000000083")
    local many=reload({version=2,player=saved.player,completions=state.log})
    assert(#many.completions==128 and many.completions[1].id==state.log[1].id and taxi.current.finished==0)
    -- Model only the saved table syntax here. The wheel check must
    -- parse the result without evaluating any of it as Lua code.
    local function literal(value)
        if type(value)=="string" then return string.format("%q",value) end
        if type(value)~="table" then return tostring(value) end
        local parts={}
        for i,v in ipairs(value) do parts[i]=literal(v) end
        for k,v in pairs(value) do
            if type(k)=="string" then parts[#parts+1]=k.."="..literal(v) end
        end
        return "{"..table.concat(parts,",").."}"
    end
    historyForPython[1]="RiftTaxiJournal="..literal({version=2,player=who,
        completions=state.log,changes=state.changes})
    historyForPython[2]="RiftTaxiJournal="..literal({version=2,player=who,
        completions=many.completions,changes={}})
    for i=4,6 do historyForPython[i]="RiftTaxiJournal="..literal(historyForPython[i]) end
    -- Both rings full and every layout replaced. Bound duplicate geometry
    -- across all changes so the offline inert reader still accepts the save.
    for i=1,384 do
        local task=quest("q000000000000feed",0,3)
        local areas={}
        for j=1,32 do areas[j]={x=i*.99+j*25,y=10,z=i*.4+j,radius=25} end
        task.objective[3].indicator=areas
        state=model.observe(sample(132+i*.1,who,{task}))
        assert(state.map.count==32)
    end
    local copies=0
    for _,v in ipairs(state.changes) do
        copies=copies+(v.areas and #v.areas or 0)
        assert(v.areaCount==32 and v.marker and (v.areas or v.areasLimited))
    end
    assert(copies<=1024 and state.changes[1].areasLimited and #state.changes[192].areas==32)
    historyForPython[3]="RiftTaxiJournal="..literal({version=2,player=who,
        completions=state.log,changes=state.changes})
    who.coordX=2
    -- A target can disappear before the finish. Retain the place it was
    -- seen with its actual role. No unit ID is needed after the session.
    local frame=sample(200,who,{quest("objective",0,2)})
    frame.target={id="mobile",relation="hostile",name="Scout",zone=who.zone,health=3,
        availability="full",coordX=17,coordY=3,coordZ=-9}
    model.observe(frame)
    assert(frame.changes[#frame.changes].unit.x==17)
    frame.target.coordX=888
    local closing=sample(200.2,who,{quest("objective",1,2)})
    model.observe(closing)
    local gone=sample(200.4,who,{quest("objective",2,2)})
    model.observe(gone)
    local eventPlayer=player("retained")
    eventPlayer.coordX,eventPlayer.zone=42,who.zone
    assert(model.finish("objective",eventPlayer,200.5))
    local entry=closing.log[#closing.log]
    assert(entry.firstStage.unit.x==17 and entry.firstStage.unit.z==-9 and not entry.firstStage.unit.id)
    assert(entry.firstStage.unit.role=="objective" and not entry.lastStage.unit)
    assert(entry.firstStage.feet.x==2 and not entry.firstStage.marker)
    assert(entry.lastStage.feet.x==2 and entry.finishFeet.x==42)
    assert(entry.lastStage.done==1,"last observed open stage, not the completion counter")
    reload(nil)
end
print("Character-local historical receipts passed")

-- No selected unit. Show the boundary distance, real center, and a
-- separate advisory site. An active target must keep its own instruction.
do
    local o=q.objective[3]
    local old=o.indicator
    local a={x=132,z=2,radius=105,leads={{x=32,z=2,source="map"}}}
    taxi.mapData.z1={ground={},quests={q1={[3]={["Kill the scouts #/#"]={[3]={a}}}}}}
    o.indicator={{x=52,z=2,radius=10},{x=132,z=2,radius=105}}
    learned,details={A1=true},{A1=bolt}
    journal={q1=true}
    ids["player.target"]=nil
    tick()
    assert(frames.RiftTaxiDistance.text=="25 m to edge",frames.RiftTaxiDistance.text)
    local status=slash("status")
    assert(status:find("Area 2/2",1,true) and status:find("132, 2",1,true))
    assert(frames.RiftTaxiLine6.text:find("Historical",1,true) and status:find("32, 2",1,true))
    local comparison=slash("map")
    assert(comparison:find("Area 1/2",1,true) and comparison:find("52, 2",1,true))
    assert(comparison:find("Area 2/2",1,true) and comparison:find("25 m",1,true))
    assert(comparison:find("Historical",1,true) and comparison:find("32, 2",1,true))
    now=now+.36
    assert(slash("map"):find("fresh",1,true),"map leaked a stale position")
    who.coordX=33
    tick()
    assert(frames.RiftTaxiDistance.text=="Inside 2/2")
    who.coordX=2
    ids["player.target"]=mob.id
    tick()
    assert(not frames.RiftTaxiLine6.text:find("Historical",1,true))
    o.indicator=old
    reload(nil)
end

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

-- A personal journal can have several live named targets at once. Track the
-- selected unfinished enemy, then the next open step after it disappears.
-- A complete bit may still expose a turn-in indicator until the NPC handoff.
local mission={id="local1",name="Patrol",watch=true,objective={
    [1]={description="Kill Bile",indicator={{x=30,z=30}}},
    [3]={description="Kill Scald",indicator={{x=20,z=20}}},
    [5]={description="Kill Welt",complete=true}}}
local lookup={local1=mission,q1=q}
Inspect.Quest.Detail=function(id) return lookup[id] end
journal={local1=true}
mob.name="Unrelated"
tick()
assert(not taxi.current.personal and not taxi.current.bound)
mob.name="Scald"
tick()
assert(taxi.current.personal and taxi.current.personal.id=="local1")
assert(taxi.current.index==3 and pick(taxi.current)=="A1")
assert(taxi.nearest(taxi.current).x==20)
assert(taxi.current.bound and frames.RiftTaxiLine3.text:find("Patrol",1,true))
mission.objective[3].complete=true
ids["player.target"]=nil
tick()
assert(taxi.current.index==1 and not pick(taxi.current))
mission.track=true
mission.objective[1].complete=true
mission.objective[6]={description="Bring the report to camp",indicator={{x=29,z=22}}}
mission.complete=true
tick()
assert(taxi.current.personal.complete and taxi.current.index==6)
assert(taxi.nearest(taxi.current).x==29 and not taxi.current.bound)
assert(#RiftTaxiJournal.turnIns==0)
local iaCount=taxi.current.finished
handlers.complete(nil,{local1=true})
handlers.complete(nil,{local1=true})
tick()
assert(#RiftTaxiJournal.turnIns==1 and taxi.current.finished==iaCount)
assert(not taxi.current.personal and not taxi.current.bound)
journal={}
tick()
mission.complete,mission.objective[1].complete=nil,nil
mission.objective[6]=nil
mob.name="Bile"
ids["player.target"]=mob.id
journal={local1=true,q1=true}
tick()
assert(taxi.current.quest and taxi.current.quest.id==q.id and not taxi.current.personal)
journal={local1=true}
tick()
assert(taxi.current.personal and not taxi.current.quest)
journal.q1=true
tick()
assert(taxi.current.quest.id==q.id and not taxi.current.personal)
assert(not pick(taxi.current) and not taxi.finish("local1", who, now))
assert(#RiftTaxiJournal.turnIns==1)
print("Personal objectives, delayed turn-ins and IA priority passed")

-- Simulate a crowded public area. The optional unit listing can be missing
-- or partial, and a nearby player, owned pet and enemy with no objective
-- match must never become a cast recommendation. Addressed by unit ID only.
local function visible(id,name,x)
    return {id=id,name=name,availability="full",health=100,coordX=x,coordY=0,coordZ=2,zone="z1"}
end
local seen={near=visible("near","Roaming Scout",10),far=visible("far","Scout",20),
    pet=visible("pet","Scout",5), stranger=visible("stranger","Scout",3),
    other=visible("other","Charger",2),partial=visible("partial","Scout",4)}
seen.stranger.player=true
seen.partial.availability="partial"
local reads=0
local unitDetail=Inspect.Unit.Detail
Inspect.Unit.Detail=function(id)
    if type(id)=="table" then
        reads=reads+1
        local out={}
        for key in pairs(id) do out[key]=seen[key] end
        return out
    end
    return seen[id] or unitDetail(id)
end
Inspect.Unit.List=function() return {near=false,far=false,pet="group01.pet",stranger=false,other=false,partial=false} end
ids["group01.pet.owner"]="member"
ids["player.target"]=nil
journal={q1=true}
now=now+.75 -- first scan after the optional list became available
tick()
assert(frames.RiftTaxiLine6.text:find("Roaming Scout",1,true))
assert(not pick(taxi.current) and not taxi.current.target)
local scans=reads
tick()
assert(scans==reads, "guard against scanning the whole client on every frame")
-- Exercise the actual opt-in boundary. This study must never double the
-- active scan, arm a binding or discard the critical observation on error.
do
    assert(not RiftTaxiJournal.discovery)
    assert(slash("survey on"):find("hide",1,true),"survey should require hidden panel")
    slash("hide")
    tick()
    -- Inspect the same passive name the observer would use. Checking it
    -- must cost no list, detail batch, event subscription or study window.
    local original,readCount,listing=q.objective[3].description,reads,Inspect.Unit.List
    local listCalls=0
    Inspect.Unit.List=function() listCalls=listCalls+1 return listing() end
    -- A preview and start at a reviewed hub consume no survey clock.
    -- Ordinary display returns immediately after leaving that scene.
    taxi.mapData[who.zone]={quests={},ground={},departures={{x=who.coordX,y=who.coordY,z=who.coordZ}}}
    local indicators=q.objective[3].indicator
    q.objective[3].indicator={{x=4200,z=700,radius=55}}
    tick()
    assert(slash("survey check"):find("departure") and slash("survey on"):find("Timer off"))
    slash("show")
    tick()
    assert(frames.RiftTaxiLine6.text:find("travel prompt",1,true) and not frames.RiftTaxiAction1.visible)
    assert(not handlers.full and not RiftTaxiJournal.discovery and listCalls==0)
    slash("hide")
    taxi.mapData[who.zone]=nil
    q.objective[3].indicator=indicators
    -- Request a single local notice while in town. A checked first slot can
    -- appear open for one frame while the tool instruction is loading.
    do
        local hp,role,prior=who.health,who.role,journal
        who.health,who.role,journal=who.healthMax,1,{}
        tick()
        local notice=slash("survey alert")
        assert(notice:find("300",1,true) and notice:find("Timer off",1,true),notice)
        local outputs,write={},print
        print=function(line) outputs[#outputs+1]=line end
        local barrel={description="Collect an Explosive Barrel",indicator={{x=4,z=4,radius=20}}}
        lookup.preview={id="preview",name="Dark Idolatry",domain="instant",objective={[1]=barrel}}
        journal={preview=true}
        tick()
        tick()
        tick()
        assert(#outputs==0,"departure mistaken for arrival without a private map")
        local origin=who.zone
        who.zone="away"
        tick()
        barrel.complete=true
        tick()
        tick()
        assert(#outputs==0)
        barrel.complete=nil
        tick()
        tick()
        assert(#outputs==0,"one frame or a pair of samples is insufficient")
        tick()
        assert(#outputs==1 and outputs[1]:find("survey ready",1,true)
            and outputs[1]:find("Dark Idolatry",1,true) and outputs[1]:find("explosive barrel",1,true))
        tick()
        assert(#outputs==1 and not handlers.full and not RiftTaxiJournal.discovery)
        assert(listCalls==0 and reads==readCount and not taxi.linkEpoch)
        print=write
        barrel.complete=true
        tick()
        barrel.complete=nil
        tick()
        assert(slash("survey here"):find("Timer off",1,true),"stale preview authorized a different scene")
        assert(not handlers.full and not RiftTaxiJournal.discovery and listCalls==0)
        who.zone=origin
        lookup.preview,who.health,who.role,journal=nil,hp,role,prior
        tick()
    end
    q.objective[3].description="Light Lamps so Harbor Keepers can guide returning ships through the eastern channel 2/3"
    tick()
    local ready=slash("survey check")
    assert(ready:find("ready",1,true) and ready:find("lamps",1,true) and not ready:find("keepers",1,true),ready)
    tick()
    assert(not RiftTaxiJournal.discovery and not handlers.full and slash("survey"):find("survey off",1,true))
    -- A change after the check must be re-evaluated at start. A travel
    -- instruction can still be journaled but cannot seed a unit scan.
    q.objective[3].description="Go to camp"
    tick()
    assert(slash("survey on"):find("marker",1,true))
    q.objective[3].description="Use the bell on Scouts"
    tick()
    assert(slash("survey check"):find("need_tool",1,true))
    assert(slash("survey on"):find("need_tool",1,true))
    journal={}
    tick()
    assert(slash("survey on"):find("open IA",1,true))
    tick()
    assert(not handlers.full and not RiftTaxiJournal.discovery and reads==readCount and listCalls==0)
    q.objective[3].description,journal,Inspect.Unit.List=original,{q1=true},listing
    tick()
    local started=slash("survey on")
    assert(started:find("survey on",1,true) and started:find("scouts",1,true),started)
    tick()
    local log=RiftTaxiJournal.discovery
    assert(log.stats.lists==1 and log.stats.batches==0,"roster and detail reads shared a frame")
    tick()
    assert(log and log.version==1 and log.stats.rows==6 and log.counts.candidate==2)
    assert(log.zoneEvents and handlers.zone)
    handlers.zone(nil,{unrelated=who.zone})
    assert(log.stats.rows==6 and not log.stages[1].zoneRetry)
    assert(not taxi.linkEpoch and not taxi.current.nearby and not taxi.current.bound)
    handlers.full(nil,{far=false,near=false})
    handlers.partial(nil,{near=false})
    tick()
    assert(log.stats.rows==7 and log.stats.batches==2,"availability event lost")
    handlers.full(nil,{near=false})
    handlers.none(nil,{near=false})
    tick()
    assert(log.stats.rows==7)
    assert(slash("survey"):find("7 rows",1,true))
    local old=taxi.reviewUnit
    taxi.reviewUnit=function() error("optional observer failed") end
    handlers.full(nil,{far=false})
    tick()
    assert(taxi.current and taxi.current.player.id==who.id and not taxi.linkEpoch)
    assert(slash("survey"):find("survey off",1,true))
    taxi.reviewUnit=old
    local n=reads
    handlers.full(nil,{far=false})
    tick()
    assert(n==reads and RiftTaxiJournal.discovery==log)
    assert(log.stop=="error","optional failure needs a distinct receipt")
    -- A refused replacement must not erase the previous study.
    q.objective[3].description="Go to camp"
    tick()
    assert(slash("survey on"):find("marker",1,true))
    q.objective[3].description=original
    tick()
    assert(RiftTaxiJournal.discovery==log and reads==n and slash("survey"):find("survey off",1,true))

    -- Visually named units can still yield no eligible names. Account for
    -- each requested ID exactly once, without requesting a second detail.
    do
        local prior,probe=seen,taxi.newSurvey(16)
        seen={bad=false,noId={name="Scout"},wrongId=visible("different","Scout",2),
            stranger=prior.stranger,partial=prior.partial,other=prior.other,
            noZone=visible("noZone","Scout",3),elsewhere=visible("elsewhere","Scout",3),
            blank=visible("blank","",4),unknown=visible("unknown",nil,5)}
        seen.noZone.zone,seen.elsewhere.zone,seen.unknown.zone=nil,"z2","z2"
        local calls=0
        Inspect.Unit.List=function()
            calls=calls+1
            local list={absent=false}
            for id in pairs(seen) do list[id]=false end
            return list
        end
        probe:update(taxi.current,now)
        local stage,count=probe.book.stages[1],probe.book.counts
        assert(reads==n+1 and calls==1 and probe.stats.rows==11 and probe.stats.batches==1)
        assert(count.missing==4 and count.zone==3 and count.player==1 and count.partial==1)
        assert(stage.named==1 and stage.partial==1 and stage.positioned==2 and #probe.book.rows==0)
        local d=assert(stage.detail,"no breakdown of missing or cross-zone detail")
        assert(d.noDetail==1 and d.invalidDetail==1 and d.noID==1 and d.wrongID==1)
        assert(d.noZone==1 and d.wrongZone==2 and d.namedNoZone==1 and d.namedWrongZone==1)
        assert(d.player==1 and d.unnamed==1)
        -- Invalidate the scene while List is rate limited. No detail or
        -- diagnostic survives into the replacement scene.
        probe:update(nil,now)
        probe:update(taxi.current,now)
        local nextStage=probe.book.stages[2]
        assert(nextStage.rows==0 and nextStage.detail~=d and stage.rows==11)
        for k,v in pairs(d) do assert(type(v)=="number" and nextStage.detail[k]==0) end
        assert(reads==n+1 and calls==1 and not taxi.linkEpoch and RiftTaxiJournal.discovery==log)
        seen,Inspect.Unit.List=prior,listing
    end

    -- The approved observation interval is defined by elapsed real time,
    -- including periods with no updates. An event can arrive before the
    -- first frame after a pause. It must not reopen or extend the window.
    local real=Inspect.Time.Real
    local wall=9100
    Inspect.Time.Real=function() return wall end
    assert(slash("survey on"):find("survey on",1,true))
    tick()
    local timed=RiftTaxiJournal.discovery
    assert(timed.events and timed.stats.windowSeconds==60)
    assert(timed.addonVersion==Version and timed.stages[1].observer.first.elapsedMs==0)
    local opening=timed.stages[1].observer.first
    assert(opening.x==who.coordX and opening.y==who.coordY and opening.z==who.coordZ)
    wall=9159.99
    assert(slash("survey on"):find("survey on",1,true))
    handlers.full(nil,{far=false})
    tick()
    local before,events=reads,timed.stats.events
    wall=9160
    handlers.full(nil,{near=false})
    tick()
    assert(slash("survey"):find("survey off",1,true),"60-second survey remained active")
    assert(reads==before and timed.stats.events==events)
    assert(timed.stop=="time_limit" and timed.stats.elapsed==60)
    local ending=timed.stages[#timed.stages].observer
    local final=ending.last or ending.first
    assert(final.elapsedMs>=59989 and final.elapsedMs<60000)
    assert(opening.elapsedMs==0 and final~=opening)
    assert(RiftTaxiJournal.discovery==timed and not taxi.current.bound and not taxi.linkEpoch)
    assert(slash("survey on"):find("survey on",1,true))
    tick()
    local interrupted=RiftTaxiJournal.discovery
    before=reads
    wall=9159.99
    tick()
    assert(interrupted.stop=="clock" and before==reads and taxi.current)
    Inspect.Time.Real=nil
    assert(slash("survey on"):find("clock",1,true),"missing clock is not a bounded session")
    Inspect.Time.Real=real
    -- A boss can damage a passive observer before the combat flag.
    -- Start from the command's fresh health, even on the first partial tick.
    do
        local hp,max,n=who.health,who.healthMax,reads
        local list=Inspect.Quest.List
        who.health,who.healthMax=100,100
        tick()
        who.health=88
        assert(slash("survey on"):find("survey on",1,true))
        local loss=RiftTaxiJournal.discovery
        Inspect.Quest.List=function() return nil end
        who.health=68
        tick()
        Inspect.Quest.List=list
        assert(loss.stop=="health_loss","health fell before the combat flag")
        local point=assert(loss.interruption)
        assert(point.previousHealth==88 and point.health==68 and point.healthMax==100)
        assert(point.zone==who.zone and point.x==who.coordX)
        assert(reads==n and loss.stats.lists==0 and loss.stats.elapsed>0 and loss.stats.elapsed<60)
        who.combat=true
        tick()
        who.combat=nil
        assert(loss.stop=="health_loss" and reads==n)

        -- Scaling can lower both numbers without damage. Healing raises
        -- the comparison point. Use the second player read as well.
        tick()
        assert(slash("survey on"):find("survey on",1,true))
        local scaled=RiftTaxiJournal.discovery
        who.health,who.healthMax=35,50
        tick()
        who.health=45
        tick()
        assert(not scaled.stop)
        local reader,seen=taxi.player,0
        taxi.player=function()
            seen=seen+1
            local p=reader()
            if seen==2 then p.health=40 end
            return p
        end
        tick()
        taxi.player=reader
        assert(seen==2 and scaled.stop=="health_loss")
        assert(scaled.interruption.previousHealth==45 and scaled.interruption.health==40)

        -- A simultaneous flag takes precedence. An exact deadline beats both.
        assert(slash("survey on"):find("survey on",1,true))
        who.health,who.combat=39,true
        tick()
        assert(RiftTaxiJournal.discovery.stop=="combat" and not RiftTaxiJournal.discovery.interruption.previousHealth)
        who.combat=nil
        tick()
        Inspect.Time.Real=function() return wall end
        assert(slash("survey on"):find("survey on",1,true))
        wall,who.health=wall+60,32
        tick()
        Inspect.Time.Real=real
        assert(RiftTaxiJournal.discovery.stop=="time_limit" and not RiftTaxiJournal.discovery.interruption)
        who.health,who.healthMax=hp,max
        tick()
    end
    -- A quiet slope is no guarantee the next patrol will miss it. Stop on
    -- the first observed combat sample. Never queue work while fighting,
    -- resurrect the minute after combat, or replace a saved stop on death.
    do
        local oldHP,oldMax,oldZone,oldLocation,oldX=who.health,who.healthMax,who.zone,who.locationName,who.coordX
        local oldDetails,oldLearned=details,learned
        local recall={id="Home",name="Soul Recall",castingTime=8,cooldown=3600,
            description="Returns you to your recall point in Sanctum. You may speak to a Porticulum Master."}
        details,learned={A1=bolt,Home=recall},{A1=true,Home=true}
        who.locationName="Forest"
        tick()
        local messages,originalPrint={},print
        print=function(text) messages[#messages+1]=text end
        assert(slash("survey on"):find("survey on",1,true))
        tick()
        local danger=RiftTaxiJournal.discovery
        local n=reads
        who.combat,locked=true,true
        tick()
        assert(danger.stop=="combat","survey failed to end at the first patrol")
        local elapsed=danger.stats.elapsed
        assert(elapsed>0 and elapsed<60 and reads==n and not taxi.linkEpoch)
        assert(danger.interruption.health==oldHP and danger.interruption.zone==oldZone)
        assert(danger.interruption.x==oldX and danger.interruption.y==who.coordY)
        assert(#messages==1 and messages[1]:find("combat",1,true))
        handlers.full(nil,{far=false})
        tick()
        assert(#messages==1 and reads==n and danger.stats.elapsed==elapsed)
        who.health=0
        tick()
        local record=assert(RiftTaxiJournal.recovery)
        assert(record.down.x==oldX and record.down.zone==oldZone and record.down.health==0)
        assert(danger.stop=="combat" and not taxi.current.bound)
        local guide=slash("recovery")
        for _,word in ipairs({"Respawn","Return to Graveyard","Messenger of the Vigil","Resurrect me","Resurrect"}) do
            assert(guide:find(word,1,true),guide)
        end
        local announcements=#messages
        tick()
        assert(#messages==announcements and announcements>1,"repeated or missing graveyard guidance")
        local angel=visible("angel","Messenger of the Vigil",oldX)
        seen.angel,ids["player.target"]=angel,angel.id
        tick()
        assert(slash("recovery"):find("Resurrect me",1,true))
        assert(frames.RiftTaxiLine6.text:find("Resurrect me",1,true),"angel step not recognized")
        angel.player=true
        tick()
        assert(not frames.RiftTaxiLine6.text:find("Resurrect me",1,true))
        seen.angel,ids["player.target"]=nil,nil
        assert(not slash("survey on"):find("survey on",1,true))
        locked,who.combat=false,nil
        who.zone,who.coordX,who.locationName="grave",30,"Graveyard"
        tick()
        assert(record.down.zone==oldZone and not record.alive)
        -- A live health change between ticks invalidates any old instruction.
        who.health=35
        assert(not slash("recovery"):find("Resurrect",1,true))
        recall.unusable=true
        tick()
        assert(record.alive.x==30 and record.alive.zone=="grave")
        assert(not slash("recovery"):find("Cast Soul Recall",1,true))
        recall.unusable,recall.currentCooldownRemaining=nil,120
        tick()
        assert(not slash("recovery"):find("Cast Soul Recall",1,true))
        recall.currentCooldownRemaining=nil
        local good=recall.description
        recall.description="Returns you to your recall point in Meridian."
        tick()
        assert(not slash("recovery"):find("Cast Soul Recall",1,true))
        recall.description=good
        tick()
        assert(slash("recovery"):find("Cast Soul Recall",1,true))
        who.combat=true
        tick()
        assert(not slash("recovery"):find("Cast Soul Recall",1,true))
        who.combat=nil
        -- A zone is shared by towns and field sites. A city label, not
        -- the zone alone or an open return prompt, verifies arrival.
        who.zone,who.coordX,who.locationName=oldZone,75,"Forest"
        tick()
        assert(not record.home and slash("recovery"):find("Cast Soul Recall",1,true))
        who.locationName="Sanctum of the Vigil"
        assert(not slash("recovery"):find("Cast Soul Recall",1,true))
        tick()
        local home=slash("recovery")
        assert(home:find("Alive in Sanctum",1,true) and not home:find("Cast Soul Recall",1,true),home)
        assert(record.home.x==75 and record.down.x==oldX and record.alive.x==30)
        assert(record.down.at<record.alive.at and record.alive.at<record.home.at)
        assert(record.down.location=="Forest" and record.home.location=="Sanctum of the Vigil")
        assert(record.quest==q.id and record.slot==3)
        assert(record.down.zone==record.home.zone and record.down.x~=record.home.x)
        assert(danger.stats.elapsed==elapsed and reads==n and RiftTaxiJournal.discovery==danger)
        assert(not taxi.linkEpoch and not frames.RiftTaxiLive.visible)
        -- A direct lethal hit can arrive without a preceding combat tick.
        -- No target, missing maximum or stalled preflight may impersonate death.
        who.locationName,who.coordX,who.health="Field",oldX,oldHP
        tick()
        who.health=0
        assert(not slash("survey on"):find("survey on",1,true),"start re-used healthy frame")
        who.health=oldHP
        tick()
        assert(slash("survey on"):find("survey on",1,true))
        who.health,who.healthMax=0,nil
        tick()
        assert(RiftTaxiJournal.recovery==record and not slash("recovery"):find("Resurrect",1,true))
        who.healthMax=oldMax
        tick()
        assert(RiftTaxiJournal.discovery.stop=="player_down")
        assert(RiftTaxiJournal.discovery.interruption.health==0)
        assert(RiftTaxiJournal.recovery~=record and not RiftTaxiJournal.recovery.home)
        assert(not slash("survey check"):find("ready",1,true))
        who.health,who.locationName=oldHP,"Sanctum"
        tick()
        assert(slash("recovery"):find("Alive in Sanctum",1,true))
        -- Damage and combat must not rely on a successful objective or
        -- ability read. The current player is available before the book.
        who.locationName="Forest"
        tick()
        assert(slash("survey on"):find("survey on",1,true))
        tick()
        local gap=RiftTaxiJournal.discovery
        local book=Inspect.Ability.New.List
        Inspect.Ability.New.List=function() return nil end
        who.combat=true
        tick()
        assert(gap.stop=="combat","a missing spellbook concealed the patrol")
        assert(not taxi.current and not taxi.linkEpoch)
        who.health,who.combat,who.locationName=0,nil,"Graveyard"
        tick()
        assert(slash("recovery"):find("Return to Graveyard",1,true))
        who.health,who.locationName=oldHP,"Sanctum"
        assert(slash("recovery"):find("Alive in Sanctum",1,true))
        Inspect.Ability.New.List=book
        tick()
        -- Missing HP and mismatched before/after samples cannot produce
        -- a resurrection or recall instruction by borrowing the last tick.
        local playerReader=taxi.player
        local calls=0
        taxi.player=function()
            calls=calls+1
            local p=playerReader()
            if calls==1 then p.health=0 end
            return p
        end
        tick()
        assert(not taxi.current,"a torn life transition reached the display")
        taxi.player=playerReader
        tick()
        assert(not taxi.linkEpoch)
        -- Crash recovery and manual control must not inherit death from
        -- a different avatar or continue issuing advice after arrival.
        who.health,who.locationName=0,"Forest"
        tick()
        -- Exercise the identity boundary directly. Keep this synthetic
        -- actor out of the separate quest history used by later tests.
        local other=sample(now,player("different"),{})
        assert(not taxi.observeRecovery(other,false) and not other.recoveryGuide)
        who.health=oldHP
        tick()
        assert(not RiftTaxiJournal.recovery and not taxi.current.recoveryGuide)
        print=originalPrint
        who.locationName,details,learned=oldLocation,oldDetails,oldLearned
        tick()
        print("Passive combat cutoff and live graveyard, resurrection and home checks passed")
    end
    assert(slash("survey on"):find("survey on",1,true))
    slash("show")
    tick()
    assert(slash("survey"):find("survey off",1,true))
    assert(RiftTaxiJournal.player.id==who.id)
end
-- A manual start after one notice must still belong to the same arrival.
-- Mutations between ticks exercise the command itself. Others exercise
-- continuous review, including a change away and back.
do
    local hp,role,zone,x,prior=who.health,who.role,who.zone,who.coordX,journal
    local clock=Inspect.Time.Real
    local old=RiftTaxiJournal.discovery
    local lines,write={},print
    print=function(message) lines[#lines+1]=message end
    local title="Barrel Bashers"
    local instruction="Smash open the Tainted Kegs of Hammerknell Ale in the Halls of Ingenuity"
    local function transfer(delay)
        lines={}
        who.zone,who.role,who.health,who.coordX,who.combat=zone,1,100,x,nil
        journal={}
        tick()
        assert(slash("survey alert"):find("300",1,true))
        local marker={x=40,z=45,radius=50}
        local object={description=instruction.." 2/11",countDone=2,count=11,indicator={marker}}
        lookup.kegs={name=title,id="kegs",domain="instant",objective={object}}
        journal={kegs=true}
        -- A loading gap is permitted before arrival. It never adds time.
        now=now+(delay or 7)
        who.zone="instance"
        tick()
        tick()
        tick()
        if delay and delay+.75>=300 then
            assert(#lines==0 and not slash("survey here"):find("survey on",1,true),
                "loading should not extend the 300-second request")
            return
        end
        assert(#lines==1 and lines[1]:find(instruction,1,true),table.concat(lines))
        return object,marker
    end
    slash("hide")
    transfer(299.25)
    transfer(299)
    tick()
    assert(not slash("survey here"):find("survey on",1,true),"notice cannot extend the original request")
    for _,case in ipairs({"off","layout","complete","actor","gap","total","reset","clock","expiry",
        "missing","damage","afk","role","cast","secure","display","removed","return","jump","jumpBeforeStart",
        "pvp","pvpBeforeStart","unlisted","detailError","changedArea","newRoom","finished","changedSlot",
        "doneText","mismatch","freshDamage","freshAFK","unknown","freshCombat","resetBeforeStart",
        "freshCast","expiredWhileChecking","questFailed","numericError","freshLocked"}) do
        local object,marker=transfer()
        local cast,detail=Inspect.Unit.Castbar,Inspect.Quest.Detail
        if case=="off" then slash("survey off")
        elseif case=="layout" then marker.x=55 tick() marker.x=40
        elseif case=="complete" then object.complete=true
        elseif case=="actor" then
            local reader,n=taxi.player,0
            taxi.player=function()
                local p=reader()
                n=n+1
                if n==2 then p.name="Replacement" end
                return p
            end
            tick()
            taxi.player=reader
        elseif case=="gap" then now=now+.36
        elseif case=="total" then object.count=12
        elseif case=="reset" then object.countDone=1
        elseif case=="clock" then Inspect.Time.Real=function() return 1 end
        elseif case=="expiry" then for i=1,120 do tick() end
        elseif case=="missing" then local list=Inspect.Quest.List
            Inspect.Quest.List=function() return nil end
            tick()
            Inspect.Quest.List=list
        elseif case=="damage" then who.health=99 tick() who.health=100
        elseif case=="afk" then who.afk=true tick() who.afk=nil
        elseif case=="role" then who.role=2 tick() who.role=1
        elseif case=="cast" then Inspect.Unit.Castbar=function() return {} end
        elseif case=="secure" then locked=true tick() locked=false
        elseif case=="display" then slash("show") slash("hide")
        elseif case=="removed" then journal={} tick() journal={kegs=true}
        elseif case=="return" then who.zone=zone tick() who.zone="instance"
        elseif case=="jump" then who.coordX=x+25 tick() who.coordX=x
        elseif case=="pvp" then who.pvp=true tick() who.pvp=nil
        elseif case=="doneText" then object.description=instruction.." 11/11"
        elseif case=="mismatch" then object.description=instruction.." 3/15"
        end
        tick()
        if case=="jumpBeforeStart" then who.coordX=x+25
        elseif case=="pvpBeforeStart" then who.pvp=true
        elseif case=="freshCast" then Inspect.Unit.Castbar=function() return {} end
        elseif case=="freshLocked" then locked=true
        elseif case=="questFailed" then lookup.kegs.failed=true
        elseif case=="numericError" then object.countDone=0/0
        elseif case=="expiredWhileChecking" then
            Inspect.Quest.Detail=function(id) now=now+.36 return detail(id) end
        elseif case=="freshDamage" then who.health=99
        elseif case=="freshAFK" then who.afk=true
        elseif case=="freshCombat" then who.combat=true
        elseif case=="unknown" then who.health=nil
        elseif case=="unlisted" then journal={}
        elseif case=="detailError" then Inspect.Quest.Detail=function() error("quest changed") end
        elseif case=="changedArea" then marker.x=59
        elseif case=="newRoom" then object.description="Smash open the Tainted Kegs of Hammerknell Ale in the Mason's Corridor 2/11"
        elseif case=="finished" then object.complete=true
        elseif case=="changedSlot" then lookup.kegs.objective={[2]=object}
        elseif case=="resetBeforeStart" then object.description,object.countDone=instruction.." 0/11",0 end
        assert(not slash("survey here"):find("survey on",1,true),case)
        assert(RiftTaxiJournal.discovery==old and #lines==1 and not taxi.linkEpoch,case)
        who.afk,who.pvp,locked=nil,nil,false
        Inspect.Time.Real,Inspect.Unit.Castbar,Inspect.Quest.Detail=clock,cast,detail
    end
    local object=transfer()
    object.description,object.countDone=instruction.." 3/11",3
    tick()
    -- The client can supply a dense list of quest keys as well as a set.
    journal={"kegs"}
    local times,quests=0,0
    local detail=Inspect.Quest.Detail
    Inspect.Time.Real=function() times=times+1 return clock() end
    Inspect.Quest.Detail=function(id) assert(id=="kegs") quests=quests+1 return detail(id) end
    assert(slash("survey here"):find("survey on",1,true))
    Inspect.Time.Real,Inspect.Quest.Detail=clock,detail
    assert(times==1 and quests==1,"one fresh quest read and one time for confirmation and start")
    local book=RiftTaxiJournal.discovery
    assert(book~=old and book.stats.windowSeconds==60 and book.stats.lists==0)
    tick()
    assert(book.stages[1].questName==title and book.stats.lists==1)
    now=now+60
    assert(slash("survey here"):find("survey off",1,true))
    assert(book.stop=="time_limit" and book.stats.elapsed==60)
    assert(not slash("survey here"):find("survey on",1,true) and RiftTaxiJournal.discovery==book)
    lookup.kegs,who.health,who.role,who.zone,who.coordX,journal=nil,hp,role,zone,x,prior
    print=write
    slash("show")
    tick()
end
seen.near.health=0
now=now+1
tick()
assert(frames.RiftTaxiLine6.text:find("Scout",1,true) and not frames.RiftTaxiLine6.text:find("Roaming",1,true))
Inspect.Unit.List=function() error("unit list unavailable") end
now=now+1
tick()
assert(taxi.current and not taxi.current.nearby)
assert(frames.RiftTaxiLine6.text:find("Select",1,true))
do
    -- A prop cast may have no selected unit at all. The visible panel
    -- must not ask for a combat target, or keep a previous attack ready.
    local old,listCalls=q.objective,0
    local original=Inspect.Unit.List
    Inspect.Unit.List=function() listCalls=listCalls+1 return {} end
    q.objective={[1]={description="Smash open the Green Kegs of Juice in the Garden",
        count=9,countDone=4,indicator={{x=3,z=2,radius=5},{x=40,z=10,radius=18}}}}
    tick()
    assert(frames.RiftTaxiLine6.text:find("Smash open",1,true),frames.RiftTaxiLine6.text)
    assert(taxi.current.map.count==2 and not taxi.current.bound and not frames.RiftTaxiAction1.visible)
    assert(listCalls==0 and not taxi.current.nearby and not pick(taxi.current))
    q.objective,Inspect.Unit.List=old,original
end
do
    -- Party counters and selection churn cannot prove a personal hit.
    -- The quiet timer is advisory and leaves the task on the next line.
    local old,cast=q.objective,Inspect.Unit.Castbar
    local busy
    Inspect.Unit.Castbar=function(id) if id==who.id then return busy end end
    local current={description="Collect the crates",count=20,countDone=0}
    q.objective={[3]=current}
    local function quiet() return frames.RiftTaxiLine5.text:find("Check activity",1,true) end
    now=now+2
    tick()
    for i=1,59 do
        if i==50 then current.countDone=7 end
        tick()
        assert(not quiet())
    end
    tick()
    assert(quiet() and frames.RiftTaxiLine6.text:find("Collect",1,true),frames.RiftTaxiLine5.text)
    local rows=#taxi.current.changes
    busy=true
    tick()
    assert(not quiet() and #taxi.current.changes==rows and taxi.current.contribution.hits==0)
    busy=nil
    for _=1,60 do tick() end
    assert(quiet())
    who.coordX=who.coordX+2
    tick()
    assert(not quiet())
    who.coordX=who.coordX-2
    for _=1,65 do tick() end
    assert(quiet())
    now=now+2
    tick()
    assert(not quiet(),"an observation gap is unknown")
    q.objective,Inspect.Unit.Castbar=old,cast
end
do
    -- A player can defend one position for several waves. Only the
    -- player's actual hits count here. They do not become kill credit.
    local old,name,relation,combat,fighting=q.objective,mob.name,mob.relation,who.combat,mob.combat
    local prior,priorTarget=ids["player.target"],ids["player.target.target"]
    q.objective={[3]={description="Defend the hall from invaders"}}
    ids["player.target"],ids["player.target.target"]=mob.id,who.id
    mob.name,mob.relation,who.combat,mob.combat="Wave Guard","hostile",true,true
    now=now+2
    tick()
    for i=1,192 do
        if i%20==0 then handlers.damage(nil,{caster=who.id,target=mob.id,damage=10}) end
        tick()
        assert(not frames.RiftTaxiLine5.text:find("Check activity",1,true))
    end
    local c=taxi.current.contribution
    assert(c.hits==9 and c.objectiveHits==0 and taxi.current.objective)
    for _=1,60 do
        handlers.damage(nil,{caster="ally",target=mob.id,damage=10})
        tick()
    end
    assert(frames.RiftTaxiLine5.text:find("Check activity",1,true))
    assert(taxi.current.finished==iaCount and not taxi.finish("wave",who,now))
    q.objective,mob.name,mob.relation,who.combat,mob.combat=old,name,relation,combat,fighting
    ids["player.target"],ids["player.target.target"]=prior,priorTarget
    now=now+2
end
do
    -- The selected role and second bounty can both be present. Only a
    -- fresh, open IA can show a possible match. The second exact enemy
    -- must still select its own goal and the ordinary combat advice.
    local old,title=q.objective,q.name
    q.name="Abyssal Darktide Cultists"
    q.objective={
        [2]={description="Kill Abyssal Darktide Cultists 11/22",count=22,countDone=11,
            indicator={{x=3,z=2,radius=5},{x=30,z=2,radius=10}}},
        [4]={description="Kill Cruel Cephalords",count=5,countDone=1}}
    local unit=visible("role","Darktide Warblade",31)
    unit.relation,seen.role,ids["player.target"]="hostile",unit,"role"
    tick()
    assert(frames.RiftTaxiLine6.text:find("Possible",1,true),frames.RiftTaxiLine6.text)
    assert(not pick(taxi.current) and not taxi.targetReason(taxi.current,taxi.current.target))
    assert(not taxi.current.changes[#taxi.current.changes].target)
    unit.health=0
    tick()
    assert(not frames.RiftTaxiLine6.text:find("Possible",1,true))
    unit.name,unit.health="Cruel Cephalord",90
    tick()
    assert(taxi.current.index==4 and taxi.targetReason(taxi.current,taxi.current.target)=="objective")
    q.objective[2].countDone,unit.name=22,"Darktide Warblade"
    tick()
    assert(taxi.current.index==4 and not frames.RiftTaxiLine6.text:find("Possible",1,true))
    q.objective,q.name,seen.role,ids["player.target"]=old,title,nil,nil
end
-- A new, non-combat stage must replace the old suggestion at once. Credit
-- is authoritative only in a later journal update, independent of distance.
local pickup={description="Collect crates 0/2",countDone=0,count=2,indicator={{x=3,z=2,radius=5}}}
q.objective[3].complete=true
q.objective[8]=pickup
tick()
assert(taxi.current.index==8 and not taxi.current.bound and not pick(taxi.current))
assert(frames.RiftTaxiLine6.text:find("Collect",1,true))
assert(not frames.RiftTaxiAction1.visible)
pickup.countDone,pickup.description=1,"Collect crates 1/2"
tick()
assert(taxi.current.progress==1 and taxi.current.finished==iaCount)
pickup.countDone=2
q.objective[10]={description="Escort the survivors to safety"}
tick()
assert(taxi.current.index==10 and frames.RiftTaxiLine6.text:find("Escort",1,true))
q.objective[10].complete=true
tick()
assert(not taxi.current.objective and taxi.current.finished==iaCount)
assert(frames.RiftTaxiLine6.text:find("confirmation",1,true))
print("Nearby quest candidates and multi-stage non-combat guidance passed")

-- Switch through all documented callings using *synthetic* spells. No
-- specific character, translated spell name, static hotkey or class
-- determines readiness. One point below the observed cost must fail.
q.objective={[1]={description="Kill the scouts 0/3",countDone=0,count=3}}
mob.name, mob.relation = "Scout", "hostile"
ids["player.target"]=mob.id
for i, cfg in ipairs({{"rogue","energy","costEnergy"},{"mage","mana","costMana"},
    {"warrior","power","costPower"},{"cleric","mana","costMana"},{"primalist","spirit","costSpirit"}}) do
    who=player("unit"..i)
    who.name,who.calling,who.availability="Role "..i,cfg[1],"full"
    ids.player=who.id
    local id="A"..(10+i)
    local spell=attack(id,"Deals 1,250 to 1,270 damage to the enemy.")
    spell.costEnergy=nil
    spell[cfg[3]]=20
    learned,details={[id]=true},{[id]=spell}
    who[cfg[2]]=19
    tick()
    assert(taxi.current and taxi.current.player.id==who.id and taxi.current.finished==0)
    assert(not pick(taxi.current))
    who[cfg[2]]=20
    tick()
    assert(pick(taxi.current)==id, cfg[1].." should use its own learned ability")
    assert(frames.RiftTaxiAction1.macro=="cast "..spell.name)
    spell.target="old-target"
    tick()
    assert(not pick(taxi.current))
end
print("Five simulated calling and resource switches passed")

-- Coverage of the four physical slots matters more than four copies of
-- an expensive or long-ranged attack. Keep an effective melee option,
-- a ranged fallback, an affordable builder and a real point finisher.
local burst=attack("Melee","Deals 5,000 damage to the enemy.")
burst.rangeMax,burst.costEnergy=3,50
local ranged=attack("Bolt","Deals 300 damage.")
local cheap=attack("Spark","Deals 210 damage.")
cheap.costEnergy=5
local spend=attack("Spend","Consumes Attack Points.\n1 Point: 200 damage\n2 Points: 400 damage\n3 Points: 800 damage")
local set={Melee=burst,Bolt=ranged,Spark=cheap,Spend=spend}
for n=1,6 do
    local a=attack("Test"..n, "Deals "..(290-n).." damage.")
    set[a.id]=a
end
learned,details={},set
for key in pairs(details) do learned[key]=true end
who.calling,who.energy,who.combo="warrior",50,0
mob.coordX=4
tick()
assert(#taxi.current.slots==4 and pick(taxi.current)=="Melee")
who.energy=5
tick()
assert(pick(taxi.current)=="Spark")
who.energy,who.combo=50,2
mob.coordX=20
tick()
assert(pick(taxi.current)=="Bolt")
who.combo=3
tick()
assert(pick(taxi.current)=="Spend")
spend.unusable=true
tick()
assert(pick(taxi.current)=="Bolt")
-- More powerful and cheaper unsafe actions cannot displace that fallback.
for _,effect in ipairs({"Deals 250 damage to you.", "Deals 230 damage to all foes in a cone.",
    "Deals 450 damage per Attack Point.", "Deals 900 damage to the target and up to 3 others.",
    "Deals 200 damage in a radius of 12 meters.", "Deals 90 damage. Costs 20% of your health."}) do
    assert(#taxi.profile({A=attack("A",effect)})==0,effect)
end
local upper=attack("A","Deals 123 damage.")
local lower=attack("B","Deals 234 damage.")
lower.name=upper.name:lower()
assert(#taxi.profile({A=upper,B=lower})==0,"ambiguous macro name")
print("Mixed-range books, point spending, cheaper fallback and exclusions passed")

-- Transient scaling can change rank enough to push an old attack outside
-- the top four. A locked bar may still suggest that exact, eligible binding.
-- If the ability disappears entirely, hold and leave Stop untouched.
local macro=frames.RiftTaxiAction1.macro
local original=taxi.current.slots[1].id
locked=true
set.Test1.description="Deals 470 damage."
tick()
assert(taxi.current.bound and frames.RiftTaxiAction1.macro==macro)
assert(pick(taxi.current)==original)
learned[original]=nil
tick()
assert(not taxi.current.bound and not pick(taxi.current))
assert(frames.RiftTaxiAction5.visible and frames.RiftTaxiAction5.macro=="stopcasting\nstopattack")
locked=false
tick()
assert(pick(taxi.current)=="Test1")
who.afk=true
tick()
assert(not pick(taxi.current) and frames.RiftTaxiLine6.text:find("AFK",1,true))
who.afk,who.health=nil,0
tick()
assert(not pick(taxi.current) and frames.RiftTaxiLine6.text:find("Recover",1,true))
print("Locked scaling, lost spell and interruption checks passed")

-- The selector belongs to the add-on. It must work on a fully idle
-- character without changing RIFT quest tracking or requiring a target.
local delivery={id="handoff",name="Return supplies",complete=true,watch=true,
    objective={{description="Bring supplies to camp",indicator={{x=10,z=20}}}}}
lookup.handoff=delivery
who.health,ids["player.target"]=99,nil
mission.track=nil
journal={local1=true,handoff=true}
tick()
local nextQuest,auto=frames.RiftTaxiNextQuest,frames.RiftTaxiAuto
assert(nextQuest and nextQuest.visible and auto and frames.RiftTaxiLive.click)
assert(not taxi.current.personal)
do
    local card=frames.RiftTaxiLive
    local text=slash("  HeLP ")
    assert(text:find("/rifttaxi",1,true) and text:find("next",1,true))
    assert(slash("status"):find(who.name.."@"..who.shard,1,true))
    assert(slash("status"):find("link off",1,true))
    for _,arg in ipairs({"start","link","next please","cast","auto now"}) do
        assert(slash(arg):find("help",1,true))
        assert(not taxi.current.choice and not taxi.linkEpoch and card.visible)
    end
    slash("hide")
    assert(not card.visible)
    slash("next")
    assert(not taxi.current.choice)
    slash("show")
    assert(card.visible)
    slash("")
    assert(not card.visible)
    slash(nil)
    assert(card.visible)
    locked=true
    slash("hide")
    slash("next")
    assert(card.visible and not taxi.current.choice)
    locked=false
    who.combat=true
    slash("next")
    assert(not taxi.current.choice)
    who.combat=nil
    local role=who.role
    who.role="switched-before-sample"
    slash("next")
    nextQuest.click()
    assert(not taxi.current.choice and not slash("status"):find(who.name.."@",1,true))
    who.role=role
    now=now+.6
    slash("next")
    assert(not taxi.current.choice and not slash("status"):find(who.name.."@",1,true))
    tick()
    slash(" NEXT ")
    tick()
    assert(taxi.current.personal.id=="local1" and not mission.track and mission.watch)
    assert(slash("status"):find("Patrol",1,true))
    slash("auto")
    tick()
    assert(not taxi.current.personal and not taxi.current.choice and not taxi.linkEpoch)
end
print("Local slash commands, exact verbs, freshness and owner checks passed")
nextQuest.click()
tick()
assert(taxi.current.personal.id=="local1" and taxi.current.bound)
assert(not mission.track and mission.watch and not taxi.current.target)
nextQuest.click()
tick()
assert(taxi.current.personal.id=="handoff" and not taxi.current.bound)
assert(frames.RiftTaxiLine6.text:find("turn in",1,true))
auto.click()
tick()
assert(not taxi.current.personal and not taxi.current.bound)
nextQuest.click()
tick()
locked=true
nextQuest.click()
tick()
assert(taxi.current.personal.id=="local1")
locked=false
journal.q1=true
tick()
assert(taxi.current.quest and not nextQuest.visible and not auto.visible)
journal.q1=nil
tick()
assert(not taxi.current.personal and nextQuest.visible)
nextQuest.click()
tick()
assert(taxi.current.personal.id=="local1")
who.id,ids.player="next-owner","next-owner"
tick()
assert(not taxi.current.personal and not taxi.current.bound)
print("Display-only watched quest selector, auto mode and ownership reset passed")

-- On the live client the selector covered the level in the header. Keep
-- identity on its own line and the entire calling/level on the line below.
who.level=33
tick()
assert(frames.RiftTaxiLine1.text:find(Version,1,true))
assert(frames.RiftTaxiLine2.text:find(who.calling.." 33",1,true))
do
    -- Long names, wide non-ASCII text, embedded newlines and suffix
    -- counts must not displace the controls or the marker readout.
    local oldName,oldTitle,oldGoals=who.name,mission.name,mission.objective
    who.name=string.rep("É",45)
    mission.name=string.rep("W",80)
    mission.objective={{description="Collect\n"..string.rep("é",82).." 3/9",count=9,countDone=3,
                        indicator={{x=30,z=30}}}}
    mission.track=true
    tick()
    local marker=frames.RiftTaxiDistance
    assert(marker.visible and marker.text:find("away",1,true))
    assert(frames.RiftTaxiLine3.left+frames.RiftTaxiLine3.width<=marker.left)
    assert(marker.left+marker.width<=frames.RiftTaxiLive.left+frames.RiftTaxiLive.width)
    assert(frames.RiftTaxiLine1.text:find("...",1,true))
    assert(frames.RiftTaxiLine1.left+frames.RiftTaxiLine1.width<=nextQuest.left)
    assert(frames.RiftTaxiLine4.text:find("3/9",1,true))
    for n=1,6 do
        local line=frames["RiftTaxiLine"..n]
        assert(line.wrap==false and not line.text:find("\n",1,true))
        assert(line.top+line.height<=frames.RiftTaxiLive.top+frames.RiftTaxiLive.height)
        if n<6 then assert(line.top+line.height<=frames["RiftTaxiLine"..(n+1)].top) end
        assert(not line.text:find("\195%.%.%."),"UTF-8 code point was split")
    end
    local status=slash("status")
    assert(status:find(mission.name,1,true) and status:find(string.rep("é",82),1,true))
    assert(status:find("30, 30",1,true))
    -- A missing count is unknown. A numeral elsewhere in the text is
    -- not a matching suffix (e.g. 1/20 must never eat part of 11/20).
    local goal=mission.objective[1]
    goal.description,goal.countDone="Collect crystals",nil
    tick()
    assert(not frames.RiftTaxiLine4.text:find("0/9",1,true))
    assert(frames.RiftTaxiLine4.text:find("Collect crystals",1,true))
    goal.description,goal.count,goal.countDone="Journal reads 11/20",20,1
    tick()
    assert(frames.RiftTaxiLine4.text:find("^1/20") and frames.RiftTaxiLine4.text:find("11/20",1,true))
    goal.description="Recover supplies 1 / 20"
    tick()
    assert(frames.RiftTaxiLine4.text:find("^1/20") and not frames.RiftTaxiLine4.text:find("1 / 20",1,true))
    goal.description,goal.countDone="Reach the next waypoint",0
    tick()
    assert(frames.RiftTaxiLine4.text:find("^0/20"))
    who.name,mission.name,mission.objective,mission.track=oldName,oldTitle,oldGoals,nil
    tick()
    assert(not frames.RiftTaxiDistance.visible)
end
print("Bounded panel labels, readable progress and full status detail passed")
assert(taxi.interaction({description="Learn about the service from a guide in town"}):find("NPC",1,true))
assert(taxi.interaction({description="Learn a new recipe"})=="Follow the quest tracker")

-- A delayed journal can retain two quests after their completion events.
-- A second handoff must not revive the first, even with another event.
mission.track=true
tick()
assert(taxi.current.personal.id=="local1")
handlers.complete(nil,{local1=true})
delivery.track=true
tick()
assert(taxi.current.personal.id=="handoff")
handlers.complete(nil,{handoff=true})
tick()
handlers.complete(nil,{local1=true})
assert(not taxi.current.personal and #taxi.current.turnIns==2)
assert(not nextQuest.visible and not taxi.current.bound)
journal.local1=nil
tick()
journal.local1=true
tick()
assert(taxi.current.personal.id=="local1" and #taxi.current.turnIns==2)
print("Visible level, dialogue guidance and delayed personal receipts passed")

-- A temporary missing frame must revoke attack and completion eligibility
-- immediately. The player's local selector preference can survive that gap
-- only if a fresh book, the same character and the same watched ID return.
mission.track,delivery.track=nil,nil
journal={}
tick()
journal={local1=true,handoff=true}
tick()
nextQuest.click()
tick()
assert(taxi.current.choice=="local1" and taxi.current.bound)
local questDetail=Inspect.Quest.Detail
Inspect.Quest.Detail=function() return nil end
tick()
assert(not taxi.current and not frames.RiftTaxiAction1.visible)
assert(not taxi.finish("local1",who,now))
Inspect.Quest.Detail=questDetail
tick()
assert(taxi.current.choice=="local1" and taxi.current.bound)
mission.watch=nil
tick()
assert(not taxi.current.choice and not taxi.current.personal)
mission.watch=true
tick()
assert(not taxi.current.personal)
nextQuest.click()
tick()
assert(taxi.current.choice=="local1")
Inspect.Quest.Detail=function() return nil end
tick()
Inspect.Quest.Detail=questDetail
who.id,ids.player="other-player","other-player"
tick()
assert(not taxi.current.personal)
print("Temporary source loss disarms actions and preserves only a valid preference")

-- A cast on another enemy is never objective credit. The first case
-- mirrors a roaming attacker appearing among a group of named enemies.
-- Explicit matches have priority even when they fight back.
local function directHit(amount)
    handlers.damage(nil,{caster=who.id,target=mob.id,damage=amount,abilityNew="A1"})
end
journal={q1=true}
ids["player.target"],ids["player.target.target"]=mob.id,who.id
who.combat,mob.combat,mob.name,mob.relation=true,true,"Stray","hostile"
learned,details={A1=true},{A1=bolt}
who.combo,who.energy=0,60
tick()
assert(taxi.targetReason(taxi.current,taxi.current.target)=="attacker")
assert(frames.RiftTaxiLine6.text:find("Defend",1,true))
-- Hold the client-side refusal long enough to retain the reason even
-- after the same target becomes eligible again. An isolated cooldown
-- late in a long fight must not displace that diagnostic.
for _=1,9 do tick() end
bolt.currentCooldownRemaining=.25
tick()
assert(not taxi.current.changes[#taxi.current.changes].attackBlock,"brief cooldown")
bolt.currentCooldownRemaining=nil
tick()
bolt.unusable=true
for _=1,10 do tick() end
local blockedRow=taxi.current.changes[#taxi.current.changes]
assert(blockedRow.attackBlock and blockedRow.attackBlock:lower():find("unusable",1,true))
assert(frames.RiftTaxiLine6.text:lower():find("unusable",1,true))
bolt.unusable=nil
tick()
assert(blockedRow.attackBlock and pick(taxi.current)=="A1")
directHit(11)
mob.name="Scout"
tick()
assert(taxi.targetReason(taxi.current,taxi.current.target)=="objective")
directHit(9)
tick()
local part=taxi.current.contribution
assert(part.hits==2 and part.damage==20 and part.objectiveHits==1 and part.objectiveDamage==9)
assert(frames.RiftTaxiLine5.text:find("1 obj",1,true),frames.RiftTaxiLine5.text)
local trail=taxi.current.changes
assert(trail[#trail].reason=="objective" and trail[#trail].objectiveDamage==9)
assert(trail[#trail-2].reason=="attacker")
ids["player.target"]=nil
tick()
directHit(2)
assert(part.objectiveHits==2 and part.objectiveDamage==11)
handlers.complete(nil,{q1=true})
assert(taxi.current.log[1].objectiveHits==2 and taxi.current.log[1].hits==3)
journal={}
tick()
assert(who.combat and frames.RiftTaxiLine6.text:find("Still in combat",1,true))
who.combat=false
tick()
assert(frames.RiftTaxiLine6.text:find("Credit unknown",1,true))
who.combat=true
assert(reload(RiftTaxiJournal).completions[1].objectiveDamage==11)
-- An ally's incidental fight does not convert dialogue into a fight.
local assist=encounter("Talk to the guide", "Stray","hostile")
assist.groupTarget,assist.target.combat=true,true
assert(not pick(assist))
assist.objective.description="Defend the camp"
assert(pick(assist)=="A1")
assist.target.tagged="other"
assert(not pick(assist))
print("Objective matches, unrelated attackers and incidental ally combat separated")

-- One separate, fixed interrupt button. It needs its own learned spell,
-- current readiness and an interruptible, engaged target. No switching
-- macros under a lock even on another character with an identical book.
do
    local disrupt=attack("Disrupt","Interrupts target foe. On a successful interrupt, the target is silenced.")
    disrupt.cooldown,disrupt.costEnergy=10,9
    local cast
    Inspect.Unit.Castbar=function(id) if id==mob.id then return cast end end
    learned,details={A1=true,Disrupt=true},{A1=bolt,Disrupt=disrupt}
    journal,ids["player.target"]={q1=true},mob.id
    who.combat,mob.combat,mob.tagged=true,true,true
    tick()
    local button=frames.RiftTaxiAction6
    assert(taxi.current.bound and #taxi.current.slots==1 and pick(taxi.current)=="A1")
    assert(button and button.visible and button.macro=="cast "..disrupt.name)
    assert(frames.RiftTaxiAction6Text.text:find(disrupt.name,1,true))
    assert(frames.RiftTaxiAction5.macro=="stopcasting\nstopattack")
    locked=true
    cast={abilityName="Windup",remaining=1.25,duration=2}
    local function prompt()
        tick()
        return frames.RiftTaxiLine6.text:find("Interrupt",1,true)
    end
    assert(prompt() and not pick(taxi.current) and frames.RiftTaxiLine6.text:find(disrupt.name,1,true))
    for k,v in pairs({remaining=.05,expired=.1,duration=.5,uninterruptible=true}) do
        local old=cast[k]
        cast[k]=v
        assert(not prompt() and pick(taxi.current)=="A1",k)
        cast[k]=old
    end
    for k,v in pairs({target="other",outOfRange=true,unusable=true,costEnergy=90,
        currentCooldownRemaining=3,currentCooldownPaused=true}) do
        local old=disrupt[k]
        disrupt[k]=v
        assert(not prompt() and pick(taxi.current)=="A1",k)
        disrupt[k]=old
    end
    who.combat=nil
    assert(not prompt())
    who.combat=true
    mob.relation=nil
    assert(not prompt())
    mob.relation="hostile"
    assert(prompt())
    learned.Disrupt=nil
    assert(not prompt() and pick(taxi.current)=="A1")
    assert(button.macro=="cast "..disrupt.name)
    learned.Disrupt=true
    who.id,ids.player="switched","switched"
    assert(not prompt() and not taxi.current.bound and not pick(taxi.current))
    locked=false
    assert(prompt())
    -- Ambiguous, ground-target, channeled and multi-target abilities must
    -- not be silently bound as interrupts, even if the name looks valid.
    details.Clone=attack("Clone","Interrupts the target.")
    details.Clone.name,learned.Clone=disrupt.name:lower(),true
    assert(not prompt() and not button.visible and not button.macro)
    details.Clone.passive=true
    assert(not prompt() and not button.visible, "excluded names must not collide with an active spell")
    learned.Clone=nil
    for k,v in pairs({positioned=true,passive=true,channeled=true,castingTime=1,costPlanarCharge=1,
        description="Interrupts target foe. Hits all nearby enemies."}) do
        local old=disrupt[k]
        disrupt[k]=v
        assert(not prompt() and not button.visible,k)
        disrupt[k]=old
    end
    assert(prompt())
    journal={}
    tick()
    assert(not button.visible and not taxi.current.bound)
end
print("Independent interrupt, readiness, exclusions and locked identity checks passed")

-- Long translated or compound names must not paint onto another control.
-- Keep the complete original in the macro and the decision hint.
do
    local text="A Very Long Single Target Spell Name"
    local spell=attack("Long","Deals 253 Fire damage.")
    spell.name=text
    learned,details={Long=true},{Long=spell}
    journal={q1=true}
    tick()
    local f,label=frames.RiftTaxiAction1,frames.RiftTaxiAction1Text
    assert(f.visible and f.macro=="cast "..text)
    assert(label.wrap and label.width<f.width and label.height<=f.height)
    assert(frames.RiftTaxiLine6.text:find(text,1,true))
    assert(not frames.RiftTaxiAction6.visible)
end
print("Bounded spell captions and full recommendation names passed")

-- The optional status grid is local and inactive on reload. It carries
-- compact observations, never an arbitrary macro or input string.
do
    who.combat,ids["player.target"]=nil,nil
    ids["player.target.target"]=nil
    mob.healthMax=100
    mob.name,mob.tagged,mob.combat="Scout",nil,nil
    Inspect.Unit.List=function() return {near=false} end
    seen.near.health=90
    journal={}
    tick()
    local link=frames.RiftTaxiLink
    assert(link and not taxi.linkEpoch)
    link.click()
    tick()
    assert(taxi.linkEpoch and frames.RiftTaxiGrid.visible)
    local epoch=taxi.linkEpoch
    assert(slash("hide"):find("IA link",1,true))
    assert(slash("status"):find("link on",1,true))
    assert(frames.RiftTaxiLive.visible and frames.RiftTaxiGrid.visible and taxi.linkEpoch==epoch)
    assert(#taxi.linkPacket(taxi.current,12)==78)
    assert(math.floor(taxi.linkPacket(taxi.current,12)[4]/32)%2==0)
    interactions.mail=true
    assert(math.floor(taxi.linkPacket(taxi.current,12)[4]/32)%2==1)
    interactions.mail=false
    assert(not frames.RiftTaxiAction7.visible)
    journal={q1=true}
    tick()
    local selectButton=frames.RiftTaxiAction7
    assert(selectButton.visible and selectButton.macro=="targetexact Roaming Scout")
    selectButton.enter()
    tick()
    local packet=taxi.linkPacket(taxi.current,14)
    samplesForPython.search=packet
    assert(packet[61]==7 and packet[59]==2 and packet[58]==1 and packet[60]==0)
    selectButton.leave()
    -- Defense has no enemy noun. A nearby, fully visible party member
    -- actively fighting a hostile NPC is usable for selection only.
    local goal=taxi.current.objective.description
    local original=q.objective[taxi.current.index]
    -- The label and incidental attacker were observed in Silverwood.
    -- The exact leader names below are examples, not a boss roster.
    do
        local priorList,priorMarkers,oldName=Inspect.Unit.List,original.indicator,mob.name
        local oldX,oldY,oldZ=mob.coordX,mob.coordY,mob.coordZ
        local x,y,z=who.coordX,who.coordY,who.coordZ
        original.description="Kill leaders of the Goblin War Council in Sterling Hills 1/2"
        original.indicator={{x=x+6,y=y,z=z,radius=20}}
        local foe=visible("leader","Goblin Flameweaver",x+6)
        foe.coordY,foe.coordZ,foe.relation=y,z,"hostile"
        seen.leader=foe
        Inspect.Unit.List=function() return {leader=false} end
        tick()
        assert(not taxi.current.canTarget and not selectButton.visible,"role is not an NPC name")
        local packet=taxi.linkPacket(taxi.current,73)
        assert(packet[58]==1 and packet[59]==1 and packet[60]==0,"keep travelling toward the marker")
        for _,name in ipairs({"Leader of the Goblin War Council","Goblin War Council Leader"}) do
            foe.name=name
            now=now+1
            tick()
            assert(selectButton.visible and selectButton.macro=="targetexact "..name)
            mob.name,mob.coordX,mob.coordY,mob.coordZ=name,x+6,y,z
            ids["player.target"]="mob"
            tick()
            assert(taxi.targetReason(taxi.current,taxi.current.target)=="objective")
            for _,bad in ipairs({"Goblin", "Goblin Flameweaver", "Council Leader",
                    "Goblin War Council Leader Guard","Leader of the Other Council"}) do
                mob.name=bad
                tick()
                assert(not pick(taxi.current),bad)
            end
            mob.name,mob.coordX=name,x+50
            tick()
            assert(not pick(taxi.current),"outside the active marker")
            ids["player.target"]=nil
        end
        -- A named boss known only from the party is an assist. Do not
        -- attribute a kill or keep targeting it when that proof goes away.
        foe.name,foe.combat="Captain Unknown",true
        seen.partner=visible("partner","Member",x+4)
        seen.partner.player,seen.partner.combat=true,true
        seen.partner.coordY,seen.partner.coordZ=y,z
        ids.group02,ids["group02.target"]="partner","leader"
        now=now+1
        tick()
        assert(taxi.current.canTarget and selectButton.macro=="targetexact Captain Unknown")
        ids["player.target"]="leader"
        tick()
        assert(taxi.targetReason(taxi.current,taxi.current.target)=="assist")
        foe.coordX=x+50
        tick()
        assert(not taxi.targetReason(taxi.current,taxi.current.target),"unrelated fight outside the circle")
        foe.coordX=x+6
        seen.partner.combat=false
        tick()
        assert(not taxi.targetReason(taxi.current,taxi.current.target),"lost party evidence")
        ids["player.target"],ids.group02,ids["group02.target"]=nil,nil,nil
        seen.leader,seen.partner=nil,nil
        original.description,original.indicator=goal,priorMarkers
        mob.name,mob.coordX,mob.coordY,mob.coordZ=oldName,oldX,oldY,oldZ
        Inspect.Unit.List=priorList
        tick()
    end
    -- A plural creature category is not the literal name to target.
    -- The label comes from the field. The NPC names are synthetic.
    do
        local oldMarkers, oldList, oldName = original.indicator, Inspect.Unit.List, mob.name
        local oldX,oldY,oldZ=mob.coordX,mob.coordY,mob.coordZ
        local x, y, z = who.coordX, who.coordY, who.coordZ
        local mark={x=x+11, z=z, y=y, radius=20}
        original.description="Kill Flame Borne Creatures in the Scoria Pit 0/5"
        original.indicator={[4]=mark}
        Inspect.Unit.List=function() return {} end
        tick()
        assert(not selectButton.visible and not taxi.current.canTarget, "no literal category macro")
        local creature=visible("fire","Flame-Borne Ravager",x+8)
        creature.relation,creature.coordY,creature.coordZ="hostile",y,z
        seen.fire=creature
        Inspect.Unit.List=function() return {fire=false} end
        now=now+1
        tick()
        assert(selectButton.visible and selectButton.macro=="targetexact Flame-Borne Ravager")
        assert(taxi.linkPacket(taxi.current,70)[59]==2)
        creature.coordX=x+90
        tick()
        assert(not selectButton.visible and not taxi.current.nearby,"cancel stale category selection")
        creature.coordX=x+8
        now=now+1
        tick()
        assert(selectButton.visible)
        creature.health=0
        tick()
        assert(not selectButton.visible and not taxi.current.nearby,"dead candidate")
        creature.health=100
        mob.name,mob.coordX,mob.coordY,mob.coordZ=creature.name,x+8,y,z
        ids["player.target"]="mob"
        tick()
        local function objective()
            local packet=taxi.linkPacket(taxi.current,71)
            return packet[59]==3 and taxi.targetReason(taxi.current,taxi.current.target)=="objective"
        end
        assert(objective(),"hostile family member under a valid indicator")
        -- A same-name selection does not inherit the scan's eligibility.
        for key,bad in pairs({coordX=x+40,coordZ=z+40,zone="elsewhere",tagged="other",
                name="Flame Borneal Warden",health=0,player=true,pvp=true,
                availability="partial",relation="friendly",blocked=true}) do
            local old=mob[key]
            mob[key]=bad
            tick()
            assert(not objective() and not pick(taxi.current),key)
            mob[key]=old
        end
        for _,name in ipairs({"Flame", "Borne Ravager", "Ancient Flame Borne",
                "Flame Borne Ravager Keeper", "Scoria Pit", "Flame Borne's Pet"}) do
            mob.name=name
            tick()
            assert(not objective(),name)
        end
        mob.name,mob.relation=creature.name,nil
        tick()
        assert(not objective(),"neutral creature")
        mob.relation="hostile"
        ids["player.target.owner"]="someone"
        tick()
        assert(not objective(),"pet")
        ids["player.target.owner"]=nil
        tick()
        assert(objective(),"eligibility returns only after a fresh check")
        for _,radius in ipairs({0,255,-10,"20"}) do
            mark.radius=radius
            assert(not taxi.targetReason(taxi.current,taxi.current.target))
        end
        mark.radius=20
        original.indicator={mark,{x=x+40,z=z,radius=3}}
        mark.radius=6
        mob.coordX=x+40
        tick()
        assert(not objective(),"separate circles")
        mob.coordX=x+8
        mark.radius=20
        original.indicator=nil
        tick()
        assert(not objective(),"no area")
        original.indicator={mark}
        for _,label in ipairs({"Kill creatures", "Kill Borne Creatures in camp",
                "Defend Flame Borne Creatures", "Free Flame Borne Creatures",
                "Kill Scouts near Flame Borne Creatures"}) do
            original.description=label
            tick()
            assert(not objective(),label)
        end
        original.description,original.indicator=goal,oldMarkers
        mob.coordX,mob.coordY,mob.coordZ=oldX,oldY,oldZ
        mob.name,ids["player.target"],seen.fire=oldName,nil,nil
        Inspect.Unit.List=oldList
        tick()
    end
    original.description="Defend the camp"
    seen.ally=visible("ally","Member",4)
    seen.ally.player,seen.ally.combat=true,true
    seen.other.combat,seen.other.relation,seen.other.healthMax=true,"hostile",100
    ids.group01,ids["group01.target"]="ally","other"
    tick()
    assert(selectButton.visible and selectButton.macro=="targetexact Charger")
    assert(taxi.current.bound and taxi.current.canTarget and not pick(taxi.current))
    ids["player.target"]="other"
    tick()
    assert(taxi.targetReason(taxi.current,taxi.current.target)=="assist")
    assert(not taxi.current.canTarget)
    ids["player.target"]=nil
    seen.other.player=true
    tick()
    assert(not taxi.current.canTarget)
    seen.other.player=nil
    seen.ally.combat=nil
    tick()
    assert(not taxi.current.canTarget)
    ids.group01,ids["group01.target"]=nil,nil
    -- Escort motion uses the visible NPC itself. Never target, attack
    -- or interact with the guide, even when its name is a valid macro.
    do
        original.description="Escort Captain Grey to the outpost"
        local guide=visible("guide","Captain Grey",who.coordX+15)
        guide.coordY,guide.coordZ,guide.relation=who.coordY,who.coordZ,"friendly"
        seen.guide=guide
        Inspect.Unit.List=function() return {guide="group02.target"} end
        ids["group02.target"]="guide"
        local function escort()
            tick()
            assert(taxi.current,frames.RiftTaxiLine2.text)
            local packet=taxi.linkPacket(taxi.current,49)
            assert(not taxi.current.interaction and not pick(taxi.current))
            return packet
        end
        local travel=escort()
        assert(travel[58]==4 and travel[59]==2 and travel[73]>=32,"missing escort")
        assert(not selectButton.visible and not taxi.current.canTarget)
        samplesForPython.escort=travel
        guide.coordX=guide.coordX+1
        assert(escort()[73]>=32 and taxi.current.nearby.x==guide.coordX,"stale guide")
        for field,value in pairs({relation="hostile",name="Captain Greyhound",player=true,
            health=0,availability="partial",blocked=true,pvp=true,zone="elsewhere",offline=true}) do
            local old=guide[field]
            guide[field]=value
            assert(escort()[73]<32,field)
            guide[field]=old
            now=now+1.1
            assert(escort()[73]>=32,"reacquire "..field)
        end
        ids["group02.target.owner"]="owner"
        assert(escort()[73]<32)
        ids["group02.target.owner"]=nil
        -- A nearby fighter may need help. When the fight ends the
        -- current escort position should immediately take precedence.
        ids.group01,ids["group01.target"],seen.ally.combat="ally","other",true
        now=now+1.1
        assert(escort()[73]<32 and selectButton.visible)
        assert(selectButton.macro=="targetexact Charger")
        ids.group01,ids["group01.target"],seen.ally.combat=nil,nil,nil
        assert(escort()[73]>=32 and not selectButton.visible)
        seen.guide,ids["group02.target"]=nil,nil
        assert(escort()[73]<32)
    end
    print("Live escort motion, exclusions, assist and reacquisition passed")
    -- Only explicit non-combat goals and a verified, living, unowned
    -- non-hostile NPC may expose the separate interaction control.
    original.description="Free the Captive Scouts in the camp 0/3"
    local captive=visible("captive","Captive Scout",who.coordX+2)
    captive.coordY,captive.coordZ=who.coordY,who.coordZ
    captive.relation,captive.healthMax="friendly",100
    seen.captive=captive
    Inspect.Unit.List=function() return {captive=false} end
    tick()
    assert(selectButton.visible and selectButton.macro=="targetexact Captive Scout")
    local interact=frames.RiftTaxiAction8
    assert(not interact.visible and not pick(taxi.current))
    ids["player.target"]="captive"
    tick()
    assert(interact.visible and interact.macro=="interact" and not selectButton.visible)
    interact.enter()
    tick()
    local use=taxi.linkPacket(taxi.current,55)
    samplesForPython.interact=use
    assert(use[58]==3 and use[59]==6 and use[60]==8 and use[61]==8)
    assert(not pick(taxi.current))
    -- The unrounded distance can be under three when the serialized
    -- point is just outside. Keep the target, but ask for one more step.
    captive.coordX,captive.coordZ=who.coordX+2.997,who.coordZ+.0625
    tick()
    samplesForPython.interactEdge=taxi.linkPacket(taxi.current,55)
    assert(taxi.current.canInteract and samplesForPython.interactEdge[60]==0,
        "rounded interaction beyond reach")
    captive.coordZ=who.coordZ
    captive.coordX=who.coordX+20
    tick()
    assert(not interact.visible and taxi.linkPacket(taxi.current,56)[59]==6)
    captive.coordX=who.coordX+2
    for _,flag in ipairs({"player","combat","pvp","offline","blocked"}) do
        captive[flag]=true
        tick()
        assert(not interact.visible and taxi.linkPacket(taxi.current,57)[60]==0, flag)
        captive[flag]=nil
    end
    captive.relation="hostile"
    tick()
    assert(not interact.visible)
    captive.relation="friendly"
    ids["player.target.owner"]="ally"
    tick()
    assert(not interact.visible)
    ids["player.target.owner"]=nil
    original.description="Use a bomb on the captive scout"
    tick()
    assert(not interact.visible)
    interact.leave()
    -- O Yule Tree is an interaction. Exercise the synthetic UI, grid
    -- and Python pilot with a named non-hostile unit inside three yards.
    -- The unit type is a fixture, not evidence of a live interactable.
    do
        local count,done=original.count,original.countDone
        original.description="Decorate the Unadorned Yule Trees"
        original.count,original.countDone=11,0
        ids["player.target"]=nil
        captive.name="Unadorned Yule Tree"
        for _=1,4 do tick() end
        assert(selectButton.visible and selectButton.macro=="targetexact Unadorned Yule Tree")
        assert(not interact.visible and not pick(taxi.current))
        ids["player.target"]="captive"
        tick()
        assert(interact.visible and interact.macro=="interact" and not pick(taxi.current))
        interact.enter()
        tick()
        samplesForPython.decorate=taxi.linkPacket(taxi.current,58)
        -- Only the selected row fits in the visible grid. A sparse
        -- second row with credit must still veto a new zero start.
        local current=taxi.current
        local journal=current.quest.objective
        local second={description="Kill Blackcloud Cyborgs",count=2,countDone=0}
        current.quest.objective={[current.index]=current.objective,bonus=second}
        assert(taxi.linkPacket(current,58)[58]==12)
        second.countDone=1
        samplesForPython.decorateStarted=taxi.linkPacket(current,58)
        assert(samplesForPython.decorateStarted[58]==128+12,"missed other progress")
        second.countDone=nil
        assert(taxi.linkPacket(current,58)[58]==128+12,"missing count treated as zero")
        second.countDone,second.complete=0,true
        assert(taxi.linkPacket(current,58)[58]==128+12,"completed side objective")
        current.quest.objective=journal
        interact.leave()
        captive.name="Decorated Yule Tree"
        tick()
        assert(not interact.visible and not pick(taxi.current))
        captive.name="Captive Scout"
        original.count,original.countDone=count,done
    end
    -- The object of "douse" is the fire, but the named control is
    -- the water barrel. A map area alone must never be clickable.
    do
        original.description="Douse bonfires of mutant hunters using nearby water barrels 0/10"
        ids["player.target"]=nil
        tick()
        assert(taxi.interactSubject(original)=="water barrels","dousing implement not recognized")
        local area=taxi.linkPacket(taxi.current,58)
        assert(area[58]==3 and area[62]==3 and area[73]>=128 and not interact.visible and not selectButton.visible)
        assert(taxi.interaction(original):find("water barrels",1,true))
        captive.name="Water Barrel"
        for _=1,4 do tick() end
        assert(selectButton.visible and selectButton.macro=="targetexact Water Barrel")
        ids["player.target"]="captive"
        tick()
        assert(interact.visible and not pick(taxi.current) and taxi.linkPacket(taxi.current,59)[60]==8)
        for _,name in ipairs({"Mutant Hunter","Bonfire","Water Barrel Guard","Ancient Water Barrel"}) do
            captive.name=name
            tick()
            assert(not interact.visible and not pick(taxi.current),name)
        end
        captive.name="Water Barrel"
        for _,label in ipairs({"Douse the flames", "Use water barrels on the fires",
                "Douse bonfires using nearby water barrels or spells", "Kill water barrels",
                "Douse the camp using nearby explosives"}) do
            assert(not taxi.interactSubject({description=label}),label)
        end
        captive.name="Captive Scout"
        original.description="Use a bomb on the captive scout"
        tick()
    end
    -- A non-kill adventure can draw aggro. A row hidden before secure
    -- combat starts cannot be made visible until combat ends. The real
    -- link must preserve the ready row but never attack a bystander.
    original.description="Place a drill on volatile ground and pick up any gems found 0/8"
    ids["player.target"]=nil
    tick()
    assert(taxi.current.bound and frames.RiftTaxiAction1.visible, "prebind defensive row")
    local fixed=frames.RiftTaxiAction1.macro
    assert(not taxi.current.canTarget and not pick(taxi.current))
    ids["player.target"]=mob.id
    locked,who.combat,mob.combat=true,true,true
    tick()
    assert(not pick(taxi.current) and taxi.linkPacket(taxi.current,71)[60]==0)
    ids["player.target.target"]=who.id
    tick()
    local response=taxi.linkPacket(taxi.current,72)
    samplesForPython.defend=response
    assert(response[59]==4 and response[60]==1 and frames.RiftTaxiAction1.macro==fixed)
    assert(taxi.current.bound and frames.RiftTaxiAction1.visible)
    ids["player.target.target"]=nil
    tick()
    assert(not pick(taxi.current) and taxi.linkPacket(taxi.current,73)[60]==0)
    locked,who.combat,mob.combat=false,nil,nil
    ids["player.target"]=nil
    tick()
    print("Non-kill IA prebinds defensive controls without authorizing bystander combat")
    Inspect.Unit.List=function() return {near=false} end
    original.description=goal
    ids["player.target"]=mob.id
    tick()
    frames.RiftTaxiAction1.enter()
    tick()
    packet=taxi.linkPacket(taxi.current,17)
    samplesForPython.attack=packet
    assert(packet[61]==1 and packet[59]==3 and packet[60]==1)
    assert(not selectButton.visible)
    do
        -- The rounded grid can disagree with the precise client in
        -- either direction. A cooldown is never a reason to move when
        -- actually inside. Neither correction represents a cast.
        local s=taxi.current
        local t,p=s.target,s.player
        local x,y,z=t.coordX,t.coordY,t.coordZ
        local a=s.abilities[s.slots[1].id]
        local old=a.currentCooldownRemaining
        local reach=s.slots[1].reach
        t.coordX,t.coordY,t.coordZ=p.coordX+reach+.003,p.coordY,p.coordZ
        samplesForPython.beyond=taxi.linkPacket(s,17)
        assert(samplesForPython.beyond[60]==64)
        t.coordX,t.coordZ=p.coordX+reach-.003,p.coordZ+.0625
        a.currentCooldownRemaining=2
        samplesForPython.within=taxi.linkPacket(s,17)
        assert(samplesForPython.within[60]==128)
        a.currentCooldownRemaining=old
        assert(taxi.linkPacket(s,17)[60]==1)
        -- A target may be geometrically within range yet rejected by
        -- the learned ranged builder. Only an explicit refusal for the
        -- correct target, with no other blocker, warrants closing in.
        t.coordX,t.coordZ=p.coordX+reach-4,p.coordZ
        a.outOfRange=true
        samplesForPython.refused=taxi.linkPacket(s,18)
        assert(samplesForPython.refused[60]==192,"lost range rejection inside learned reach")
        for key,value in pairs({target="other",currentCooldownPaused=true,currentCooldownRemaining=1,
                costEnergy=900,rangeMin=10,unusable=true}) do
            local save=a[key]
            a[key]=value
            assert(taxi.linkPacket(s,18)[60]==0,"range rejection masked "..key)
            a[key]=save
        end
        for key,value in pairs({combat=true,afk=true,pvp=true,health=40}) do
            local save=p[key]
            p[key]=value
            assert(taxi.linkPacket(s,18)[60]==0,"range while "..key)
            p[key]=save
        end
        t.coordX=p.coordX+reach/2
        assert(taxi.linkPacket(s,18)[60]==0,"too close to advance")
        t.coordX=p.coordX+reach-4
        a.outOfRange=nil
        assert(taxi.linkPacket(s,18)[60]==1)
        -- A matching name can outlive its unit coordinates. A marker
        -- with no height remains a marker and has no spell range.
        local markers=s.objective.indicator
        s.objective.indicator={{x=p.coordX+reach,z=p.coordZ}}
        t.coordY=nil
        local fallback=taxi.linkPacket(s,17)
        assert(fallback[59]==1 and fallback[60]==0)
        s.objective.indicator=markers
        t.coordX,t.coordY,t.coordZ=x,y,z
    end
    frames.RiftTaxiAction1.leave()
    handlers.complete(nil,{q1=true})
    journal={}
    tick()
    packet=taxi.linkPacket(taxi.current,18)
    samplesForPython.complete=packet
    assert(packet[71]==1 and packet[58]==0)
    assert(not taxi.targetCommand({name="Scout\nsay no"},"scouts"))
    assert(not taxi.targetCommand({name="Stray"},"scouts"))
    link.click()
    tick()
    assert(not taxi.linkEpoch and not frames.RiftTaxiGrid.visible)
    assert(not selectButton.visible)
end
print("Opt-in display, observed hover and safe target selection passed")

-- An explicit, cost-checked self-heal gets a dedicated binding. Its
-- availability cannot substitute for the identity of a hostile target.
do
    local heal={id="Aid",name="Quick Recovery",target=who.id,
        description="Heals the caster for 200 to 235 health.",costEnergy=20}
    who.combat,who.afk,who.pvp,who.healthMax,who.health,who.energy=nil,nil,nil,100,100,50
    ids["player.target"]=nil
    learned,details={A1=true,Aid=true},{A1=bolt,Aid=heal}
    journal={q1=true}
    frames.RiftTaxiLink.click()
    local function status()
        tick()
        assert(taxi.current,frames.RiftTaxiLine2.text)
        return taxi.linkPacket(taxi.current,91)
    end
    local before=status()
    local button=frames.RiftTaxiAction9
    assert(button.visible and button.macro=="cast Quick Recovery" and before[60]==0)
    -- Rank in units of this character's health. A stronger heal that
    -- targets somebody else or is unaffordable must not hide this one.
    local other={id="Other",name="Vitality",target="ally",costEnergy=20,
        description="Heals you for 2,500 health."}
    learned.Other,details.Other=true,other
    status()
    assert(button.macro=="cast Quick Recovery","unrelated target hid self heal")
    other.target,other.costEnergy=who.id,60
    status()
    assert(button.macro=="cast Quick Recovery","expensive heal hid usable heal")
    other.costEnergy=10
    other.description="Heals you for 25% of maximum health."
    who.healthMax,who.health=2000,2000
    status()
    assert(button.macro=="cast Vitality","percentage should be 500 health")
    other.currentCooldownRemaining=3
    status()
    assert(button.macro=="cast Quick Recovery","cooldown hid ready alternative")
    other.currentCooldownRemaining=nil
    who.healthMax,who.health=100,100
    locked,who.combat,who.health=true,true,32
    other.description="Heals you for 900 health."
    assert(status()[60]==9 and button.macro=="cast Quick Recovery","lost locked heal")
    learned.Other,details.Other=nil,nil
    button.enter()
    local hurt=status()
    samplesForPython.recovery=hurt
    assert(hurt[60]==9 and hurt[61]==9 and hurt[57]==0 and hurt[73]%16>=8)
    ids["player.target"],ids["player.target.target"],mob.combat=mob.id,who.id,true
    who.health=48
    local both=status()
    assert(both[60]==1 and both[73]>=64,"ready defense hidden by healing")
    samplesForPython.hurtDefense=both
    who.health=32
    assert(status()[60]==9 and status()[73]<64,"attack available at critical health")
    ids["player.target"],ids["player.target.target"],mob.combat=nil,nil,nil
    for k,v in pairs({target="someone",name="Other",currentCooldownRemaining=3,unusable=true,
        castingTime=1,costEnergy=88,costPlanarCharge=1,currentCooldownPaused=true,positioned=true,
        description="Heals allies for 200 health.",channeled=true,passive=true}) do
        local old=heal[k]
        heal[k]=v
        assert(status()[60]~=9,k)
        heal[k]=old
    end
    who.health=55
    assert(status()[60]==0)
    who.health=44
    assert(status()[60]==9)
    local role=who.role
    who.role="other role"
    local changed=status()
    assert(changed[60]~=9 and changed[73]%2==0,"stale role bindings")
    who.role=role
    learned.Twin,details.Twin=true,{id="Twin",name="QUICK RECOVERY",passive=true}
    assert(status()[60]~=9,"ambiguous localized name")
    learned.Twin,details.Twin=nil,nil
    assert(status()[60]==9)
    who.health=0
    assert(status()[60]==0)
    who.health,locked,who.combat=100,false,nil
    button.leave()
    journal={}
    tick()
    assert(not button.visible)
    print("Self recovery checks actual self target, health, role, cost and lock")
end

-- Only a newly granted, unambiguous, non-positioned quest spell whose
-- effect and name match a concrete tool may be offered at a point marker.
do
    local drill={id="Drill",name="Place Drill",description="Places a drill on volatile ground."}
    local goal=q.objective[1]
    local oldText,oldIndicators,oldY=goal.description,goal.indicator,who.coordY
    who.coordY=8
    local mark={x=who.coordX+2,y=who.coordY,z=who.coordZ}
    goal.indicator={mark}
    goal.description="Place a drill on volatile ground and pick up any gems found 0/8"
    journal={q1=true}
    learned.Drill,details.Drill=true,drill
    local function packet()
        tick()
        assert(taxi.current,frames.RiftTaxiLine2.text)
        return taxi.linkPacket(taxi.current,92)
    end
    local first=packet()
    samplesForPython.tool=first
    assert(first[58]==8 and first[59]==1 and first[60]==10 and first[73]>=16)
    -- A three-unit distance along a single grid axis is still valid.
    -- Off-axis rounding must not advertise an undecodable placement.
    mark.x,mark.z=who.coordX+2.997,who.coordZ+.0625
    local edge=packet()
    samplesForPython.toolEdge=edge
    assert(taxi.current.toolReady and edge[59]==1 and edge[60]==0,"rounded tool beyond reach")
    mark.x,mark.z=who.coordX+3,who.coordZ
    assert(packet()[60]==10)
    mark.x=who.coordX+2
    local button=frames.RiftTaxiAction10
    assert(button.visible and button.macro=="cast Place Drill")
    for k,v in pairs({target="mob",name="Soul Recall",description="Places a trap.",
        currentCooldownRemaining=2,unusable=true,passive=true,positioned=true,costEnergy=1,
        costPlanarCharge=1,stealthRequired=true,channeled=true}) do
        local old=drill[k]
        drill[k]=v
        assert(packet()[60]~=10,k)
        drill[k]=old
    end
    for k,v in pairs({radius=30,y=who.coordY+7,x=who.coordX+12}) do
        local old=mark[k]
        mark[k]=v
        assert(packet()[60]~=10,k)
        mark[k]=old
    end
    mark.y=nil
    assert(packet()[60]~=10)
    mark.y=0
    assert(packet()[60]~=10)
    mark.y=who.coordY
    locked=true
    assert(packet()[60]~=10)
    locked=false
    assert(packet()[60]==10)
    -- The client may leave every point in the list after a use. A
    -- nearer area, missing floor or high ledge is never a placement.
    local other={x=mark.x+8,y=mark.y,z=mark.z}
    local beforeX=who.coordX
    goal.indicator={{x=who.coordX,y=who.coordY,z=who.coordZ,radius=20},
        {x=who.coordX,z=who.coordZ}, {x=who.coordX,y=who.coordY+40,z=who.coordZ},mark,other}
    button.enter()
    assert(packet()[60]==10 and taxi.current.site.x==mark.x,"usable point hidden")
    button.click()
    assert(packet()[59]==0 and not taxi.current.toolReady,"attempt must await progress")
    mark.x=mark.x+.25
    goal.countDone=1
    local nextPoint=packet()
    assert(nextPoint[59]==1 and nextPoint[60]==0 and taxi.current.site.x==other.x)
    who.coordX=other.x
    assert(packet()[60]==10 and taxi.current.site.x==other.x)
    button.click()
    goal.countDone=2
    assert(packet()[59]==0 and not taxi.current.site,"repeated an attempted site")
    button.leave()
    mark.x,who.coordX,goal.countDone=mark.x-.25,beforeX,0
    goal.indicator={mark}
    -- An ability already present before the quest is not a new grant.
    journal={}
    tick()
    journal={q1=true}
    assert(packet()[60]~=10 and not button.visible)
    goal.description="Travel to the eastern ridge"
    assert(packet()[58]==7 and not button.visible)
    samplesForPython.travel=packet()
    goal.description="Go back to speak with a merchant"
    assert(packet()[58]==5)
    goal.description,goal.indicator,who.coordY=oldText,oldIndicators,oldY
    learned.Drill,details.Drill=nil,nil
    journal={}
    frames.RiftTaxiLink.click()
    tick()
    print("Quest tool checks grant, identity, marker, constraints and travel classification")
end
