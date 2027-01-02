-- Synthetic, standalone Lua 5.1 checks for IA observation. Run via
-- check_live_addon.py on an isolated wheel. Load the real journal, scan and
-- wire encoder, supply only invented public API responses. No game input.
local taxi={}
local units,list,owners={},{},{}
Inspect={Interaction=function() return {} end,System={Secure=function() return false end},
    Unit={List=function() return list end,
        Lookup=function(spec) return owners[spec] end,
        Detail=function(key)
            if type(key)=="string" then return units[key] end
            local out={}
            for id in pairs(key) do out[id]=units[id] end
            return out
        end}}
assert(loadfile("rift_taxi/addon/RiftTaxi/RiftAddon.toc"))()
for _,name in ipairs(RunOnStartup) do
    if name~="actions.lua" and name~="panel.lua" then
        assert(loadfile("rift_taxi/addon/RiftTaxi/"..name))({toc={Version=Version}},taxi)
    end
end
taxi.linkEpoch=7
local function scene(label)
    local marker={x=211.81,y=115.66,z=0,radius=50}
    local o={description=label or "Disable Storm Legion Automata",count=5,countDone=0,indicator={marker}}
    local q={id="qa",domain="instant",objective={[3]=o}}
    local s={at=1,quest=q,objective=o,index=3,contribution={},abilities={},finished=0,slots={},
        player={name="Actor",id="me",zone="z1",shard="World",role=1,
            coordX=0,coordY=10,coordZ=0,health=100,healthMax=100}}
    s.task=taxi.planTask(s)
    return s
end
local function unit(id,name,x)
    return {id=id,name=name or "Storm Legion Automata",availability="full",zone="z1",
        coordX=x or 5,coordY=10,coordZ=0,health=5,healthMax=5}
