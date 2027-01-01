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
    do
        -- A hand-cursor task can begin with a combat verb. A named NPC
        -- or a broad highlight must never stand in for the actual prop.
        local label="Smash open the Sealed Kegs of Red Apples in the Hall 3/8"
        local s=expect(label,"operate","sealed kegs of red apples")
        assert(not taxi.killSubject(s.objective) and not taxi.destructible(s.objective))
        local prop={id="k",zone=who.zone,availability="full",name="Sealed Keg of Red Apples",
            coordX=4,coordY=1,coordZ=2}
        local area={x=4,y=1,z=2,radius=40}
        s.objective.indicator={area}
        assert(not taxi.interactTarget(s,prop))
        area.radius=2
        assert(taxi.interactTarget(s,prop)=="prop")
        for _,bad in ipairs({"Keg of Red Apples","Sealed Keg of Red Apple",
                "Sealed Keg of Red Apples Keeper","Sealed Keg of Green Apples"}) do
            prop.name=bad
            assert(not taxi.interactTarget(s,prop),bad)
        end
        prop.name,prop.health,prop.relation="Sealed Keg of Red Apples",100,"friendly"
        assert(not taxi.interactTarget(s,prop))
        prop.relation="hostile"
        assert(not taxi.interactTarget(s,prop) and not taxi.targetReason(s,prop))
        expect("1/8 Smash open a Red Chest near the Inn","operate","red chest")
        local single=expect("Smash open the Sealed Keg of Red Apples","operate","sealed keg of red apples")
        single.objective.indicator={area}
        prop.health,prop.relation,prop.name=nil,nil,"Sealed Keg of Red Apple"
        assert(not taxi.interactTarget(single,prop),"the contents changed")
        prop.name="Sealed Keg of Red Apples"
        assert(taxi.interactTarget(single,prop)=="prop")
        local tool=expect("Smash open Red Chests with the Iron Hammer","need_tool")
        assert(taxi.interaction(tool.objective):find("tool",1,true))
        for _,verb in ipairs({"Smash","Destroy"}) do
            local ordinary=task(verb.." the Red Chests")
            assert(taxi.killSubject(ordinary.objective)=="red chests" and taxi.destructible(ordinary.objective))
        end
    end
    -- Real Iron Pine tracker words. Object names and active spell
    -- records here are hypotheses, never receipts from the game.
    do
        local boxes="boxes of decorations"
        local assembly=expect("Assemble the Boxes of Decorations 0/8","operate",boxes)
        expect("Boxes of Decorations assembled 1/8","operate",boxes)
        assert(taxi.searchName(boxes)=="box of decorations")
        assert(taxi.exactSubject(boxes,"Box of Decorations"))
        assert(taxi.targetCommand({name="Box of Decorations"},boxes)=="targetexact Box of Decorations")
        assert(not taxi.killSubject(assembly.objective))
        local box={id="box",zone=who.zone,availability="full",coordX=4,coordY=1,coordZ=2}
        assembly.objective.indicator={{x=4,y=1,z=2,radius=1}}
        for _,wrong in ipairs({"Box","Box of Decoration","Boxes of Decoration",
                "Box of Decorations Keeper","Empty Box of Decorations"}) do
            box.name=wrong
            assert(not taxi.interactTarget(assembly,box),wrong)
        end
        box.name="Box of Decorations"
        assert(taxi.interactTarget(assembly,box)=="prop")
        assembly.objective.indicator[1].radius=120
        assert(not taxi.interactTarget(assembly,box))
        expect("Assemble the Boxes of Decorations with a Hammer","need_tool")
    end
    do
        local label="Deliver Wassail to thaw out Frozen Guards at the Chancel of Labors 0/8"
        local s=expect(label,"need_tool",nil,8)
        -- Even a full bag cannot turn an infinitive phrase into an NPC
        -- or authorize casting an unrelated ability on the guards.
        bag.a.name,bag.a.stack="Wassail",8
        local spell={id="cup",name="Deliver Wassail",description="Thaws out a Frozen Guard."}
        s.abilities.cup=spell
        assert(taxi.planTask(s).mode=="need_tool")
        s.beforeQuest={cup=true}
        assert(taxi.planTask(s).mode=="need_tool")
        s.beforeQuest={}
        for _,name in ipairs({"Deliver Wassail","Wassail","Use Wassail"}) do
            spell.name=name
            s.task=taxi.planTask(s)
            assert(s.task.mode=="use" and s.task.grant==spell and s.task.subject=="frozen guards")
        end
        local guard={id="guard",name="Frozen Guard",zone=who.zone,availability="full",health=100}
        for _,relation in ipairs({"hostile","neutral","friendly"}) do
            guard.relation=relation
            assert((taxi.interactTarget(s,guard)=="use")==(relation=="friendly"))
        end
        guard.name="Frozen Guard Captain"
        assert(not taxi.interactTarget(s,guard))
        for _,bad in ipairs({"Thaws out a Guard.", "Thaws out a Frozen Guard Captain.",
            "Thaws out a Frozen Guard. Costs one charge.", "Heals a Frozen Guard."}) do
            spell.description=bad
            assert(taxi.planTask(s).mode=="need_tool",bad)
        end
        spell.description="Thaws a Frozen Guard."
        assert(taxi.planTask(s).mode=="use")
        s.abilities.copy={id="copy",name="Wassail",description="Thaws a Frozen Guard."}
        assert(taxi.planTask(s).mode=="need_tool")
        expect("Deliver Wassail to Quartermaster Tia","deliver","quartermaster tia",8)
        bag.a.name,bag.a.stack="Sealed Crate",1
    end
    -- The tracker named Unadorned Yule Trees. A similar prop, a
    -- different noun, or a tool clause must not become a generic click.
    do
        local subject="unadorned yule trees"
        local s=expect("Decorate the Unadorned Yule Trees 0/11","operate",subject)
        expect("1/11 Unadorned Yule Trees decorated","operate",subject)
        assert(not taxi.killSubject(s.objective))
        assert(taxi.interaction(s.objective):find("Decorate",1,true))
        local tree={id="tree",name="Unadorned Yule Tree",zone=who.zone,availability="full",
            coordX=4,coordY=1,coordZ=2}
        assert(not taxi.interactTarget(s,tree)) -- A static prop needs a tight marker.
        s.objective.indicator={{x=4,y=0,z=2,radius=1}}
        assert(not taxi.interactTarget(s,tree)) -- Zero elevation is an unknown floor.
        s.objective.indicator[1].y=1
        assert(taxi.interactTarget(s,tree)=="prop")
        for _,other in ipairs({"Yule Tree","Decorated Yule Tree","Unadorned Yule Tree Keeper"}) do
            tree.name=other
            assert(not taxi.interactTarget(s,tree),other)
        end
        local use=expect("Decorate the Unadorned Yule Trees with a Star","need_tool")
        use.beforeQuest={}
        local star={id="star",name="Star",description="Decorates a Yule Tree."}
        use.abilities.star=star
        assert(taxi.planTask(use).mode=="need_tool")
        star.description="Decorates an Unadorned Yule Tree."
        assert(taxi.planTask(use).mode=="use")
        use.beforeQuest.star=true
        assert(taxi.planTask(use).mode=="need_tool")
    end
    expect("Collect Crystal Shards from Iron Chests","container","iron chests")
    expect("Loot the Scout Orders from Black Wolves","drop","black wolves")
    expect("Collect Shipment Manifests by defeating Highwaymen","drop","highwaymen")
    expect("Defeat Black Wolves and loot Wolf Pelts","drop","black wolves")
    expect("Collect 3 Satchels and deliver them to Tara","collect","satchels")
    -- Discovery is weaker than a fresh unit match. Both still need
    -- the correct noun, including the final word of a multiword name.
    for plural,singular in pairs({["black wolves"]="black wolf",["forest fairies"]="forest fairy",
            ["cave bosses"]="cave boss",["iron boxes"]="iron box",["river elves"]="river elf",
            ["oak leaves"]="oak leaf",["throwing knives"]="throwing knife",["scouts"]="scout"}) do
        assert(taxi.targetCommand(nil,plural)=="target "..singular,plural)
        assert(taxi.exactSubject(plural,singular) and not taxi.exactSubject(plural,singular.." hunter"))
    end
    assert(taxi.targetCommand(nil,"the glass")=="target the glass")
    assert(not taxi.exactSubject("oak leaves","Oak Leave"))
    assert(not taxi.exactSubject("black wolves","Black Wolve"))
    assert(taxi.targetCommand({name="Black Wolf"},"black wolves")=="targetexact Black Wolf")
    assert(not taxi.targetCommand({name="Wolf Hunter"},"black wolves"))
    local leaves=expect("Bring 2 Oak Leaves to Tara","need_items")
    assert(leaves.task.supply=="oak leaves")
    slots.four="leaf"
    bag.leaf={id="leaf",type="Q2",name="Oak Leaf",stack=2}
    expect("Bring 2 Oak Leaves to Tara","deliver","tara")
    slots.four,bag.leaf=false,nil
    expect("Harvest Moon Lilies (1/4)","collect","moon lilies")
    expect("2/3 Moon Lilies harvested","collect","moon lilies")
    expect("Wolf Pelts looted from Black Wolves (1/2)","drop","black wolves")
    expect("Supply Chests opened","operate","supply chests")
    expect("Retrieve 4 Sealed Crates then deliver to Tara","collect","sealed crates")
    expect("Pick up 3 Sealed Crates and then bring them back to Tara","deliver","tara")
    expect("Broken Consoles repaired 0/4","operate","broken consoles")
    expect("Slay Black Wolves to collect Scout Orders","drop","black wolves")
    expect("Retrieve Scout Orders from Black Wolves and deliver them to Tara","drop","black wolves")
    do
        -- The tracker counts a single hand-in. A personal stack change
        -- must redirect both combat and looting, even on the same row.
        local delivery="Kill Black Wolves to collect 4 Sealed Crates and bring them to Tara 0/1"
        local wolf=visible("wolf","Black Wolf",3)
        wolf.relation="hostile"
        local s=expect(delivery,"drop","black wolves",1)
        assert(taxi.targetReason(s,wolf)=="objective")
        wolf.health,wolf.loot=0,who.id
        assert(taxi.interactTarget(s,wolf)=="loot")
        bag.b.stack=3
        s.task=taxi.planTask(s)
        assert(s.task.mode=="deliver" and s.task.subject=="tara" and not taxi.interactTarget(s,wolf))
        wolf.health,wolf.loot=100,nil
        assert(not taxi.targetReason(s,wolf))
        bag.b.stack=2
        expect("Slay Black Wolves then pick up 4 Sealed Crates and return them to Tara","drop","black wolves")
        expect("Kill Black Wolves and loot 3 Sealed Crates then give them to Tara","deliver","tara")
        expect("Kill Black Wolves to collect 4 Sealed Crates from Supply Chests and bring them to Tara","need_items")
        local get="Defeat Powder Guards and loot a Powder Keg then use it to destroy the Iron Gate"
        local use=expect(get,"need_tool")
        use.beforeQuest={}
        use.task=taxi.planTask(use)
        assert(use.task.mode=="drop" and use.task.subject=="powder guards")
        use.abilities.keg={id="keg",name="Powder Keg",description="Destroys an Iron Gate."}
        assert(taxi.planTask(use).mode=="use")
        use.abilities.keg.description="Repairs the Iron Gate."
        assert(taxi.planTask(use).mode=="need_tool")
        use.abilities={}
        slots.four="keg"
        bag.keg={id="keg",name="Powder Keg",type="K"}
        assert(taxi.planTask(use).mode=="need_tool","avoid a second hunt while carrying the tool")
        local split=task("Use a Powder Keg on the Iron Gate")
        split.beforeQuest={}
        split.quest.objective={[1]=split.objective,[2]={description="Retrieve a Powder Keg from Supply Chests"}}
        taxi.resolveTask(split)
        assert(split.index==1 and split.task.mode=="need_tool","do not fetch a second quest tool")
        slots.four,bag.keg=false,nil
    end
    expect("Deliver 4 Sealed Crates to Tara","need_items",nil)
    expect("Bring 4 Sealed Crates from Iron Chests to Tara","container","iron chests")
    expect("Bring 4 Sealed Crates from Town Guards to Tara","collect","town guards")
    expect("Bring 4 Sealed Crates by defeating Bandits to Tara","drop","bandits")
    local courier=task("Bring the Dispatch from Tall Scout to Tara")
    do
        local haul="Bring 3 Sealed Crates and 2 Wolf Pelts to Tara"
        local reads,original=0,Inspect.Item.Detail
        Inspect.Item.Detail=function(ids) reads=reads+1 return original(ids) end
        local short=expect(haul,"need_items")
        assert(reads==1 and short.task.supply=="wolf pelts")
        slots.four="d"
        bag.d={id="d",name="Wolf Pelt",type="P",stack=1}
        assert(expect(haul,"need_items").task.supply=="wolf pelts")
        bag.d.stack=2
        expect(haul,"deliver","tara")
        assert(reads==3)
        bag.b.stack=1
        assert(expect(haul,"need_items").task.supply=="sealed crates")
        assert(expect("Bring the 3 Sealed Crates to Tara","need_items").task.supply=="sealed crates")
        bag.b.stack=2
        expect("Deliver 3 Sealed Crates and 2 Wolf Pelts and 1 Sealed Crate Lid to Tara","deliver","tara")
        for _,text in ipairs({"Bring 3 Sealed Crates and Wolf Pelts to Tara",
                "Bring 2 Sealed Crates and 2 Sealed Crates to Tara",
                "Bring 2 Sealed Crates and 1 Sealed Crate to Tara",
                "Bring 3 Sealed Crates and 0 Wolf Pelts to Tara",
                "Bring 2 Sealed Crates or 2 Wolf Pelts to Tara"}) do
            local job=task(text).task
            assert(not job or not job.subject,text)
        end
        bag.d.stack=0
        expect(haul,"unverified_bag")
        slots.four,bag.d,Inspect.Item.Detail=false,nil,original
    end
    do
        local s=task("Bring 4 Sealed Crates to Tara")
        local handin=s.objective
        local source={description="Obtain Sealed Crates from the Quartermaster"}
        local rows={[1]=handin,[2]={description="Collect Sealed Crate Lids"},
            [4]={description="Gather Sealed Crates",complete=true},
            ["supply"]=source}
        s.quest.objective=rows
        local function choose(expected,index,mode,subject)
            s.objective,s.index=taxi.openObjective(s,s.quest)
            taxi.resolveTask(s)
            assert(s.index==index and s.objective==expected and s.task.mode==mode
                and s.task.subject==subject,"failed source choice "..tostring(s.index))
        end
        choose(source,"supply","drop","quartermaster")
        -- Do not resolve conflicting, already finished, or unrelated
        -- sources. A delivery with a full bag needs no more supplies.
        rows[6]={description="Collect Sealed Crates from Iron Chests"}
        choose(handin,1,"need_items")
        rows[6].countDone,rows[6].count=3,3
        source.complete=true
        choose(handin,1,"need_items")
        source.complete=false
        bag.b.stack=3
        choose(handin,1,"deliver","tara")
        bag.b.stack=2
        rows[6]={description="Collect Sealed Crates and deliver them to Nera"}
        choose(source,"supply","drop","quartermaster")
        local item=Inspect.Item
        Inspect.Item=nil
        choose(handin,1,"unverified_bag")
        Inspect.Item=item
    end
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
    assert(taxi.interactTarget(courier,t)=="collect")
    t.relation="hostile"
    assert(not taxi.targetReason(courier,t) and not taxi.interactTarget(courier,t))
    t.relation=nil
    assert(not taxi.interactTarget(courier,t))
    do
        local request="Pick up a Powder Keg then use it on the Iron Gate"
        local job=expect(request,"need_tool")
        job.beforeQuest={}
        job.task=taxi.planTask(job)
        assert(job.task.mode=="collect" and job.task.subject=="powder keg")
        job.abilities.keg={id="keg",name="Powder Keg",description="Destroys the Iron Gate."}
        assert(taxi.planTask(job).mode=="use")
        job.objective.description="Collect a Powder Keg and use it to repair the Iron Gate"
        assert(taxi.planTask(job).mode=="need_tool")
        job.objective.description=request
        job.beforeQuest.keg=true
        assert(taxi.planTask(job).mode=="need_tool")
        job.beforeQuest={}
        job.abilities.other={id="other",name="Powder Keg",description="Repairs the gate."}
        assert(taxi.planTask(job).mode=="need_tool")
        job.abilities={}
        job.objective.description="Use a Powder Keg to destroy the Iron Gate"
        local obtain={description="Retrieve a Powder Keg from Supply Chests"}
        job.quest.objective={[1]=job.objective,[4]=obtain}
        taxi.resolveTask(job)
        assert(job.index==4 and job.objective==obtain and job.task.mode=="container")
        job.objective,job.index=job.quest.objective[1],1
        job.abilities.keg={id="keg",name="Powder Keg",description="Destroys an Iron Gate."}
        taxi.resolveTask(job)
        assert(job.index==1 and job.task.mode=="use" and job.task.subject=="iron gate")
    end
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
    do
        -- Revalidate the rotating unit scan against each fresh journal
        -- row. A cached second bounty cannot outlive its target or tag.
        local prior,epoch=Inspect.Unit,taxi.linkEpoch
        taxi.linkEpoch=77
        local one={description="Kill the Scoutmaster"}
        local two={description="Defeat the Outpost Captain"}
        local rows={[2]=one,second=two,[7]={description="Kill Sniper",complete=true}}
        local snap={quest={domain="instant",objective=rows},objective=one,index=2,
            contribution={},player=who,at=0}
        local enemy={id="foe",name="Outpost Captain",relation="hostile",health=40,zone=who.zone,
            availability="full",coordX=3,coordY=0,coordZ=2}
        local owner,scans=nil,0
        Inspect.Unit={
            Lookup=function(k)
                if k=="focus" then return "foe" end
                if k=="focus.owner" then return owner end
            end,
            List=function() scans=scans+1 return {foe="focus"} end,
            Detail=function(k)
                if k=="foe" then return enemy end
                if type(k)=="table" and k.foe then return {foe=enemy} end
            end,
        }
        local function visible()
            snap.at=snap.at+1.1
            local before=scans
            local nearby=assert(taxi.findNearby(snap))
            assert(nearby.bounty=="second" and scans==before+1)
            snap.at=snap.at+.12
        end
        visible()
        owner="pet-owner"
        assert(not taxi.findNearby(snap) and scans==1)
        owner=nil
        for k,v in pairs({tagged="other",health=0,player=true,zone="elsewhere",relation="friendly",
                name="Young Outpost Captain",pvp=true,offline=true,blocked=true}) do
            visible()
            local old=enemy[k]
            enemy[k]=v
            assert(not taxi.findNearby(snap),k)
            enemy[k]=old
        end
        visible()
        two.count,two.countDone=2,2
        assert(not taxi.findNearby(snap))
        two.countDone=1
        visible()
        for _,other in ipairs({"Collect Lockboxes", "Escort the Outpost Captain",
                "Kill the Outpost Captain for Orders","Destroy the Outpost Captain",
                "Kill the Bandits in the camp", "Kill the Bandits and collect maps"}) do
            two.description=other
            assert(not taxi.otherBounties(snap),other)
        end
        two.description="Slay Outpost Captain"
        taxi.linkEpoch=nil
        assert(not taxi.otherBounties(snap))
        Inspect.Unit,taxi.linkEpoch=prior,epoch
    end
    do
        local label="Place a drill on volatile ground and pick up any gems found 0/8"
        local s=task(label,8)
        s.site,s.beforeQuest={x=7,y=8,z=3,radius=1},{}
        s.player=player("driller")
        s.player.role=1
        s.objective.countDone,s.objective.indicator=0,{s.site,{x=22,y=8,z=3,radius=1}}
        local gem=visible("jewel","Gem",7)
        gem.coordY,gem.coordZ=8,3
        assert(not taxi.interactTarget(s,gem) and taxi.activeMarker(s))
        taxi.awaitPickup(s)
        s.task=taxi.planTask(s)
        assert(s.task.pickupAt==s.site and taxi.interactTarget(s,gem)=="collect")
        assert(not taxi.activeMarker(s))
        for _,key in ipairs({"coordX","coordY","coordZ"}) do
            local old=gem[key]
            gem[key]=old+3.01
            assert(not taxi.interactTarget(s,gem),key)
            gem[key]=nil
            assert(not taxi.interactTarget(s,gem),key)
            gem[key]=old
        end
        -- Old attempts do not transfer to a new role or objective. A
        -- shared increment also cancels the prior pickup, without credit.
        for _,change in ipairs({{s.player,"role",2},{s,"beforeQuest",false},
            {s,"index",2},{s.objective,"countDone",1},{s.objective,"count",10},
            {s.objective,"description","Place a drill and collect uncut gems"}}) do
            local object,key,value=unpack(change)
            local old=object[key]
            taxi.awaitPickup(s)
            object[key]=value
            s.task=taxi.planTask(s)
            assert(not s.contribution.pendingPickup and not taxi.interactTarget(s,gem),key)
            object[key]=old
            assert(not taxi.planTask(s),key)
        end
        for _,description in ipairs({"Close an Earth Rift in Freemarch","Close a Water Rift",
                "Close the Air Rift","Close Fire Rifts","Close a Life Rift","Close a Death Rift"}) do
            local defense=task(description)
            assert(taxi.defenseObjective(defense.objective) and not defense.task,description)
        end
        expect("Close the Archive Door","operate","archive door")
        assert(not taxi.riftDefense({description="Close the Earth Rift using a Seal"}))
        assert(not taxi.riftDefense({description="Close a Shadow Rift"}))
    end
    print("Quest bag, fetch, drop ownership and interaction checks passed")
