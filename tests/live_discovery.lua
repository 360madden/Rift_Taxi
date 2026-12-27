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