end
local function packet(s,source,button)
    local wire=taxi.linkPacket(s,1)
    assert(#wire==78 and wire[59]==source and wire[60]==button,"unexpected source or button")
    return table.concat(wire,",")
end
local function review(s,t,reason,kind,spec)
    local got,actual=taxi.reviewUnit(taxi.discoveryPlan(s),s,t,t.id,spec)
    assert(got==reason and (not kind or actual==kind),tostring(got).."/"..tostring(actual))
end

do
    local s=scene("Smash open the Sealed Kegs of Apples in the Mill 0/5")
    local t=unit("keg","Sealed Keg of Apples",210)
    t.health,t.healthMax=nil,nil
    s.task=taxi.planTask(s,true)
    assert(taxi.discoveryPlan(s).mode=="operate","smash open advertised combat")
    review(s,t,"unproved_prop","operate")
    packet(s,1,0)
    assert(not taxi.targetReason(s,t) and not taxi.interactTarget(s,t))
    review(s,unit("keg","Sealed Keg of Apple"),"unrelated")
    review(s,unit("keg","Sealed Keg of Apples"),"ineligible")
end

do
    -- Synthetic rows with the two observed English labels. Only the
    -- specific live hostile inside a current circle is a research hint.
    local label="Kill Abyssal Darktide Cultists 11/22"
    local s=scene(label)
    s.quest.name="Abyssal Darktide Cultists"
    local t=unit("role","Darktide Warblade",205)
    t.relation="hostile"
    local function check(expected)
        local plan=taxi.discoveryPlan(s)
        local got=taxi.reviewUnit(plan,s,t,t.id,false,s.objective.indicator[1])
        assert(got==expected,tostring(got).." for "..t.name)
    end
    s.target=t
    local before=packet(s,1,0)
    check("name_variant")
    assert(not taxi.targetReason(s,t) and packet(s,1,0)==before)
    for _,pair in ipairs({{"name","Darktide Keeper"},{"name","Darktide Warblade Guard"},
        {"health",0},{"relation","friendly"},{"coordX",0},{"owner","owner"}}) do
        local key,value=unpack(pair)
        local old=t[key]
        t[key]=value
        check("unrelated")
        t[key]=old
    end
    t.zone="other"
    check("zone")
    t.zone="z1"
    s.quest.name="Another hunt"
    check("unrelated")
    s.quest.name="Abyssal Darktide Cultists"
    for _,description in ipairs({"Kill Abyssal Darktide Cultists near the Gate",
        "Defeat Abyssal Darktide Cultists","Sabotage deactivated Golems"}) do
        s.objective.description=description
        s.task=taxi.planTask(s,true)
        check("unrelated")
    end
end

do
    local s=scene()
    local singular=unit("u1","Storm Legion Automaton")
    assert(s.task.mode=="operate" and s.task.subject=="storm legion automata")
    list,units={u1=false},{u1=singular}
    assert(not taxi.findNearby(s))
    local before=packet(s,1,0)
    -- A spelling hypothesis cannot change an active search, target or action.
    assert(taxi.discoveryPlan,"missing passive objective review")
    review(s,singular,"spelling","operate")
    assert(not taxi.interactTarget(s,singular) and not s.target and packet(s,1,0)==before)
    review(s,unit("u2","Empyrean Automaton"),"unrelated")
    review(s,unit("u3","Storm Legion Automaton Guard"),"unrelated")
    local t=unit("a")
    t.availability="partial"
    review(s,t,"partial")
    t.availability="full"
    t.relation="hostile"
    review(s,t,"relation")
    t.relation="friendly"
    review(s,t,"candidate","operate")
    t.relation=nil
    t.health,t.healthMax=nil,nil
    review(s,t,"unproved_prop")
    assert(not taxi.interactTarget(s,t,true))
    s.objective.indicator={{x=5,y=10,z=0,radius=2}}
    review(s,t,"candidate","prop")
    owners.focus,owners["focus.owner"]=t.id,"ally"
    review(s,t,"owned",nil,"focus")
    owners.focus,owners["focus.owner"]="other",nil
    review(s,t,"rebound",nil,"focus")
    assert(not s.contribution.attempts,"review wrote interaction history")
    local high=unit("b",nil,120)
    high.coordY=11
    review(s,high,"distant","operate")
    high.coordY=10
    review(s,high,"candidate","operate")
    high.zone="z2"
    review(s,high,"zone")
    high.zone="z1"
    high.coordY=nil
    review(s,high,"no_position")
    s.contribution.attempts={["3/disable storm legion automata"]={a=true}}
    review(s,t,"spent")
    assert(select("#",taxi.interactTarget(s,t))==0,"active call leaked review result")
end

do
    -- The closest walking candidate may be on the other side of a
    -- ceiling. A real selection still has independent combat evidence.
    local s=scene("Kill Scouts")
    local upper=unit("up","Scout",2.8)
    upper.coordY,upper.relation=22,"hostile"
    units,list={up=upper,flat=unit("flat","Scout",18)},{up=false,flat=false}
    local best=taxi.findNearby(s)
    assert(best and best.id=="flat","closer target on another floor won")
    assert(taxi.targetReason(s,upper)=="objective")
    units.flat.coordY=27
    s.at=1.2
    assert(not taxi.findNearby(s),"cached candidate crossed a floor")
    s.at,s.player.coordY=2.2,22
    assert(taxi.findNearby(s).id=="up","failed to reacquire after climbing")
end

do
    -- The live scan resolves duplicate names by distance and stable ID.
    -- The published hint is never a selected unit. Losing owner proof on
    -- recheck cancels the winner and returns to the journal marker.
    local s=scene()
    units,list={b=unit("b"),a=unit("a")},{b=false,a="focus"}
    owners.focus="a"
    s.nearby=taxi.findNearby(s)
    assert(s.nearby.id=="a" and not s.target)
    packet(s,2,0)
    s.at=1.11
    owners["focus.owner"]="ally"
    s.nearby=taxi.findNearby(s)
    assert(not s.nearby)
    packet(s,1,0)
    local t=unit("corpse","Scout")
    t.health,t.relation,t.loot=0,"hostile","someone-else"
    local loot=scene("Loot Scouts")
    review(loot,t,"loot_owner")
    t.loot="me"
    review(loot,t,"candidate","loot")
    local kill=scene("Destroy Crystals")
    local stone=unit("stone","Crystal")
    stone.relation="hostile"
    review(kill,stone,"candidate","destructible")
    local tool=scene("Use Rod on Scouts")
    assert(taxi.discoveryPlan(tool).mode=="need_tool")
    local place=scene("Place the flag")
    place.tool={id="granted"}
    assert(taxi.discoveryPlan(place).mode=="ground")
    local travel=scene("Go to camp")
    assert(taxi.discoveryPlan(travel).mode=="marker")
end

-- The survey operates only in the absence of the visible panel and link.
-- Generate entirely synthetic unit events. It may never change a frame,
-- rewrite a pending pickup or call through to quest bags to infer a task.
taxi.linkEpoch=nil
local requests,lists,seen,clock
local function roster(n)
    requests,lists,seen,clock={},0,{},0
    list,units,owners={},{},{}
    for i=1,n do
        local id="unit"..i
        list[id],units[id]=false,unit(id,"Bystander")
    end
    Inspect.Time={Frame=function() return clock end,Real=function() return clock end}
    Inspect.Unit.List=function()
        lists=lists+1
        -- Standard API snapshot. Mutations to the roster between ticks
        -- do not retroactively mutate what the original List returned.
        local out={}
        for k,v in pairs(list) do out[k]=v end
        return out
    end
    Inspect.Unit.Detail=function(ids)
        local data,n={},0
        for id in pairs(ids) do
            seen[id]=(seen[id] or 0)+1
            data[id],n=units[id],n+1
        end
        requests[#requests+1]={at=clock,n=n}
        return data
    end
    local s=scene()
    s.at,s.task=0,nil
    return s
end
local function pulse(observer,s,t)
    clock,s.at=t,t
    observer:update(s,t)
end
assert(taxi.newSurvey,"missing bounded observer")

do
    -- Keep the one field alias scoped to the current title, area and
    -- zone, including independent private selection and name probes.
    local s=roster(1)
    s.objective.description="Kill Abyssal Darktide Cultists"
    s.quest.name="Abyssal Darktide Cultists"
    local t=units.unit1
    t.name,t.zone,t.relation,t.coordX="Darktide Warblade",nil,"hostile",205
    s.target=t
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local stage=q.book.stages[1]
    assert(stage.unzoned.hints==0 and stage.selection.hints==0,"role without a zone")
    t.zone=s.player.zone
    s.quest.name="A different title"
    for i=1,30 do pulse(q,s,i/5) end
    assert(q.book.stages[2] and not q.scene.plan.role and #q.book.rows==0,"stale role")
    s.quest.name="Abyssal Darktide Cultists"
    t.coordX=10
    for i=31,60 do pulse(q,s,i/5) end
    assert(q.book.stages[3].selection.hints==0 and #q.book.rows==0)
end

do
    -- The normalizer is shared with live matching and action labels.
    -- Compare with the previous rule on all bytes, including embedded
    -- zeros, punctuation at either end, apostrophes and many separators.
    local function before(text)
        return text:lower():gsub("[^%w']+", " "):match("^%s*(.-)%s*$")
    end
    assert(taxi.words(nil)=="" and taxi.words(false)=="" and taxi.words("")=="")
    for i=0,255 do
        local b=string.char(i)
        for _,v in ipairs({b,b.."A"..b,"Cat's"..b.."  Cradle!!",b..b..b}) do
            assert(taxi.words(v)==before(v) and select("#",taxi.words(v))==1)
        end
    end
    -- Reusing the resolved group must give the same answers as the
    -- three individual predicates, including ordinary and age variants.
    local cases={
        {"Kill Wild Beast Creatures","Wild-Beast Scout","Wild Beast","Wild Beast Scout Chief"},
        {"Kill leaders of the Goblin War Council","Leader of the Goblin War Council",
            "GOBLIN  WAR COUNCIL LEADER!","Goblin War Council Guard"},
        {"Kill Wolves","WOLF","Wolf Pup","Timber Wolf","Wolf Guard","Cub"},
        -- A plural can match one extra prefix OR an age suffix. The raw
        -- separator count also includes exterior punctuation. Reuse this
        -- plan after a very long miss so neither gets filtered out.
        {"Kill Oak Wolves","A long label unrelated to the current objective",
            " / Blighted--Oak  Wolf!! ","<Oak - Wolf Pup>","Oak Wolves","Blighted Oak Wolf Pup"},
        {"Kill Faeries","Faerie","Faery","Faerie Sentry","Blossom Faerie"},
    }
    for _,row in ipairs(cases) do
        local s=roster(1)
        s.objective.description=row[1]
        local plan=taxi.surveyPlan(s,0)
        assert(plan and plan.subject and plan.hunt)
        for i=2,#row do
            local name=row[i]
            local old=taxi.matches(plan.subject,name) or taxi.leaderName(plan.subject,name)
                or taxi.familyName(plan.subject,name)
            assert((taxi.discoveryHuntName(plan,name) or false)==(old or false))
        end
    end
end

do
    -- An uninflected faction plus a role can be a useful search hint.
    -- Only the three observed labels qualify. Invent the scene, location
    -- and IDs, and prove both zone branches leave gameplay unchanged.
    local s=roster(8)
    s.objective.description="Kill Awakened at the Test Gate 0/8"
    local names={"Awakened Devotee","AWAKENED CORRUPTOR","Awakened Patrolman",
        "Awakened Captain","Unawakened Devotee","Awakened Corrupter",
        "Awakened Devotee Captain","Awakenedness"}
    for i,name in ipairs(names) do
        local t=units["unit"..i]
        t.name,t.coordX,t.relation=name,210,"hostile"
        assert(not taxi.targetReason(s,t),"a search hint changed active matching")
        if i==3 then t.zone=nil end
    end
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local stage=q.book.stages[1]
    assert(stage.variants==2 and stage.unzoned.variants==1,"missed collective role hints")
    assert(#q.book.rows==2 and q.book.counts.unrelated==5 and q.book.counts.zone==1)
    assert(stage.unzoned.examples[1].name==names[3] and not stage.unzoned.examples[1].zone)
    assert(not q.scene.follow and not s.target and not s.nearby and not s.contribution.attempts)
    assert(stage.candidate+stage.distant==0 and lists==1 and #requests==1 and requests[1].n==8)
    local t=units.unit1
    local plan=taxi.discoveryPlan(s)
    local m=s.objective.indicator[1]
    t.coordX=0
    assert(taxi.reviewUnit(plan,s,t,t.id,false,m)=="unrelated")
    t.coordX,t.relation=210,"friendly"
    assert(taxi.reviewUnit(plan,s,t,t.id,false,m)=="unrelated")
    assert(not taxi.discoveryHint(taxi.discoveryPlan(scene("Kill Awakened Devotee")),"Awakened Patrolman"))
    assert(not taxi.discoveryHint(taxi.discoveryPlan(scene("Destroy Awakened")),"Awakened Devotee"))
end

do
    -- A false specifier is present. Check the pre-existing target at each
    -- successful list and again when a matching ID is actually requested.
    -- Its samples must never create a candidate, new request or saved ID.
    local s=roster(1)
    s.objective.description="Kill Awakened"
    local t=unit("unit1","Awakened Devotee",200)
    t.relation,t.zone="hostile",nil
    s.target=t
    local u=units.unit1
    u.name,u.coordX,u.relation,u.zone=t.name,201,"hostile",nil
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local stage=q.book.stages[1]
    local a=assert(stage.selection,"no comparison against the current selection")
    assert(a.checks==1 and a.listed==1 and a.hints==1 and a.listedHints==1)
    assert(a.requests==1 and a.sameName==1 and a.noZone==1)
    local e=a.example
    assert(e.name==t.name and e.reason=="name_variant" and e.listed and e.zoneKnown==false)
    assert(e.x==200 and e.y==10 and e.z==0 and e.px==0 and e.py==10 and e.pz==0)
    assert(e.mx==211.81 and e.radius==50 and not e.id and not e.zone and not e.spec)
    assert(stage.unzoned.examples[1].x==201 and not t.zone and not u.zone)
    -- Same spelling, different ID on all four comparisons. Restore the
    -- ID before the next full sweep, but change the returned name.
    t.id,t.coordX="other",205
    for i=1,149 do pulse(q,s,i/5) end
    t.id,u.name="unit1","Unrelated"
    pulse(q,s,30)
    assert(a.checks==6 and a.listed==2 and a.hints==6 and a.listedHints==2)
    assert(a.requests==2 and a.sameName==1 and a.noZone==1 and a.example.x==200)
    assert(lists==6 and #requests==2 and seen.unit1==2 and not seen.other)
    assert(#q.book.rows==0 and stage.candidate+stage.distant==0 and stage.named==0)
    assert(not s.nearby and not s.contribution.attempts and s.target==t and not q.scene.follow)
end

do
    -- A matching selected name can be missing from the list entirely.
    -- An unrelated same-name listing under a different ID supplies no
    -- corroboration. A later event is independent of list membership.
    local s=roster(1)
    s.objective.description="Kill Wolves"
    local t=unit("chosen","Wolf",204)
    t.relation="hostile"
    s.target=t
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local a=q.book.stages[1].selection
    assert(a.checks==1 and a.hints==1 and a.listed==0 and a.listedHints==0)
    assert(a.example.zoneKnown and not a.example.listed and a.example.reason=="subject")
    assert(a.requests==0 and not seen.chosen and #requests==1 and not q.book.rows[1])
    units.chosen=unit("stale","Wolf",204)
    q:notify("full",{chosen=false},.12)
    pulse(q,s,.2)
    assert(a.requests==1 and a.sameName==0 and a.noZone==0)
    units.chosen.id,units.chosen.availability="chosen","partial"
    q:notify("full",{chosen=false},.25)
    pulse(q,s,.4)
    assert(a.requests==2 and a.sameName==0 and a.noZone==0 and a.listed==0)
    assert(s.target==t and #requests==3 and lists==1 and not q.book.rows[1])
end

do
    -- A player, owned or partial unit, invalid health, foreign zone or
    -- hostile with no usable name must not supply a private example.
    for _,change in ipairs({{"player",true},{"owner","someone"},{"zone","z2"},
        {"relation","friendly"},{"pvp",true},{"offline",true},{"availability","partial"},
        {"blocked",true},{"tagged","other"},{"id","me"},{"id",""},{"health",0},
        {"health",0/0},{"name",""},{"name",string.rep("a",65)}}) do
        local s=roster(0)
        s.objective.description="Kill Wolves"
        local t=unit("selected","Wolf",210)
        t.relation="hostile"
        t[change[1]]=change[2]
        s.target=t
        local q=taxi.newSurvey(8)
        pulse(q,s,0)
        assert(lists==1 and not q.book.stages[1].selection and not requests[1])
    end
    -- A private example must be whole, even when the first selection is
    -- outside the list. A later scene cannot inherit any earlier sample.
    local s=roster(0)
    s.objective.description="Kill Wolves"
    local t=unit("private","Wolf",180)
    t.relation,t.coordY="hostile",nil
    s.target=t
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local a=assert(q.book.stages[1].selection,"missing selected name without height")
    assert(a.hints==1 and not a.example)
    t.coordY,t.coordX,s.player.coordX=12,182,1
    for i=1,30 do pulse(q,s,i/5) end
    assert(a.hints==2 and a.example.y==12 and a.example.px==1 and a.example.x==182)
    s.contribution,s.target={},nil
    for i=31,60 do pulse(q,s,i/5) end
    assert(not q.book.stages[2].selection and a.hints==2 and not requests[1])
end

do
    -- A crowd of identical role names with real specifiers used to
    -- repeat two lookups per detail despite retaining just three labels.
    -- Record later samples as unchecked. No past owner result is reused.
    local s=roster(96)
    s.objective.description="Kill Awakened"
    local names={"Awakened Devotee","Awakened Corruptor","Awakened Patrolman"}
    for i=1,96 do
        local id="unit"..i
        units[id].name,units[id].relation,units[id].coordX=names[i%3+1],"hostile",210
        list[id],owners["ref"..i]="ref"..i,id
    end
    local saved,n=Inspect.Unit.Lookup,0
    Inspect.Unit.Lookup=function(spec) n=n+1 return saved(spec) end
    local q=taxi.newSurvey(8)
    for i=0,11 do pulse(q,s,i/5) end
    local a=q.book.stages[1]
    assert(n==6,"repeated role specifiers multiplied the lookup budget")
    assert(a.rows==96 and a.named==96 and a.variants==3 and a.uncheckedVariants==93)
    assert(#q.book.rows==3 and a.candidate+a.distant==0 and #requests==12)
    Inspect.Unit.Lookup=saved
end

do
    -- New scenes, rebound tokens and owned pets must not replenish a
    -- whole study's speculative lookup allowance. A genuine exact name
    -- must still receive its normal safety checks after that allowance.
    local s=roster(0)
    s.objective.description="Kill Awakened"
    local saved,n=Inspect.Unit.Lookup,0
    Inspect.Unit.Lookup=function(spec) n=n+1 return saved(spec) end
    local q=taxi.newSurvey(8)
    local u=unit("one","Awakened Devotee",210)
    u.relation="hostile"
    units.one,owners.focus,owners["focus.owner"]=u,"one","somebody"
    pulse(q,s,0)
    for i=1,12 do
        if i==7 then s.contribution={} pulse(q,s,1.3) end
        q:notify("full",{one="focus"},i/5-.01)
        pulse(q,s,i/5)
    end
    assert(n==16,"owner failures or scene swaps refilled the reference allowance")
    local a=q.book.stages[2]
    assert(q.book.counts.owned==8 and a.uncheckedVariants==4 and not a.variants)
    assert(#q.book.rows==8 and not a.selection and not s.nearby)
    owners["focus.owner"],u.name,u.coordX=nil,"Awakened",10
    q:notify("full",{one="focus"},2.55)
    pulse(q,s,2.6)
    assert(n==18 and a.candidate==1 and q.book.rows[9].reason=="candidate")
    Inspect.Unit.Lookup=saved
end

do
    -- The plural admits both spellings. Either role form must remain a
    -- rejected observation, never an active target or an inferred kill.
    local s=roster(5)
    s.objective.description="Kill Faeries"
    local names={"Faerie Sentry","Faery Sentry","Faerieling Sentry","Faerie Sentry Guard","Faerie Scout"}
    for i,name in ipairs(names) do
        local id="unit"..i
        local u=unit(id,name,i==5 and 150 or 210)
        u.relation="hostile"
        units[id]=u
        assert(not taxi.targetReason(s,u))
    end
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local stage=q.book.stages[1]
    assert(q.book.counts.name_variant==2 and stage.variants==2,"lost alternate Faerie spelling")
    assert(q.book.counts.unrelated==3 and #q.book.rows==2 and stage.named==5)
    assert(not s.target and not s.nearby and not q.scene.follow and stage.candidate+stage.distant==0)
end

do
    -- Zone missing on an otherwise full response is different from a
    -- reported foreign zone. This mixed roster has one same-zone bystander.
    -- Neither the player nor partial/foreign rows can supply a place.
    local s=roster(10)
    s.objective.description="Kill Faeries"
    local q=taxi.newSurvey(16)
    for i=1,10 do
        local u=units["unit"..i]
        u.zone,u.name,u.relation=nil,"Faerie","hostile"
    end
    local first=units.unit1
    first.name,first.type,first.coordX="Faerie Sentry","t0000000000000004",180
    units.unit2.coordX,units.unit2.coordY=120,11
    units.unit3.name,units.unit3.coordX,units.unit3.coordY="Satyr Sentry",210,nil
    units.unit4.name,units.unit4.coordX="Bystander",0/0
    units.unit5.player=true
    units.unit6.zone="elsewhere"
    units.unit7.availability="partial"
    units.unit8.owner="privateOwner"
    units.unit9.zone,units.unit9.name="z1","Traveller"
    units.unit10.name,units.unit10.coordZ="Faerie Ranger",nil
    -- A string specifier must not lead to extra lookups in this branch.
    list.unit1="focus"
    local lookup=Inspect.Unit.Lookup
    Inspect.Unit.Lookup=function() error("unexpected missing-zone lookup") end
    pulse(q,s,0)
    local stage=q.book.stages[1]
    local a=assert(stage.unzoned,"missing diagnostics for names without zones")
    assert(stage.named==1 and stage.detail.namedNoZone==6 and stage.detail.namedWrongZone==1)
    assert(a.checked==5 and a.distinctIDs==6 and not a.limitedIDs and a.xz==4 and a.xyz==3)
    assert(a.farXZ==2 and a.far3D==2 and a.inside==2)
    assert(a.hints==3 and a.variants==2 and a.hintXYZ==2 and a.hintInside==1)
    assert(#a.examples==3 and #q.book.rows==0 and not q.scene.follow)
    local examples={}
    for _,v in ipairs(a.examples) do
        examples[v.name]=v
        assert(not v.id and not v.zone and not v.spec and not v.owner and not v.paired)
    end
    local row=assert(examples["Faerie Sentry"])
    assert(row.reason=="name_variant" and row.template==first.type and row.x==180 and row.y==10 and row.z==0)
    assert(row.px==0 and row.py==10 and row.pz==0 and row.mx==211.81 and row.radius==50)
    assert(examples.Faerie.reason=="subject" and not examples["Faerie Ranger"].x)
    -- A later complete sample replaces the whole example. It may not
    -- borrow the old observer or combine two incomplete positions.
    local nextUnit=units.unit10
    nextUnit.coordX,nextUnit.coordZ,s.player.coordX=200,1,6
    pulse(q,s,.2)
    q:notify("full",{unit10=false},.36)
    pulse(q,s,.37)
    Inspect.Unit.Lookup=lookup
    assert(#requests==2 and lists==1 and q.stats.rows==11 and q.stats.errors==0)
    assert(a.distinctIDs==6 and a.hints==4 and a.hintInside==2 and #a.examples==3)
    for _,v in ipairs(a.examples) do
        if v.name=="Faerie Ranger" then assert(v.px==6 and v.x==200 and v.z==1) end
    end
    assert(not first.zone and not s.target and not s.nearby and not s.contribution.attempts)
    assert(stage.named==1 and stage.positioned==1 and stage.far3D==0 and stage.variants==nil)
    assert(stage.candidate+stage.distant+stage.pairs==0 and not q.book.rows[1])
    s.player.zone="z2"
    pulse(q,s,.45)
    assert(not q.book.stages[2].unzoned and not q.book.rows[1])
end

do
    -- Long, distinct strings dominated the synthetic missing-zone path.
    -- Both labels would normalize to the same subject if inspected.
    -- Skip text over the role limit, but keep its numeric measurements.
    local s=roster(2)
    s.objective.description="Kill Faeries"
    units.unit1.name,units.unit1.zone="Faerie"..string.rep("!",58),nil
    units.unit2.name,units.unit2.zone="Faerie"..string.rep("!",59),nil
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local a=q.book.stages[1].unzoned
    assert(a.xz==2 and a.xyz==2 and a.hints==1,"long labels consumed the text budget")
    assert(a.checked==1 and #a.examples==1 and #a.examples[1].name==64)
end

do
    -- Crowds can send many different role names. One scene retains
    -- four examples and a bounded lower bound on distinct live IDs.
    local s=roster(70)
    s.objective.description="Kill Faeries"
    for i=1,70 do
        local u=units["unit"..i]
        u.name,u.zone,u.relation="Faerie Guard"..string.rep("a",math.min(i,20)),nil,"hostile"
    end
    local q=taxi.newSurvey(8)
    for i=0,10 do pulse(q,s,i/5) end
    local a=q.book.stages[1].unzoned
    assert(#a.examples==4 and a.distinctIDs==64 and a.limitedIDs and a.hints==70)
    assert(#q.book.rows==0 and #requests==9 and lists==1 and q.stats.rows==70)
end

do
    -- Public maps can suggest a species followed by a role. Only save
    -- a local, live hostile in the current circle for later review. The
    -- player can be outside the area. A shared noun is never kill credit.
    local s=roster(8)
    s.objective.description="Kill Sandcrawlers"
    for i=1,8 do
        local id="unit"..i
        units[id]=unit(id,"Sandcrawler Warden",210)
        units[id].relation="hostile"
    end
    units.unit2.coordX=155
    units.unit3.name="Sandcrawler Warden Guard"
    units.unit4.name="Sandcrawlerling Warden"
    units.unit5.relation="friendly"
    units.unit6.health=0
    units.unit7.owner="another"
    units.unit8.player=true
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local stage=q.book.stages[1]
    assert(q.book.counts.name_variant==1 and stage.variants==1,"lost in-area species and role")
    assert(stage.candidate==0 and stage.distant==0 and not q.scene.follow)
    local row=q.book.rows[1]
    assert(#q.book.rows==1 and row.reason=="name_variant" and row.name=="Sandcrawler Warden")
    assert(row.x==210 and row.mx==211.81 and row.radius==50 and not row.id)
    assert(not taxi.targetReason(s,units.unit1) and not s.target and not s.nearby)
    -- Identical names cannot cache a previous location or ownership.
    s.objective.indicator=nil
    q:notify("full",{unit1=false},.1)
    pulse(q,s,.2)
    assert(q.stats.rows==9 and #q.book.rows==1 and stage.changedMarker)
    s.objective.indicator={{x=0/0,z=0,radius=50}}
    q:notify("full",{unit1=false},.25)
    pulse(q,s,.4)
    assert(#q.book.rows==1,"invalid center admitted a name variant")
end

do
    -- Repeated names must not crowd actual matches out of the 64-row
    -- evidence ring. Count every sample but keep one example per spelling
    -- and at most one batch of speculative locations across the window.
    local s=roster(0)
    s.objective.description="Kill Sandcrawlers"
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local function arrival(i,name)
        local t=unit("visitor",name,210)
        t.relation="hostile"
        units.visitor=t
        q:notify("full",{visitor=false},i/5)
        pulse(q,s,i/5)
    end
    arrival(1,"Sandcrawler Warden")
    arrival(2,"Sandcrawler Warden")
    assert(#q.book.rows==1 and q.book.stages[1].variants==2)
    for i=3,15 do arrival(i,"Sandcrawler Guard"..string.char(65+i)) end
    assert(#q.book.rows==8 and q.book.stages[1].variants==15)
    arrival(16,"Sandcrawler Pup")
    assert(q.book.rows[9].reason=="distant" and q.book.stages[1].distant==1)
end

do
    -- A purpose clause used to become part of the target name. Long
    -- instructions silently produced no scan, short ones missed every
    -- real noun. Exercise the observer, including the active-call boundary.
    local s=roster(4)
    s.objective.description="Light the Harbor Lamps so North Coast Lookouts can guide returning ships through fog 2/5"
    s.objective.countDone=2
    units.unit1=unit("unit1","Harbor Lamp",150)
    units.unit2=unit("unit2","North Coast Lookout")
    units.unit3=unit("unit3","Harbor Lamp Keeper")
    units.unit4=unit("unit4","Lamp")
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    assert(lists==1 and q.stats.rows==4,"purpose clause suppressed the unit survey")
    assert(q.book.counts.distant==1 and q.book.counts.unrelated==3)
    assert(#q.book.rows==1 and q.book.rows[1].name=="Harbor Lamp")
    assert(q.book.stages[1].label=="Light the Harbor Lamps so North Coast Lookouts can guide returning ships through fog #/#")
    assert(not taxi.planTask(s) and not taxi.interactTarget(s,units.unit1))
    assert(not s.task and not s.nearby and not s.target and not s.contribution.attempts)
    s.objective.description="Repair Harbor Lamps so guards can see 2/5"
    pulse(q,s,6)
    assert(q.book.stages[2].distant==1,"short clause leaked into the search name")
end

do
    -- A tool, multiple goals or an incomplete clause supplies no single
    -- safe name. Never drop the tool or shorten an oversized object name.
    for _,description in ipairs({
        "Light lamps with a torch so guards can see",
        "Light lamps so guards can see using a torch",
        "Light lamps and candles so guards can see",
        "Light lamps so guards can see and open the gate",
        "Light lamps so", "Light lamps so guards can", "Light lamps so guards escape",
        "Light lamps so guards can see so scouts can return",
        "Light "..string.rep("x",65).." so guards can see"
    }) do
        local s=roster(1)
        s.objective.description=description
        local q=taxi.newSurvey(8)
        pulse(q,s,0)
        assert(lists==0 and q.stats.rows==0 and q.book.stages[1].marker,description)
    end
end

do
    local s=roster(0)
    s.contribution.pendingPickup={name="leave this alone"}
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    assert(lists==1 and #requests==0)
    units.a,units.b=unit("a",nil,198),unit("b","Storm Legion Automaton")
    units.c=unit("c")
    units.c.relation="hostile"
    units.d=unit("d")
    units.d.player=true
    for i=1,200 do q:notify("full",{a=false,b=false,c=false,d=false},.01) end
    pulse(q,s,.2)
    assert(#requests==1 and requests[1].n==4 and seen.a==1)
    local counts=q.book.counts
    assert(counts.distant==1 and counts.spelling==1 and counts.relation==1 and counts.player==1)
    assert(#q.book.rows==3 and q.stats.duplicates>0)
    for _,row in pairs(q.book.rows) do
        assert(not row.id and not row.player and not row.actor and not row.spec)
        assert(row.quest=="qa" and row.slot==3 and row.zone=="z1" and row.radius==50)
        if row.reason=="distant" then
            assert(row.x==198 and row.horizontal==198 and row.spatial==198 and row.dy==0)
        end
    end
    assert(not s.task and not s.nearby and not s.target and not s.contribution.attempts)
    assert(s.contribution.pendingPickup.name=="leave this alone")
    q:notify("full",{a=false,b=false},.21)
    q:notify("partial",{a=false},.22)
    q:notify("none",{b=false},.23)
    pulse(q,s,.45)
    assert(seen.a==1 and seen.b==1 and #requests==1)
    -- The API can reuse a key with a new owner. It must be re-read.
    owners.focus,owners["focus.owner"]="a","owner"
    q:notify("full",{a="focus"},.46)
    pulse(q,s,.65)
    assert(seen.a==2 and counts.owned==1)
end

for _,batch in ipairs({8,16,24}) do
    local s=roster(480)
    local q=taxi.newSurvey(batch)
    pulse(q,s,0)
    -- None can precede the incremental visit to a row in an older
    -- snapshot. Suppress an old ID even if it has not been queued yet.
    local removed=next(list)
    while seen[removed] do removed=next(list,removed) end
    list[removed]=nil
    q:notify("none",{[removed]=false},.001)
    local urgent=0
    for frame=1,24*60 do
        local t=frame/60
        if frame%4==1 then
            urgent=urgent+1
            local id="arrival"..urgent
            units[id]=unit(id,nil,urgent)
            q:notify("full",{[id]=false},t)
        end
        pulse(q,s,t)
    end
    assert(not seen[removed] and seen.arrival1,"lost urgent work or revived a removal")
    for id in pairs(list) do assert(seen[id],"normal queue starved") end
    assert(lists==1 and #q.book.rows<=64 and q.stats.peak<=384)
    -- More than 48 new rows in a rolling second or a token windfall
    -- after 12 seconds of missed frames would cause a visible hitch.
    local left,sum=1,0
    for _,r in ipairs(requests) do
        while requests[left].at<=r.at-1+1e-8 do sum=sum-requests[left].n left=left+1 end
        sum=sum+r.n
        assert(sum<=48 and r.n<=batch,"excess survey rate")
    end
    local before=#requests
    pulse(q,s,36)
    pulse(q,s,36.001)
    assert(#requests<=before+1 and lists==2)
end

do
    local s=roster(0)
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    list.missed,units.missed=false,unit("missed")
    for i=1,301 do pulse(q,s,i/10) end
    assert(seen.missed and requests[1].at<8,"slow recovery on missing availability event")
    assert(q.stats.diffNew==1 and q.stats.comparisons==1,"missing recovery diagnostics")
    assert(lists<=3,"unnecessary repeated membership checks after a match")
    for _,case in ipairs({"actor","role","zone","shard","contribution","stage","counter",
                           "clock","gap","missing","link","secure","combat"}) do
        local old=scene()
        old.at,old.task=0,nil
        local trial=taxi.newSurvey(8)
        pulse(trial,old,1)
        trial:notify("full",{ghost=false},1.01)
        local now=1.2
        if case=="actor" then old.player.id="other"
        elseif case=="role" then old.player.role=2
        elseif case=="zone" then old.player.zone="other"
        elseif case=="shard" then old.player.shard="other"
        elseif case=="contribution" then old.contribution={}
        elseif case=="stage" then old.index=4
        elseif case=="counter" then old.objective.count=6
        elseif case=="clock" then now=.9
        elseif case=="gap" then now=1.5
        elseif case=="missing" then trial:update(nil,1.02)
        elseif case=="link" then taxi.linkEpoch=8
        elseif case=="secure" then Inspect.System.Secure=function() return true end
        elseif case=="combat" then old.player.combat=true end
        pulse(trial,old,now)
        assert(not seen.ghost,"survived "..case)
        taxi.linkEpoch=nil
        Inspect.System.Secure=function() return false end
    end
end

do
    local s=roster(0)
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local huge={}
    for i=1,2000 do huge["event"..i]=false end
    q:notify("full",huge,.02)
    assert(q.stats.overflows>0 and q.stats.peak<=384)
    for i=1,40 do q:notify("full",{["urgent"..i]=false},.1) end
    q:notify("none",huge,.15)
    -- An oversized invalidation has an unknown tail. Drop the whole
    -- transient generation instead of risking a stale candidate.
    pulse(q,s,.2)
    assert(not seen.urgent1)
    Inspect.Unit.List=function() error("not ready") end
    pulse(q,s,31)
    assert(q.stats.errors>0)
    assert(not pcall(taxi.newSurvey,48))
end

do
    -- A far nonmatching body proves only that the API returned a point.
    -- Separate known names, partial rows, vertical distance and the actual
    -- objective result. The ring must never imply unobserved unit counts.
    local s=roster(6)
    units.unit1=unit("unit1","Something else",160)
    units.unit2=unit("unit2",nil,120)
    units.unit2.coordY=11
    units.unit3=unit("unit3",nil,170)
    units.unit3.availability="partial"
    units.unit4.name=nil
    units.unit5.coordY=nil
    units.unit6.player=true
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local summary=q.book.stages[1]
    assert(summary.rows==6 and summary.candidate==0 and summary.distant==1)
    assert(summary.positioned==3 and summary.farXZ==1 and summary.far3D==2)
    assert(summary.named==3 and summary.unknownHeight==1 and summary.partial==1)
    assert(summary.sweeps==1 and summary.label=="Disable Storm Legion Automata")
    assert(q.book.rows[1].dy==1 and q.book.rows[1].spatial>120)
    pulse(q,s,.2)
    assert(summary.sweeps==1)
    s.at=.2
    q:notify("full",{stale=false},.21)
    q:update(s,.55)
    assert(not q.scene and not seen.stale,"350 ms observation expiry")
    for i=1,50 do
        s.index=i
        pulse(q,s,.56+i*.2)
    end
    assert(#q.book.stages<=16)
end

do
    -- Player protection remains independent of optional discovery. Do
    -- not seed a list while low, casting, ambiguous or completing an IA.
    for _,state in ipairs({"health","casting","ambiguous","complete","dead","personal","marker"}) do
        local s=roster(12)
        local q=taxi.newSurvey(8)
        if state=="casting" then s.casting=true
        elseif state=="health" then s.player.health=32
        elseif state=="ambiguous" then s.ambiguous=true
        elseif state=="dead" then s.player.health=0
        elseif state=="complete" then s.quest.complete=true
        elseif state=="personal" then s.quest.domain=nil
        elseif state=="marker" then s.objective.description="Travel to the camp" end
        pulse(q,s,0)
        assert(lists==0 and #requests==0,state)
    end
    local s=roster(10)
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    q:notify("full",{stale=false},.02)
    s.player.coordX=340
    pulse(q,s,.2)
    assert(not seen.stale and not q.scene.urgent.first)
    s.objective.description="Disable Storm Legion Automata 1/5"
    s.objective.countDone=1
    pulse(q,s,.4)
    local reset=q.stats.resets
    s.objective.description="Disable Storm Legion Automata 2/5"
    s.objective.countDone=2
    pulse(q,s,.6)
    assert(q.stats.resets==reset)
end

do
    -- Reconcile membership while an older population is still queued.
    -- Query the new ID promptly without rechecking all existing bystanders.
    local s=roster(1920)
    local q=taxi.newSurvey(8)
    for i=0,8*60 do
        if i==240 then list.missed,units.missed=false,unit("missed") end
        pulse(q,s,i/60)
    end
    assert(seen.missed==1 and lists==2,"slow missed-event recovery in a crowd")
    for _,n in pairs(seen) do assert(n==1,"unexpected repeated details") end
    -- Cancel an ID while a diff is in flight. A late enumeration should
    -- not treat an identity removed from the client as a new unit.
    s=roster(960)
    q=taxi.newSurvey(8)
    for i=0,6*60-1 do pulse(q,s,i/60) end
    for i=1,50 do list["new"..i]=false end
    pulse(q,s,6)
    local gone={}
    for i=1,50 do
        local id="new"..i
        if not seen[id] then gone[id]=false end
    end
    assert(next(gone))
    q:notify("none",gone,6.01)
    for i=361,480 do pulse(q,s,i/60) end
    for id in pairs(gone) do assert(not seen[id],"resurrected a removed diff ID") end
end

do
    -- Resolve the quest once. Unrelated unit names never need to parse
    -- a kill instruction again. The name screen may not cache a position,
    -- owner, availability result, health or relation for a future unit.
    local s=roster(48)
    s.objective.description="Kill the scouts 0/5"
    for id,t in pairs(units) do t.name="Bystander "..id end
    local calls,original=0,taxi.killSubject
    taxi.killSubject=function(o) calls=calls+1 return original(o) end
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local initial=calls
    for i=1,12 do pulse(q,s,i/10) end
    assert(initial<8 and calls==initial,"reparsed bystanders")
    taxi.killSubject=original
    local plan=taxi.discoveryPlan(s)
    local wolf=unit("unit","Roaming Scout")
    wolf.relation="friendly"
    assert(taxi.reviewUnit(plan,s,wolf,wolf.id,false)~="candidate")
    wolf.relation="hostile"
    assert(taxi.reviewUnit(plan,s,wolf,wolf.id,false)=="candidate")
    wolf.owner="new"
    assert(taxi.reviewUnit(plan,s,wolf,wolf.id,false)~="candidate")
    -- Special collective/family rules still call the actual area filter.
    s.objective.description="Kill leaders of the Goblin War Council"
    s.objective.indicator={{x=4,y=10,z=0,radius=30}}
    local leader=unit("boss","Goblin War Council Leader")
    leader.relation="hostile"
    review(s,leader,"candidate","hunt")
    s.objective.description="Kill Dark Forest creatures"
    local family=unit("spawn","Dark Forest Beast")
    family.relation="hostile"
    review(s,family,"candidate","hunt")
end

do
    -- A single distant point is weak evidence. Reserve at most one ID
    -- for a fresh second read, charge the existing budget, never extend
    -- its deadline and never infer active authority from the pair.
    for _,case in ipairs({"repeat","owner","changed","partial","stale","near","removed","slow"}) do
        local s=roster(0)
        units.far,list.far=unit("far",nil,160),false
        units.far.type="t000000000000000A"
        local q=taxi.newSurvey(case=="slow" and 24 or 8)
        pulse(q,s,0)
        assert(q.book.counts.distant==1)
        if case=="owner" then units.far.owner="other"
        elseif case=="changed" then units.far.type="t000000000000000B"
        elseif case=="partial" then q:notify("partial",{far=false},.01)
        elseif case=="removed" then q:notify("none",{far=false},.01)
        elseif case=="near" then units.far.coordX=10
        else units.far.coordX=159 end
        q:update(s,.17)
        assert(#requests==1,"reused same player sample")
        pulse(q,s,case=="stale" and .35 or .2)
        pulse(q,s,.36)
        pulse(q,s,.6)
        local stage=q.book.stages[1]
        assert(stage.pairs==(case=="repeat" and 1 or 0),case)
        if case=="repeat" then
            local row=q.book.rows[q.book.last]
            assert(row.paired and row.elapsed==.2 and row.motion==1 and seen.far==2)
            assert(stage.rechecks==1)
        end
        if case=="slow" or case=="removed" or case=="partial" or case=="stale" then
            assert(seen.far==1,case)
        end
        assert(not s.nearby and not s.target and not taxi.linkEpoch)
    end
end

do
    -- With a coarse timer, zero measured List time does not mean a
    -- free scan. Keep the two bulk requests on distinct rendered frames.
    local s=roster(24)
    local q=taxi.newSurvey(8)
    Inspect.Time.Real=function() return 901 end
    q:update(s,0,901)
    assert(lists==1 and #requests==0 and q.stats.deferred==1,"combined bulk calls at clock resolution")
    q:update(s,.016,901)
    assert(lists==1 and #requests==1 and requests[1].n==8)
    -- Combat between the list and next frame must discard pending IDs.
    s=roster(24)
    q=taxi.newSurvey(8)
    q:update(s,0,0)
    s.player.combat=true
    q:update(s,.016,0)
    assert(lists==1 and #requests==0 and not q.scene)
end

do
    -- A slow List result cannot be preempted. Never stack Detail on it
    -- if the real elapsed time has spent the allowance. Normal progress
    -- resumes on the very next frame even under a large time offset.
    local s=roster(500)
    local q=taxi.newSurvey(8)
    Inspect.Time.Real=function() return 999.0002 end
    q:update(s,0,999)
    assert(lists==1 and #requests==0 and q.stats.deferred==1,"detail stacked on slow List")
    q:update(s,.01,999.0002)
    assert(#requests==1 and requests[1].n==8)
    for i=1,1000 do q:notify("full",{["burst"..i]=false},.02) end
    assert(q.stats.overflows>0 and q.scene.urgent.size==192)
    q:notify("none",{burst1=false},.02)
    assert(q.scene==nil,"missed removal in oversized frame")
    local second=roster(200)
    local z=taxi.newSurvey(8)
    pulse(z,second,0)
    for i=1,32 do
        units["extra"..i]=unit("extra"..i)
        z:notify("full",{["extra"..i]=false},.01)
    end
    for i=1,30 do pulse(z,second,i/10) end
    assert(z.stats.urgentRows==32 and z.stats.normalRows>32)
    assert(z.stats.urgentWait<=1.61 and z.stats.oldest>z.stats.urgentWait)
end

do
    -- Never schedule another detail request after a List consumes the
    -- final fraction of the real-time window, even if under 150 us.
    local s=roster(24)
    local q=taxi.newSurvey(8)
    q.stopReal=1000
    Inspect.Time.Real=function() return 1000 end
    q:update(s,0,999.99995)
    assert(lists==1 and #requests==0,"detail started after deadline")
end

do
    -- The marker is essential even when the search turns up no unit. Do
    -- not manufacture a unit location, retain a pointer to mutable marker
    -- data or count a moving character as a change to the marker.
    local s=roster(3)
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local summary=q.book.stages[1]
    assert(summary.marker and not q.book.rows[1] and summary.sweeps==1)
    assert(summary.marker.x==211.81 and summary.marker.radius==50)
    assert(summary.marker.distance==211.81 and summary.marker.elevation==105.66)
    s.player.coordX=10
    pulse(q,s,.2)
    assert(not summary.changedMarker and summary.marker.distance==211.81)
    s.objective.indicator[1].y=nil
    pulse(q,s,.4)
    assert(summary.changedMarker and summary.marker.y==115.66)
    s.index=4
    pulse(q,s,.6)
    assert(not q.book.stages[2].marker.y and not q.book.stages[2].marker.elevation)
    s.index,s.objective.indicator=5,nil
    pulse(q,s,.8)
    assert(not q.book.stages[3].marker)
    s.objective.indicator={{x=10,z=200}}
    pulse(q,s,1)
    assert(q.book.stages[3].changedMarker and q.book.stages[3].marker.z==200)
end

do
    -- Distinguish non-self far observations, paired names, repeated API
    -- IDs and actual subject matches. No ID escapes a scene. Saturate
    -- explicitly instead of growing without bound under sustained churn.
    local s=roster(600)
    for i=1,600 do units["unit"..i].coordX=150 end
    units.unit1.name=nil
    units.unit2.coordY=nil
    local q=taxi.newSurvey(8)
    for i=0,130 do pulse(q,s,i/10) end
    local stats=q.book.stages[1]
    assert(stats.namedFarXZ and stats.namedFarXZ==stats.farXZ-(seen.unit1 or 0))
    assert(stats.distinctFarIDs==512 and stats.limitedIDs and stats.distant==0)
    for i=131,155 do pulse(q,s,i/10) end
    assert(stats.farXZ==600 and stats.far3D==599 and stats.namedFar3D==598)
    assert(stats.maxNamed3D==150 and stats.namedFarXZ==599)
    assert(not q.book.rows[1])
end

-- Return a minimal, entirely fictional SavedVariables value to the
-- Preserve fresh observer endpoints even if no NPC is returned. The
-- zero-row case cannot be reconstructed from a later journal save.
do
    local s=roster(0)
    s.quest.name,s.quest.categoryName="Test site","Test region"
    s.player.locationName="West bank"
    local areas={{x=25,y=11,z=5,radius=6,id="privateID"},{x=2,z=0,radius=2}}
    s.objective.indicator=areas
    local q=taxi.newSurvey(8)
    q.stats.windowSeconds,q.stats.elapsed=60,0
    s.at=2
    q:update(s,2.125)
    local a=q.book.stages[1]
    local w=assert(a.observer,"no in-window observer snapshot")
    local first=w.first
    assert(w.samples==1 and first.x==0 and first.y==10 and first.z==0 and not w.last)
    assert(first.ageMs==125 and first.elapsedMs==0 and first.done==0)
    assert(first.health==100 and first.healthMax==100 and first.place=="West bank")
    assert(first.mx==2 and not first.my and first.mz==0 and first.radius==2)
    assert(a.questName=="Test site" and a.region=="Test region")
    assert(#a.areas==2 and a.areas[1].x==25 and a.areas[1].key==1 and not a.areas[1].id)
    assert(not a.areasLimited and not first.id and not first.name and not first.shard)
    assert(q.stats.rows==0 and #q.book.rows==0 and lists==1)
    -- A repeated or older cached sample cannot move the last position.
    q.stats.elapsed=.1
    q:update(s,2.2)
    assert(w.samples==1)
    s.player.coordX,s.player.locationName,s.player.health=19,"East bank",55
    s.objective.countDone=1
    q.stats.elapsed=.25
    pulse(q,s,2.25)
    local last=assert(w.last)
    assert(w.samples==2 and last.x==19 and last.done==1 and last.health==55 and last.mx==25)
    assert(last.ageMs==0 and last.elapsedMs==250 and last.place=="East bank")
    assert(first.x==0 and first.health==100 and first.mx==2 and a.changedMarker)
    s.at,s.player.coordX=2.23,18
    q:update(s,2.3)
    assert(w.samples==2 and last.x==19)
    -- Reuse only the latest table. A missing detail clears its previous
    -- value. The entry and initial indicators must stay immutable.
    areas[1].x=999
    s.objective.indicator,s.player.health,s.player.locationName=nil,63,nil
    q.stats.elapsed=.5
    pulse(q,s,2.5)
    assert(w.last==last and w.samples==3 and last.health==63 and last.healthMax==100 and not last.place)
    assert(not last.mx and not last.my and not last.mz and not last.radius and a.areas[1].x==25)
    -- Missing health fails the same hold as before. The last accepted
    -- observer stays intact, as it does when a frame expires.
    s.player.health,s.player.coordX=nil,99
    q:update(s,2.65)
    assert(not q.scene and w.samples==3 and last.x==18 and last.health==63)
    s.player.health=100
    q:update(s,2.9)
    assert(not q.scene and w.samples==3 and last.x==18)
    s.player.zone,s.player.coordX="z2",200
    q.stats.elapsed=1
    pulse(q,s,3)
    assert(q.book.stages[2].observer.first.x==200 and last.x==18)
    -- A single scene with many independent markers cannot grow storage
    -- without bound. Its true nearest center remains independently known.
    s.index,s.objective.indicator=42,{}
    for i=1,40 do s.objective.indicator[i]={x=240-i,z=0,radius=8} end
    q.stats.elapsed=1.25
    pulse(q,s,3.25)
    local other=q.book.stages[3]
    assert(#other.areas==8 and other.areasLimited and other.observer.first.mx==200)
    assert(other.marker.x==200 and not other.observer.last)
    s.player.combat=true
    pulse(q,s,3.4)
    assert(not q.scene and other.observer.samples==1 and lists==1)
end

do
    -- A cursor that used its last slot has no end-of-list evidence.
    -- A reset must freeze this prefix, even if the next list is empty.
    local s=roster(0)
    for i=1,64 do list[i]=false end
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    local book=q.book.stages
    assert(book[1].roster,"missing partial roster")
    local prefix=book[1].roster[1]
    assert(prefix.state=="partial" and prefix.numeric==64 and lists==1)
    s.index,list=8,{}
    pulse(q,s,.1)
    assert(#book[2].roster==0 and lists==1)
    for i=2,50 do pulse(q,s,i/10) end
    assert(prefix.state=="partial" and lists==2 and #requests==0)
    assert(book[2].roster[1].state=="complete" and book[2].sweeps==1)
end

do
    -- A comparison can run while the normal queue is saturated. It
    -- gets 32 visits at most. Actor IDs and non-string keys never get
    -- details, even when their values look like valid specifiers.
    local s=roster(480)
    local q=taxi.newSurvey(8)
    pulse(q,s,0)
    for i=1,59 do pulse(q,s,i/10) end
    local a=q.book.stages[1]
    local initial=a.roster[1]
    assert(initial.state=="partial" and initial.strings>64 and initial.strings<480)
    list={me=false,newcomer=false,[false]="private"}
    for i=1,130 do list[i]="private" end
    pulse(q,s,6)
    local diff=a.roster[2]
    assert(diff.kind=="comparison" and diff.state=="partial")
    assert(diff.numeric+diff.player+diff.strings+diff.other==32)
    for i=61,120 do pulse(q,s,i/10) end
    assert(diff.state=="complete" and diff.numeric==130 and diff.player==1)
    assert(diff.strings==1 and diff.other==1 and seen.newcomer==1 and not seen.me and not seen.private)
    assert(initial.strings==480 and initial.state=="complete" and a.sweeps==1)
    assert(a.roster[3].state=="partial" and q.stats.comparisons==2)
end

do
    -- Failed list calls cannot masquerade as successfully drained
    -- empty tables. A synthetic long run crosses the 12-call storage
    -- limit without changing retries or extending the real timer.
    local s=roster(0)
    local q=taxi.newSurvey(8)
    Inspect.Unit.List=function()
        lists=lists+1
        if lists==1 then error("private failure") end
        if lists==2 then return false end
        return {}
    end
    for i=0,720 do pulse(q,s,i/10) end
    local a=q.book.stages[1]
    assert(a.roster[1].state=="failed" and a.roster[2].state=="failed" and q.stats.errors==2)
    assert(a.roster[3].state=="complete" and a.roster[3].kind=="baseline")
    assert(#a.roster==12 and a.rosterLimited and lists==13 and q.stats.lists==13 and #requests==0)
end

-- Reproduce the five indistinguishable 0.7.19 outcomes with invented
-- memberships. Count calls on the returned snapshots independently of
-- the observer. A second traversal, even one that queues no work, fails.
local function rosterBooks(literal)
    local advance,iterate=next,pairs
    local snapshots=setmetatable({},{__mode="k"})
    local visits,ends,peak
    function next(t,key)
        local k,v=advance(t,key)
        if snapshots[t] then
            if k==nil then ends=ends+1 else visits=visits+1 end
        end
        return k,v
    end
    function pairs(t)
        assert(not snapshots[t],"unexpected pass over a roster")
        return iterate(t)
    end
    local lookup,lookups=Inspect.Unit.Lookup,0
    Inspect.Unit.Lookup=function() lookups=lookups+1 end
    local books={}
    local function trial(name,player,numeric)
        local s=roster(0)
        s.player.zone,s.quest.id="z0000000000000001","q0000000000000002"
        s.player.id="privateActor"
        s.objective.description="Kill Gale Wardens 0/5"
        if player==1 then list.privateActor=false end
        for i=1,numeric do list[i]="privateSpecifier" end
        local snapshot=Inspect.Unit.List
        Inspect.Unit.List=function()
            local t=snapshot()
            snapshots[t]=true
            return t
        end
        local q=taxi.newSurvey(8)
        q.book.addonVersion,q.stats.windowSeconds=Version,60
        visits,ends,peak=0,0,0
        local last=-1
        for i=0,3599 do
            clock=i/60
            local sample=math.floor(i*298/3600)
            if sample~=last then last,s.at=sample,clock end
            q.stats.elapsed=clock
            local before=visits
            q:update(s,clock)
            peak=math.max(peak,visits-before)
        end
        q.stats.elapsed,q.book.stop=60,"time_limit"
        local a,k=q.book.stages[1],q.stats
        assert(a.observer.samples==298 and a.sweeps==2 and #requests==0 and lookups==0)
        assert(lists==10 and k.lists==10 and k.comparisons==8 and k.diffNew==0)
        assert(k.rows+k.batches+k.events+k.peak+k.errors+k.overflows==0)
        assert(visits==10*(player+numeric) and ends==10 and peak==math.min(64,player+numeric))
        assert(a.roster and #a.roster==10,"no per-list evidence for "..name)
        for i,r in ipairs(a.roster) do
            assert(r.kind==((i==1 or i==6) and "baseline" or "comparison"))
            assert(r.state=="complete" and r.player==player and r.numeric==numeric)
            assert(r.strings==0 and r.other==0)
        end
        local raw="RiftTaxiJournal="..literal({version=2,discovery=q.book,
            player={id="syntheticOwner",name="Demo",shard="Example"}})
        assert(not raw:find("privateActor") and not raw:find("privateSpecifier"))
        books[name]=raw
    end
    trial("empty",0,0)
    trial("player",1,0)
    trial("one",0,1)
    trial("both",1,1)
    trial("many",0,130)
    next,pairs,Inspect.Unit.Lookup=advance,iterate,lookup
    return books
end

-- A synthetic two-circle harvest with an object absent from Unit.List.
-- A zone notification may prompt a fresh keyed read. The notification
-- alone must never fill a nil field or identify a different object.
local function harvestScene()
    local s=roster(0)
    s.player.zone,s.quest.id="z0000000000000001","q0000000000000002"
    s.objective.description="Harvest Meadow Iris in the Bay 1/5"
    s.objective.indicator={{x=50,y=3,z=0,radius=40},{x=200,y=3,z=0,radius=60}}
    s.map=assert(taxi.mapSearch(s))
    local t=unit("privateNode","Meadow Iris",175)
    t.zone,t.health,t.healthMax=nil,nil,nil
    units.privateNode=t
    local q=taxi.newSurvey(8)
    q.stats.windowSeconds,q.stats.elapsed=60,0
    q.book.addonVersion=Version
    return s,t,q
end

-- These use the original prop matcher. A shared subject cannot transfer
-- readiness across rooms, titles, missing areas or unrelated slots.
do
    for _,row in ipairs({
        {"Barrel Bashers","operate",
            "Smash open the Tainted Kegs of Hammerknell Ale in the Halls of Ingenuity"},
        {"Corrupted Rune Vessels","destructible",
            "Smash Corrupted Rune Vessels in the Mason's Corridor"},
        {"Corrupted Rune Vessels","destructible",
            "Smash Corrupted Rune Vessels in the Throne of the Rune King"},
        {"Some Disassembly Required","operate",
            "Sabotage deactivated Golems in the Halls of Ingenuity"},
        {"Some Disassembly Required","operate",
            "Sabotage deactivated Golems in the Mason's Corridor"},
        {"Barrel Bashers","operate",
            "Smash open the Tainted Kegs of Hammerknell Ale in the Mason's Corridor"},
    }) do
        local s=harvestScene()
        s.quest.name,s.quest.objective,s.index=row[1],{s.objective},1
        s.objective.description,s.objective.countDone=row[3].." 2/5",2
        s.map=assert(taxi.mapSearch(s))
        local preview,line=taxi.propPreview(s,0)
        assert(preview and preview.subject and preview.mode==row[2] and line==row[3],row[3])
        assert(preview.subject==taxi.surveyPlan(s,0).subject)
        for _,suffix in ipairs({" 5/5"," 1/5"," 2/6"," 2/0"}) do
            s.objective.description=row[3]..suffix
            assert(not taxi.propPreview(s,0),"inconsistent prop counts")
        end
        s.objective.description,s.objective.countDone=row[3].." 2/5",nil
        assert(not taxi.propPreview(s,0),"missing numeric progress")
        s.objective.countDone=2
        s.quest.name=row[1].." II"
        assert(not taxi.propPreview(s,0))
        s.quest.name,s.index=row[1],2
        assert(not taxi.propPreview(s,0))
        s.index,s.map=1,nil
        assert(not taxi.propPreview(s,0) and not next(requests) and lists==0)
    end
end

local function checkIntrepid(title,label,mode,name)
    -- A listed object may have a singular form the normal matcher
    -- intentionally ignores. It still needs a current binding and owner
    -- check. Private spelling hints never widen the set of unit targets.
    for _,trial in ipairs({"listed","rebound","owned","wrongName","corpse","wrongSlot","wrongTitle",
            "tool","noArea","point","placement","wrongZone","offMap","player","noHeight","stringSlot"}) do
        local s,t,q=harvestScene()
        s.quest.name,s.index=title,1
        s.objective.description=label.." 0/5"
        t.name,t.zone=name,s.player.zone
        list[t.id],owners.prop="prop",t.id
        if trial=="rebound" then owners.prop="other"
        elseif trial=="owned" then owners["prop.owner"]="other"
        elseif trial=="wrongName" then t.name=name.." Fragment"
        elseif trial=="corpse" then t.health=0
        elseif trial=="wrongSlot" then s.index=2
        elseif trial=="stringSlot" then s.index="1"
        elseif trial=="wrongZone" then t.zone="elsewhere"
        elseif trial=="offMap" then t.coordX=999
        elseif trial=="player" then t.player=true
        elseif trial=="noHeight" then t.coordY=nil
        elseif trial=="wrongTitle" then s.quest.name=title.." II"
        elseif trial=="tool" then s.objective.description=label.." using a Hammer 1/5" end
        s.quest.objective={[s.index]=s.objective}
        s.map=assert(taxi.mapSearch(s))
        local disabled=trial=="point" or trial=="noArea" or trial=="placement"
        if disabled then
            local areas=s.objective.indicator
            if trial=="placement" then s.tool={id="ground"}
            elseif trial=="point" then s.objective.indicator={{x=175,y=3,z=0,radius=3}}
            else s.objective.indicator=nil end
            s.map=taxi.mapSearch(s)
            local preview=taxi.surveyPlan(s,0)
            assert(not preview.propName,title.." offered object checks without a usable area")
            assert(not taxi.propPreview(s,0))
            pulse(q,s,0)
            assert(not q.book.stages[1].prop)
            if title=="Restored Glory" or title=="They Don't Make Them Like This Anymore!" then
                assert(not preview.subject and lists==0 and #requests==0)
            end
            -- Indicators can arrive after the assignment itself.
            s.tool,s.objective.indicator=nil,areas
            s.map=assert(taxi.mapSearch(s))
            pulse(q,s,.20)
            assert(q.book.stages[2].prop and q.scene.plan.propName)
            s.map,s.objective.indicator=nil,nil
            pulse(q,s,.40)
            assert(not q.book.stages[3].prop and not q.scene.plan.propName)
            assert(lists<=1 and not s.target and not s.nearby)
        else
            local preview,line=taxi.propPreview(s,0)
            if trial=="wrongSlot" or trial=="wrongTitle" or trial=="tool" or trial=="stringSlot" then
                assert(not preview,title.." emitted a notice for "..trial)
            else
                assert(preview and preview.mode==mode and line==label and preview.subject,title)
            end
            assert(lists==0 and not next(requests))
            pulse(q,s,0)
            local a=q.book.stages[1]
            if trial=="listed" then
                assert(a.mode==mode and a.prop.hints==1 and a.prop.zoned==1 and not a.prop.examples[1].hover,
                    title.." lost a listed neutral prop")
                assert(a.candidate+a.distant==0 and not q.book.rows[1])
            elseif trial=="wrongSlot" or trial=="wrongTitle" or trial=="tool" or trial=="stringSlot" then
                assert(not a.prop,title.." widened "..trial)
            else
                assert(a.prop.hints==0 and not a.zoneRetry,title.." trusted "..trial)
            end
            assert(lists<=1 and #requests<=1 and not s.target and not s.nearby)
        end
    end
end

local function objectBook(literal,prop,title,label,mode,name)
    local s,t,q=harvestScene()
    if prop=="intrepid" then
        s.quest.name,s.quest.objective,s.index=title,{s.objective},1
        s.objective.description=label.." 1/5"
        s.map=assert(taxi.mapSearch(s))
        t.name=name
        local plan=taxi.surveyPlan(s,0)
        assert(plan and plan.mode==mode and plan.subject,"missing survey subject for "..title)
        assert(not s.task and not s.target and not s.nearby and not s.contribution.pendingPickup)
        assert(not next(requests) and lists==0)
    elseif prop=="smash" then
        s.objective.description="Smash Enchanted Vessels in the Passage 1/5"
        s.map=assert(taxi.mapSearch(s))
        t.name="Enchanted Vessel"
        assert(taxi.surveyPlan(s,0).mode=="destructible")
    elseif prop then
        s.objective.description="Smash open the Sealed Kegs of Apples in the Hall 1/5"
        s.map=assert(taxi.mapSearch(s))
        t.name="Sealed Keg of Apples"
    end
    owners.mouseover=t.id
    pulse(q,s,0)
    local a=q.book.stages[1]
    local key=prop and "prop" or "harvest"
    local book=assert(a[key],"unlisted "..key.." mouseover lost")
    assert(not a[prop and "harvest" or "prop"] and q.stats.rows==1 and book.hover==1)
    assert(book.examples[1].mx==200 and not book.examples[1].zoneKnown)
    q:notify("zone",{privateNode=s.player.zone},.01)
    assert(t.zone==nil and #requests==1 and #q.book.rows==0)
    t.zone=s.player.zone
    q.stats.elapsed=.2
    pulse(q,s,.2)
    assert(#requests==2 and lists==1 and a.zoneRetry.confirmed==1)
    assert(a.zoneRetry[key]==1 and book.examples[1].zoneKnown and #book.examples==1)
    assert(book.hints==2 and book.zoned==1 and a.candidate+a.distant==0 and #q.book.rows==0)
    assert(not s.target and not s.nearby and not taxi.interactTarget(q.scene.lens,t,true))
    assert(not taxi.targetReason(q.scene.lens,t))
    q.book.stop="off"
    local raw="RiftTaxiJournal="..literal({version=2,discovery=q.book,
        player={id="syntheticOwner",name="Demo",shard="Example"}})
    assert(not raw:find("privateNode"))
    return raw
end

do
    -- A held, unlisted clue needs its one retry before the cursor moves.
    -- All 192 Full arrivals precede the first Detail on the timed path.
    local s,t,q=harvestScene()
    owners.mouseover=t.id
    for i=1,720 do list["other"..i]=false end
    for i=0,3599 do
        clock,s.at=i/60,i/60
        if i==1 then
            for wave=1,3 do
                local full={}
                for n=1,64 do full["wave"..wave.."unit"..n]=false end
                q:notify("full",full,clock)
            end
        elseif i==10 then t.zone=s.player.zone
        elseif i==22 then owners.mouseover=nil end
        q:update(s,clock,clock)
    end
    local g=q.book.stages[1]
    assert(g.harvest.zoned==1 and g.zoneRetry.confirmed==1,"brief hover lost behind Full burst")
    assert(seen.privateNode==2 and q.stats.urgentRows==194 and q.stats.normalRows==1440)
    assert(lists==10 and q.stats.overflows==0 and #q.book.rows==0)
end

do
    -- A new cursor has no name or role evidence yet. Keep earlier Full
    -- deliveries ahead of it until a matching object actually needs a retry.
    local s,t,q=harvestScene()
    for i=0,371 do
        clock,s.at=i/60,i/60
        if i==360 then
            owners.mouseover=t.id
            local full={}
            for n=1,12 do full["release"..n]=false end
            q:notify("full",full,clock)
        elseif i==362 then t.zone=s.player.zone end
        q:update(s,clock,clock)
        if i==361 then assert(not seen.privateNode and q.stats.urgentRows==8,"unverified cursor passed earlier Full arrivals") end
    end
    local g=q.book.stages[1]
    assert(seen.privateNode==1 and g.harvest.zoned==1 and not g.zoneRetry)
    assert(lists==2 and q.stats.rows==13)
end

do
    -- Two regular IDs remain when the next full pass is due. A
    -- comparison now would push that pass back by another five seconds.
    local s,_,q=harvestScene()
    for i=1,722 do list["other"..i]=false end
    for i=0,3599 do
        clock,s.at=i/60,i/60
        if i%30==1 then
            local full={}
            for n=1,12 do full["new"..i.."unit"..n]=false end
            q:notify("full",full,clock)
        end
        q:update(s,clock,clock)
    end
    assert(lists==10 and q.stats.overflows==0,"redundant comparison delayed the full pass")
    assert(q.stats.normalRows>=1436 and q.stats.urgentRows>=1436 and q.stats.rows<=2880)
end

do
    -- The broad-area clue already queued its single zone retry. A late
    -- Zone callback cannot recover anything. Charging it against the
    -- next three Full groups would drop one arrival and force a new scan.
    local s,t,q=harvestScene()
    s.objective.description="Smash Enchanted Vessels 1/5"
    s.map=assert(taxi.mapSearch(s))
    owners.mouseover,t.name=t.id,"Enchanted Vessel"
    for i=1,720 do list["other"..i]=false end
    pulse(q,s,0)
    q:notify("zone",{privateNode=s.player.zone},1/60)
    for wave=1,3 do
        local full={}
        for i=1,64 do full["wave"..wave.."unit"..i]=false end
        q:notify("full",full,1/60)
    end
    t.zone=s.player.zone
    for i=1,3599 do pulse(q,s,i/60) end
    assert(q.stats.overflows==0 and lists==10,"redundant zone event forced another roster pass")
    assert(seen.privateNode==2 and q.book.stages[1].zoneRetry.confirmed==1)
    for wave=1,3 do
        for i=1,64 do assert(seen["wave"..wave.."unit"..i]==1) end
    end
    assert(q.stats.rows==2*720+192+2)
end

do
    -- A tooltip need not expose a usable specifier. One lookup per
    -- scheduled list, including failures, player and already-listed IDs.
    local s,t,q=harvestScene()
    local lookup=Inspect.Unit.Lookup
    local checks=0
    list[t.id],t.zone=false,s.player.zone
    Inspect.Unit.Lookup=function(spec)
        if spec~="mouseover" then return lookup(spec) end
        checks=checks+1
        if checks==1 then error("lookup failed") end
        if checks==2 then return s.player.id end
        if checks==3 or checks==4 then return t.id end
    end
    for i=0,599 do pulse(q,s,i/10) end
    Inspect.Unit.Lookup=lookup
    local h=q.book.stages[1].harvest
    assert(h.bound==2 and h.listed==2 and h.lookupErrors==1,"lost mouseover outcomes")
    assert(h.checks==10 and checks==10 and lists==10 and h.hover==0 and #requests==2)
    assert(h.hints==2 and h.zoned==2 and not h.examples[1].hover)
end

do
    -- Plain Smash can also have an attackable subject. A listed hostile
    -- keeps its original selection, zone and distance evidence. The
    -- supplemental cursor must never turn a live namesake into a prop.
    for _,case in ipairs({"missingZone","near","far","unlisted"}) do
        local s,t,q=harvestScene()
        s.objective.description="Smash Enchanted Vessels near the South Gate 1/5"
        s.map=assert(taxi.mapSearch(s))
        t.name,t.relation,t.health,t.healthMax="Enchanted Vessel","hostile",90,100
        if case~="missingZone" then t.zone=s.player.zone end
        if case=="near" then t.coordX=35 end
        if case~="unlisted" then list[t.id]=false end
        s.target,owners.mouseover=t,t.id
        pulse(q,s,0)
        local a=q.book.stages[1]
        assert(a.selection.hints==1 and a.mode=="destructible" and #requests==1)
        if case=="missingZone" then
            assert(a.unzoned.hints==1 and not a.zoneRetry and #q.book.rows==0)
        elseif case=="unlisted" then
            assert(a.candidate+a.distant==0 and #q.book.rows==0)
        else
            assert(a[case=="near" and "candidate" or "distant"]==1 and #q.book.rows==1)
        end
        assert(a.prop and a.prop.checks==1 and a.prop.hints==0,"plain Smash lost cursor observation")
        assert(a.prop.bound==1 and a.prop.listed==(case=="unlisted" and 0 or 1))
        assert(a.prop.hover==(case=="unlisted" and 1 or 0))
    end
end

do
    -- A stale quest tooltip over a corpse, a live namesake, a different
    -- object and an unbound mouseover must not become prop evidence.
    for _,field in ipairs({"loot","health","relation","owner","name","zone","player","coordX"}) do
        local s,t,q=harvestScene()
        s.objective.description="Sabotage the deactivated Golems in the Hall"
        s.map=assert(taxi.mapSearch(s))
        owners.mouseover,t.name=t.id,"Deactivated Golem"
        t[field]=({loot="me",health=0,relation="friendly",owner="someone",name="Reactivated Golem",
            zone="elsewhere",player=true,coordX=500})[field]
        pulse(q,s,0)
        local a=q.book.stages[1]
        assert(a.prop and a.prop.hints==0 and not a.zoneRetry and #q.book.rows==0,field)
        assert(not a.unzoned or a.unzoned.hints==0,"rejected prop persisted as a name hint "..field)
    end
end

do
    -- A silent roster was common in field saves. Only exact neutral
    -- objects inside a real highlight merit a speculative zone retry.
    local s,t,q=harvestScene()
    list[t.id]=false
    local other=unit("another","Meadow Iris",35)
    other.zone,other.health,other.healthMax=s.player.zone,nil,nil
    list.another,units.another=false,other
    pulse(q,s,0)
    t.zone=s.player.zone
    pulse(q,s,.2)
    pulse(q,s,.4)
    local stage=q.book.stages[1]
    assert(#requests==2 and q.stats.rows==3,"missing event-free harvest recovery")
    assert(stage.zoneRetry.confirmed==1 and #stage.harvest.examples==2)
    assert(stage.harvest.examples[1].zoneKnown and stage.harvest.examples[2].zoneKnown)
    assert(not q.book.rows[1],"a harvest lead leaked into the catalog")
end

do
    -- Even a burst of zone events shares one eight-read allowance.
    local s=roster(20)
    local changes={}
    for id,t in pairs(units) do t.zone,changes[id]=nil,s.player.zone end
    local q=taxi.newSurvey(8)
    for i=0,3 do pulse(q,s,i*.2) end
    q:notify("zone",changes,.61)
    q:notify("zone",changes,.62)
    for i=4,9 do pulse(q,s,i*.2) end
    assert(q.stats.rows==28 and q.book.stages[1].zoneRetry.queued==8)
    assert(not q.book.rows[1] and q.stats.errors==0)
end

for _,first in ipairs({"absent","partial","gone","stillAbsent","invalidated","unrelated"}) do
    -- A hand cursor can appear before Detail loads. One fresh admission
    -- on the ordinary six-second List boundary can recover the example.
    -- Losing the binding, an identity event or a real mismatch cancels it.
    local s,t,q=harvestScene()
    owners.mouseover,t.zone=t.id,s.player.zone
    if first=="partial" then t.availability="partial"
    elseif first=="unrelated" then t.name="Other"
    else units[t.id]=nil end
    pulse(q,s,0)
    if first=="gone" then owners.mouseover=nil end
    if first=="invalidated" then q:notify("none",{privateNode=false},.01) end
    if first~="stillAbsent" then
        t.availability,t.name="full","Meadow Iris"
        units[t.id]=t
    end
    for i=1,59 do pulse(q,s,i/10) end
    assert(#requests==1 and lists==1)
    for i=60,599 do pulse(q,s,i/10) end
    local a=q.book.stages[1]
    local recovered=first=="absent" or first=="partial"
    assert(a.harvest.zoned==(recovered and 1 or 0),first.." detail recovery")
    assert(#requests==((recovered or first=="stillAbsent") and 2 or 1),first.." extra reads")
    assert(lists==10 and a.harvest.checks==10 and not a.zoneRetry and #q.book.rows==0)
end

for _,event in ipairs({"none","partial","change","rebound"}) do
    local s,t,q=harvestScene()
    owners.mouseover=t.id
    pulse(q,s,0)
    if event=="change" then s.player.zone="other"
    elseif event=="rebound" then owners.mouseover="other"
    else q:notify(event,{privateNode=false},.01) end
    q:notify("zone",{privateNode=s.player.zone},.02)
    t.zone=s.player.zone
    pulse(q,s,.2)
    assert(q.book.stages[1].harvest.zoned==0 and not q.book.rows[1])
end

do
    local s,t,q=harvestScene()
    -- A bystander must wait for a real zone change, even inside area 2.
    t.name="Reef Dweller"
    list[t.id]=false
    pulse(q,s,0)
    q:notify("zone",{privateNode="foreign",other=s.player.zone},.01)
    pulse(q,s,.2)
    assert(#requests==1,"unrelated notifications queued work")
    q:notify("zone",{privateNode=s.player.zone},.21)
    pulse(q,s,.4)
    assert(#requests==2,"no fresh read on missing unit zone")
    q:notify("zone",{privateNode=s.player.zone},.41)
    pulse(q,s,.6)
    assert(#requests==2 and not t.zone and q.book.stages[1].zoneRetry.confirmed==0)
end

do
    local s,t,q=harvestScene()
    t.name,t.health="Reef Dweller",100
    list[t.id]=false
    pulse(q,s,0)
    q:notify("zone",{privateNode=s.player.zone},.02)
    assert(not t.zone and #requests==1)
    t.zone=s.player.zone
    pulse(q,s,.2)
    local a=q.book.stages[1]
    assert(a.zoneRetry.confirmed==1 and a.zoneRetry.harvest==0)
    assert(a.named==1 and a.detail.noZone==1 and a.harvest.hints==0)
end

for _,field in ipairs({"owner","pvp","player","combat","blocked","tagged","health","relation",
    "availability","zone","coordY","coordX","name"}) do
    local s,t,q=harvestScene()
    list[t.id]=false
    local bad={owner="ally",pvp=true,player=true,combat=true,blocked=true,tagged="other",
        health=0,relation="hostile",availability="partial",zone="foreign",coordX=300,name="Meadow Iris Guard"}
    t[field]=bad[field]
    pulse(q,s,0)
    assert(q.book.stages[1].harvest.hints==0,field)
end

do
    -- Reconstruct only the measured shape of the field survey. The
    -- missing name and position are invented. Give the nonmatch an
    -- in-circle position beyond 120 m. It must not schedule more work.
    local s,t,q=harvestScene()
    t.name="Bystander"
    local p=unit("ally","Other")
    p.player=true
    list,units={me=false,ally=false,absent=false,privateNode=false},{privateNode=t,ally=p}
    for i=0,599 do pulse(q,s,i/10) end
    local a=q.book.stages[1]
    assert(lists==10 and #requests==2 and a.rows==6 and a.harvest.checks==10)
    assert(a.unzoned.farXZ==2 and a.unzoned.inside==2 and a.unzoned.distinctIDs==1)
    assert(a.detail.noDetail==2 and a.detail.player==2 and a.detail.namedNoZone==2)
    assert(not a.zoneRetry and #a.harvest.examples==0 and #q.book.rows==0)
end

do
    -- A delayed read must not resolve a reused key, and a same-name
    -- player or enemy is not a harvest object.
    local s,t,q=harvestScene()
    list[t.id]=false
    pulse(q,s,0)
    t.zone,t.name,t.health=s.player.zone,"Another name",30
    pulse(q,s,.2)
    assert(q.book.stages[1].zoneRetry.confirmed==0 and not q.book.rows[1])
end

do
    -- A map can expose many identical named plants. Keep a bounded
    -- set across both areas and cap demand even without a single event.
    local s,t,q=harvestScene()
    for i=1,20 do
        local id="plant"..i
        local u=unit(id,t.name,i+180)
        u.zone,u.health,u.healthMax=nil,nil,nil
        list[id],units[id]=false,u
    end
    for i=0,9 do pulse(q,s,i*.2) end
    local a=q.book.stages[1]
    assert(a.harvest.hints==28 and #a.harvest.examples==4 and a.zoneRetry.harvest==8)
    assert(q.stats.rows==28 and a.zoneRetry.confirmed==0 and #q.book.rows==0)
end

-- Python integration check. No Lua is run by the ordinary importer.
do
    local s=roster(0)
    s.player.zone,s.quest.id="z0000000000000001","q0000000000000002"
    local t=unit("privateID",nil,165)
    t.zone,t.type=s.player.zone,"t0000000000000001"
    units.privateID,list.privateID=t,false
    local q=taxi.newSurvey(8)
    -- Bind a synthetic wall timer as panel.lua would. Preserve the
    -- short stopped interval instead of inventing a completed minute.
    q.book.addonVersion=Version
    q.stats.windowSeconds,q.stats.elapsed=60,0
    pulse(q,s,0)
    q.stats.elapsed=.2
    pulse(q,s,.2)
    assert(q.book.stages[1].namedFar3D==2 and q.book.stages[1].distinctFarIDs==1)
    -- Include a separate speculative name in the inert importer check.
    -- It must never be ranked as a sighting, use or failed site.
    s.objective.description="Kill Sandcrawlers"
    t.name,t.relation="Sandcrawler Ranger","hostile"
    q.stats.elapsed=6
    pulse(q,s,6)
    assert(q.book.stages[2].variants==1)
    -- A subsequent zone omission has no place in the evidence ring,
    -- even beside two earlier scenes with known zones.
    s.objective.description="Kill Faeries"
    t.name,t.zone,t.coordX="Faerie Warden",nil,192
    -- Include an existing selection at the List and Detail boundaries
    -- so the inert importer can check both independently of the ring.
    s.target=t
    q.stats.elapsed=12
    pulse(q,s,12)
    q.book.stop="off"
    assert(q.book.stages[3].unzoned.hints==1 and not t.zone)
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
    return "RiftTaxiJournal="..literal({version=2,discovery=q.book,
        player={id="syntheticOwner",name="Demo",shard="Example"}}),rosterBooks(literal),
        objectBook(literal,false),objectBook(literal,true),objectBook(literal,"smash"),
        function(title,label,mode,name)
            checkIntrepid(title,label,mode,name)
            return objectBook(literal,"intrepid",title,label,mode,name)
        end
end