end

-- A verified tool may be present before the IA portal opens. Reproduce
-- loading without keeping a target, readiness bit or previous combat
-- record. All ability details are simulated, never read from a character.
do
    local original=taxi.linkEpoch
    local label="Deliver Wassail to thaw out Frozen Guards at the Chancel of Labors"
    for index,change in ipairs({"same","absent","no-proof","late","clock","actor","shard","role",
            "link","quest","row","words","count","old-zone","id","name","effect","cost","duplicate",
            "legacy","credit","nonzero-start","second-zone","interrupted","expired"}) do
        local id="transfer-"..index
        local before=player(id)
        before.role=1
        local goal={description=label,countDone=0,count=8}
        local q={id="chill",name="Something for the Chill",domain="instant",objective={[1]=goal}}
        local function spell()
            return {id="tool",name="Deliver Wassail",description="Thaws out a Frozen Guard."}
        end
        local function scan(t,p,active,a)
            local s=sample(t,p,active and {q} or {})
            s.abilities.shot={id="shot",name="Shot"}
            if a then s.abilities[a.id]=a end
            if change=="duplicate" and p.zone=="z2" then
                s.abilities.copy={id="copy",name="Wassail",description="Thaws a Frozen Guard."}
            end
            return taxi.observe(s)
        end
        taxi.linkEpoch=5
        scan(1,before,false)
        if change=="nonzero-start" then goal.countDone=1 end
        local origin=scan(1.2,before,true,change~="no-proof" and spell())
        assert((origin.task.mode=="use")==(change~="no-proof"),change)
        taxi.invalidate()
        local after=player(id)
        after.role,after.zone=1,"z2"
        local time,a=4,spell()
        if change=="absent" then a=nil
        elseif change=="late" then time=32
        elseif change=="clock" then time=.8
        elseif change=="actor" then after.id="someone"
        elseif change=="shard" then after.shard="Elsewhere"
        elseif change=="role" then after.role=2
        elseif change=="link" then taxi.linkEpoch=6
        elseif change=="quest" then q.id="new"
        elseif change=="row" then q.objective={[2]=goal}
        elseif change=="words" then goal.description=label.."  at the Bridge"
        elseif change=="count" then goal.count=10
        elseif change=="old-zone" then after.zone=before.zone
        elseif change=="credit" then goal.countDone=1
        elseif change=="nonzero-start" then goal.countDone=0
        elseif change=="legacy" then a.legacyId="different"
        elseif change=="interrupted" then scan(3,after,false,a)
        elseif change=="second-zone" or change=="expired" then
            local first=scan(2,after,true,a)
            assert(first.task.mode=="use")
            if change=="second-zone" then
                after=player(id)
                after.role,after.zone,time=1,"z3",2.2
            end
        elseif change=="id" then a.id="new"
        elseif change=="name" then a.name="Wassail"
        elseif change=="effect" then a.description="Thaws a Frozen Guard."
        elseif change=="cost" then a.costMana=1 end
        local landed=scan(time,after,true,a)
        -- A real idle sample supplies a new baseline. That baseline
        -- already contains the tool, so it cannot prove a new grant.
        if change=="interrupted" then assert(landed.beforeQuest.tool)
        else assert(not landed.beforeQuest,change) end
        assert(landed.contribution~=origin.contribution,change)
        assert((landed.task.mode=="use")==(change=="same"),change)
        if change=="same" then
            assert(landed.task.grant==a and not landed.grantReady)
            local proof=landed.changes[#landed.changes]
            assert(proof.toolState=="matched" and proof.toolName==a.name and proof.toolText==a.description)
            goal.countDone=1
            assert(scan(4.2,after,true,spell()).task.mode=="use")
            local lost=scan(4.4,after,true,nil)
            assert(lost.task.mode=="need_tool")
            local last=lost.changes[#lost.changes]
            assert(last.toolState=="no-baseline" and not last.toolName and not last.toolText)
            assert(proof.toolState=="matched" and proof.toolName==a.name)
            assert(scan(4.6,after,true,spell()).task.mode=="need_tool")
        end
    end
    taxi.linkEpoch=original
    taxi.invalidate()
end

-- A temporary ability can disappear on zoning before the game saves
-- the final book. Preserve one bounded observation for diagnosis only.
do
    local original=taxi.linkEpoch
    taxi.linkEpoch=3
    local p=player("diagnostic")
    p.role=1
    local q={id="thaw",domain="instant",objective={[1]={count=8,countDone=0,
        description="Deliver Wassail to thaw out Frozen Guards"}}}
    local function read(at,active,spell,other)
        local s=sample(at,p,active and {q} or {})
        s.abilities={base={id="base",name="Base"},cup=spell,extra=other}
        local rows=taxi.observe(s).changes
        assert(not (s.task and s.task.grant))
        return rows[#rows]
    end
    read(1,false)
    assert(read(1.2,true).toolState=="unchanged")
    local cup={id="cup",name="Surprise",description="Unknown effect.",target="private"}
    local note=read(1.4,true,cup)
    assert(note.toolState=="candidate" and note.toolText==cup.description and note.toolName==cup.name)
    assert(not note.target and not note.abilities and read(1.6,true,cup)==note)
    cup.description=string.rep("x",513)
    local long=read(1.8,true,cup)
    assert(long~=note and not long.toolText and note.toolText=="Unknown effect.")
    local mixed=read(2,true,cup,{id="extra",name="Unrelated"})
    assert(mixed.toolState=="multiple" and not mixed.toolName and not mixed.toolText)
    taxi.linkEpoch=original
    taxi.invalidate()
end

-- An unchanged count must not suppress a search indefinitely. One
-- action may defer one batch, with no per-frame rescans or extra credit.
do
    local old,epoch,hover=Inspect.Unit,taxi.linkEpoch,taxi.hover
    local scans=0
    Inspect.Unit={List=function() scans=scans+1 return {} end,Lookup=function() end}
    taxi.linkEpoch,taxi.hover=3,8
    for _,change in ipairs({"timeout","progress","link","goal"}) do
        local s=sample(10,player("scan"),{})
        s.quest,s.contribution,s.index={id="q",domain="instant"},{},1
        s.objective={description="Assemble the Boxes of Decorations",count=8,countDone=0}
        s.quest.objective={[1]=s.objective}
        s.task=taxi.planTask(s)
        s.target,s.interaction,s.canInteract={id="prior"},"prop",true
        taxi.current=s
        taxi.noteInteraction()
        s.target=nil
        local before=scans
        s.at=10.12
        assert(not taxi.findNearby(s) and scans==before)
        s.at=10.25
        if change=="timeout" then s.at=11
        elseif change=="progress" then s.objective.countDone=1
        elseif change=="link" then taxi.linkEpoch=4
        else s.objective.description="Assemble the Packages" end
        assert(not taxi.findNearby(s) and scans==before+1,change)
        assert(not s.contribution.scanAfterUse)
        s.at=s.at+.12
        assert(not taxi.findNearby(s) and scans==before+1)
        taxi.invalidate()
    end
    Inspect.Unit,taxi.linkEpoch,taxi.hover=old,epoch,hover
end
