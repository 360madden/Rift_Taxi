-- Offline IA regressions appended to live_addon.lua. Exercise real objective
-- decisions against synthetic Inspect and Utility tables. The only item
-- API exposed here is a read of the quest bag. No ordinary bags or UI.
do
    local who=player("me")
    local bag={a={id="a",name="Sealed Crate",type="Q",stack=1},
        b={id="b",name="Sealed Crate",type="Q",stack=2},
        c={id="c",name="Sealed Crate Lid",type="D",stack=40}}
    local priorUtility,priorItem=Utility,Inspect.Item
    local slots={one="a",two="b",three="c",four=false}
    Utility={Item={Slot={Quest=function() return "quest" end}}}
    Inspect.Item={List=function(spec) assert(spec=="quest") return slots end,
        Detail=function(ids)
            local rows={}
            for id in pairs(ids) do rows[id]=bag[id] end
            return rows
        end}
    local function task(label,count)
        local snap={quest={id="q",domain="instant"},objective={description=label,count=count},
            index=1,player=who,abilities={},contribution={}}
        snap.task=taxi.planTask(snap)
        return snap
    end
    local function expect(label,mode,subject,count)
        local s=task(label,count)
        local job=assert(s.task,label)
        assert(job.mode==mode and job.subject==subject,label.." => "..tostring(job.mode).." "..tostring(job.subject))
        return s
    end
    -- Spelling, singularization and the source noun matter. Credit is
    -- independent of whether a matching name appears in the inventory.
    local both="Collect 4 Sealed Crates and bring them to Quartermaster Tia in the camp 0/1"
    expect(both,"collect","sealed crates")
    expect("Pick up the Lost Satchels 1/5","collect","lost satchels")
    expect("Harvest Moon Lilies near the road","collect","moon lilies")
    expect("Search the Smuggler's Chests","operate","smuggler's chests")
    expect("Repair the broken consoles","operate","broken consoles")
    expect("Collect Crystal Shards from Iron Chests","container","iron chests")
    expect("Loot the Scout Orders from Black Wolves","drop","black wolves")
    expect("Collect Shipment Manifests by defeating Highwaymen","drop","highwaymen")
    expect("Defeat Black Wolves and loot Wolf Pelts","drop","black wolves")
    expect("Collect 3 Satchels and deliver them to Tara","collect","satchels")
    expect("Harvest Moon Lilies (1/4)","collect","moon lilies")
    expect("Slay Black Wolves to collect Scout Orders","drop","black wolves")
    expect("Retrieve Scout Orders from Black Wolves and deliver them to Tara","drop","black wolves")
    expect("Deliver 4 Sealed Crates to Tara","need_items",nil)
    local short=task("Bring 4 Sealed Crates to Tara")
    local crate={id="crate",name="Sealed Crate",zone=who.zone,availability="full",
        coordX=7,coordY=8,coordZ=3}
    -- A static prop has no health data at all. Require a separate
    -- position match against a current, tight 3D objective indicator.
    assert(not taxi.interactTarget(short,crate))
    local mark={x=7,y=8,z=3,radius=1}
    short.objective.indicator={mark}
    assert(taxi.interactTarget(short,crate)=="prop")
    for key,value in pairs({x=12,y=0,z=10,radius=12}) do
        local old=mark[key]
        mark[key]=value
        assert(not taxi.interactTarget(short,crate),key)
        mark[key]=old
    end
    for key,value in pairs({owner="other",player=true,health=0,healthMax=100,
            pvp=true,tagged="self",loot=who.id,relation="hostile",zone="other"}) do
        local before=crate[key]
        crate[key]=value
        assert(not taxi.interactTarget(short,crate),key)
        crate[key]=before
    end
    crate.health,crate.healthMax,crate.relation=100,100,"friendly"
    assert(taxi.interactTarget(short,crate)=="collect")
    crate.name="Tara"
    assert(not taxi.interactTarget(short,crate))
    expect("Deliver Sealed Crates to Tara","need_items",nil,4)
    expect("Give 3 Sealed Crates to Tara","deliver","tara")
    expect("Return the Sealed Crate to Tara","deliver","tara")
    bag.b.stack=3
    expect(both,"deliver","quartermaster tia")
    local full=task("Bring 4 Sealed Crates to Tara")
    assert(taxi.interactTarget(full,crate)=="deliver")
    crate.name="Sealed Crate"
    assert(not taxi.interactTarget(full,crate))
    -- Duplicate IDs, an incomplete read, ambiguous types and bad stacks
    -- cannot be turned into a hand-in. Missing bag is different from empty.
    local function unknown() expect(both,"unverified_bag",nil) end
    slots.four="a"
    unknown()
    slots.four,bag.b.stack=false,0
    unknown()
    bag.b.stack,bag.b.type=3,"D"
    unknown()
    bag.b.type,slots.three="Q","gone"
    unknown()
    slots.three="c"
    Inspect.Item.List=function() error("unavailable") end
    unknown()
    Utility,Inspect.Item=priorUtility,priorItem
    expect(both,"unverified_bag",nil)
    assert(taxi.killSubject({description="Wolf Dens destroyed 1/3"})=="wolf dens")
    assert(taxi.killSubject({description="Shatter the Death Crystals"})=="death crystals")
    for _,label in ipairs({"Destroy the Wolf Dens using Powder Kegs","Use a Powder Keg on the Wolf Dens",
            "Destroy Wolf Dens with a Powder Keg"}) do
        assert(not taxi.killSubject({description=label}),label)
        expect(label,"need_tool",nil)
    end
    for _,label in ipairs({"Buy a Sealed Crate","Collect herbs or flowers","Collect crystals and shards",
            "Loot enemy players","Use a Powder Keg","Destroy the crates using a spell or a bomb"}) do
        local job=task(label).task
        assert(not job or not job.subject,label)
    end
    -- Only a source explicitly named as a drop may lead to both combat
    -- and looting. A nearby item or similarly named player cannot.
    local s=task("Collect Wolf Pelts from Black Wolves")
    local t={id="wolf",name="Black Wolf",relation="hostile",availability="full",zone=who.zone,
        health=40,healthMax=40,coordX=2,coordY=0,coordZ=3}
    s.target=t
    assert(taxi.targetReason(s,t)=="objective" and not taxi.interactTarget(s,t))
    t.tagged="other"
    assert(not taxi.targetReason(s,t))
    t.tagged,t.health,t.loot=nil,0,"other"
    assert(not taxi.targetReason(s,t) and not taxi.interactTarget(s,t))
    t.loot=true
    assert(not taxi.interactTarget(s,t))
    t.loot=who.id
    assert(taxi.interactTarget(s,t))
    local loot=task("Loot the Black Wolves")
    assert(taxi.interactTarget(loot,t)=="loot")
    assert(not taxi.targetReason(loot,{id="wolf",name=t.name,relation="hostile",zone=who.zone,
        health=100,availability="full"}))
    for _,key in ipairs({"owner","player","pvp","blocked","offline","combat"}) do
        t[key]=true
        assert(not taxi.interactTarget(s,t),key)
        t[key]=nil
    end
    t.name="Young Black Wolf"
    assert(not taxi.interactTarget(s,t))
    t.name,t.health,t.relation="Black Wolf",40,nil
    assert(not taxi.targetReason(s,t) and not taxi.interactTarget(s,t))
    local pickup=task("Gather Black Wolves")
    t.relation="hostile"
    assert(not taxi.targetReason(pickup,t) and not taxi.interactTarget(pickup,t))
    t.relation="friendly"
    assert(taxi.interactTarget(pickup,t))
    local giver=task("Retrieve the Dispatch from Tall Scout")
    t.name="Tall Scout"
    assert(taxi.interactTarget(giver,t)=="collect")
    -- A tool name and object alone cannot justify the opposite effect.
    local repair=task("Repair the Iron Gate with a Powder Keg")
    repair.beforeQuest={}
    repair.abilities.keg={id="keg",name="Powder Keg",description="Destroys an Iron Gate."}
    assert(taxi.planTask(repair).mode=="need_tool")
    repair.objective.description="Destroy the Iron Gate using a Powder Keg"
    repair.task=taxi.planTask(repair)
    t.name,t.relation,t.loot="Iron Gate","hostile",nil
    assert(taxi.interactTarget(repair,t)=="use" and not taxi.targetReason(repair,t))
    t.tagged="other"
    assert(not taxi.interactTarget(repair,t))
    print("Quest bag, fetch, drop ownership and interaction checks passed")
end
