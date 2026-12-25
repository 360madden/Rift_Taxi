-- A complete invented IA run through real add-on controls. This chunk
-- follows live_addon.lua and live_tasks.lua in the installed-wheel test.
-- Public client doubles own the instructions, identity, inventory and
-- effects. Python receives only colors and can only hover/click buttons.
-- No fixture calls Taxi's parser or marks its decisions as successful.
local function beginSupplies(name,calling,spell,reach,pool,mode,recovery)
    local field=type(mode)=="table" and mode
    local me=player("actor-"..name)
    me.name,me.calling,me.availability,me.role=name,calling,"full",1
    me.coordX,me.coordY,me.coordZ,me.health,me.energy=0,8,0,100,nil
    if field then me.coordX,me.coordY,me.coordZ=field.start.x,field.start.y,field.start.z end
    me[pool]=100
    local attack={id="spell",name=spell,rangeMax=reach,description="Deals 50 damage."}
    attack["cost"..pool:sub(1,1):upper()..pool:sub(2)]=5
    -- The local survey supplies inert saved abilities, never a fallback
    -- spell. Synthetic profiles intentionally exercise optional self-care.
    local retained=field and field.book
    local book=retained or {spell=attack}
    local used,byCommand,cooldowns={},{},{}
    local castingUntil,globalReady=0,0
    for _,a in pairs(book) do
        local key="cast "..a.name
        byCommand[key]=byCommand[key] and "ambiguous" or a
    end
    if recovery then
        book.aid={id="aid",name="Self Care",target=me.id,
            description="Heals you for 65% of maximum health."}
    end
    local keg={id="keg",name="Powder Keg",description="Destroys an Iron Gate."}
    if mode=="old-tool" then book.keg=keg end
    local function unit(id,label,x,relation)
        local t=visible(id,label,x)
        t.coordY,t.coordZ,t.relation,t.healthMax=8,0,relation,100
        return t
    end
    local route={
        {"Collect 2 Sealed Crates and bring them to Quartermaster Tia", "Sealed Crate",12,"pickup"},
        {false,"Sealed Crate",20,"pickup"},
        {false,"Quartermaster Tia",28,"deliver"},
        {"Loot 2 Wolf Pelts from Black Wolves","Black Wolf",39,"drop"},
        {false,"Black Wolf",51,"drop"},
        {"Deliver 2 Wolf Pelts to Tanner Jan","Tanner Jan",59,"deliver"},
        {"Destroy Wolf Dens in the thicket","Wolf Den",68,"attack"},
        {"Destroy the Signal Beacon","Signal Beacon",76,"operate"},
        {"Repair the Broken Console","Broken Console",84,"operate"},
        {"Use a Powder Keg on the Iron Gate","Iron Gate",92,"grant"},
        {"Release the Trapped Scout","Trapped Scout",100,"operate"},
        {"Defeat General Morro","General Morro",109,"attack"},
    }
    local quest={id="supplies-"..name,name="Supplies for the outpost",domain="instant",objective={}}
    local labels={"Picked up crate 1","Picked up crate 2","Delivered both crates",
        "Looted wolf pelt 1","Looted wolf pelt 2","Delivered both pelts",
        "Destroyed the den","Disabled the beacon","Repaired the console",
        "Used the keg on the gate","Released the scout","Defeated the commander"}
    local huntDelivery=mode=="hunt-deliver" or mode=="hunt-auto" or mode=="hunt-no-bag"
    local huntTool=mode=="hunt-tool" or mode=="hunt-tool-auto" or mode=="hunt-no-grant"
    local acquire=mode=="fetch-tool" or mode=="no-grant" or huntTool
    if mode=="props" or field then
        route[1][1]="Bring 2 Sealed Crates to Quartermaster Tia"
        route[10][1]="Destroy the Iron Gate using a Powder Keg"
    elseif mode=="split" then
        route[1][1]="Pick up 2 Sealed Crates then deliver to Quartermaster Tia"
        route[4][1]="Wolf Pelts looted from Black Wolves (0/2)"
        route[8][1]="Signal Beacon disabled"
        route[9][1]="Broken Console repaired"
    elseif mode=="cargo" then
        route[1][1]="Bring 1 Sealed Crate and 1 Field Kit to Quartermaster Tia"
        route[2][2]="Field Kit"
    elseif mode=="bounty" then
        route[7][1],route[7][2]="Kill the Scoutmaster","Scoutmaster"
        table.insert(route,8,{"Defeat the Outpost Captain","Outpost Captain",72,"attack"})
    elseif huntDelivery then
        -- A single tracker row counts the delivery. The only evidence
        -- that the hunt is over is the player's own two stacks.
        route[4][1]="Kill Black Wolves to collect 2 Wolf Pelts and bring them to Tanner Jan"
        route[6][1]=false
    elseif huntTool then
        route[10][1]=false
        table.insert(route,10,{"Defeat the Powder Guard and loot a Powder Keg then use it to destroy the Iron Gate",
            "Powder Guard",87,"drop"})
    elseif acquire then
        route[10][1]=false
        table.insert(route,10,{"Retrieve a Powder Keg from Supply Chests and use it to destroy the Iron Gate",
            "Supply Chest",87,"acquire"})
    end
    local world,bag,effects={},{},{}
    local active,complete,goal,step,selected,hovered,pending,readyAt,unitNow,grantAt
    local function advance()
        step=(step or 0)+1
        if unitNow then world[unitNow.id]=nil end
        selected,pending=nil,nil
        local row=route[step]
        if not row then
            goal.countDone=goal.count
            if mode~="no-event" then
                handlers.complete(nil,{[quest.id]=true})
                active,complete=false,true
            end
            return
        end
        if row[1] then
            local separateLoot=row[4]=="drop" and not huntDelivery and not (huntTool and step==10)
            goal={description=row[1],countDone=0,count=separateLoot and 2 or 1}
            quest.objective={[step]=goal}
            if mode=="split" and step==4 then
                -- Delivery is listed first. An open near match and an
                -- exact but finished source must not shadow the loot.
                quest.objective={
                    [2]={description=route[6][1],countDone=0,count=1},
                    [5]={description="Loot Wolf Pelt Scraps from Bears"},
                    [9]={description="Gather Wolf Pelts from Lynxes",countDone=2,count=2},
                    hides=goal,
                }
            elseif mode=="bounty" and step==7 then
                quest.objective={
                    [1]={description=route[8][1],countDone=0,count=1},
                    [3]={description="Slay Mercenary",complete=true},
                    scout=goal,
                }
                -- The earlier goal is only visible as somebody else's
                -- target. Complete the second open goal first.
                world.taken=unit("taken",route[8][2],60,"hostile")
                world.taken.tagged="other"
                world.done=unit("done","Mercenary",61,"hostile")
            elseif mode=="bounty" and step==8 then
                world.taken,world.done=nil,nil
                quest.objective={[1]=goal,scout={description=route[7][1],count=1,countDone=1}}
            end
        end
        local attackable=row[4]=="attack" or row[4]=="drop"
        unitNow=unit("u"..step,row[2],row[3],attackable and "hostile" or "friendly")
        if field then
            local point=assert(field["supply"..step])
            unitNow.coordX,unitNow.coordY,unitNow.coordZ=point.x,point.y,point.z
        end
        if mode=="props" or field then
            if row[4]=="pickup" or step==8 or step==9 then
                unitNow.health,unitNow.healthMax,unitNow.relation=nil,nil,nil
                goal.indicator={{x=unitNow.coordX,y=unitNow.coordY,z=unitNow.coordZ,radius=1}}
            elseif row[4]=="grant" then
                unitNow.relation="hostile"
            end
        end
        world[unitNow.id]=unitNow
        -- A similar unit, a player and another player's corpse are all
        -- closer than the real target. They must never receive an action.
        world.look=unit("look",row[2].." Guard",row[3]-4,unitNow.relation)
        world.player=unit("player",row[2],row[3]-5,unitNow.relation)
        world.player.player=true
        world.dead=unit("dead","Black Wolf",row[3]-6,"hostile")
        world.dead.health,world.dead.loot=0,"stranger"
        if huntDelivery and step==6 then
            world.extra=unit("extra","Black Wolf",52,"hostile")
        end
        if field then
            for _,t in ipairs({world.look,world.player,world.dead}) do
                t.coordX,t.coordY,t.coordZ=me.coordX,me.coordY,me.coordZ
            end
        end
        if row[4]=="grant" then
            readyAt=now+2.6
            if acquire then
                -- A second guard or chest stays visible before the grant.
                -- The original objective, count and text remain unchanged.
                world.spare=huntTool and unit("spare","Powder Guard",88,"hostile")
                    or unit("spare","Supply Chest",88,"friendly")
                if mode~="no-grant" and mode~="hunt-no-grant" then grantAt=now+1.8 end
            else
                book.keg=keg
            end
        end
    end
    local function keys(source)
        local list={}
        for id in pairs(source) do list[id]=true end
        return list
    end
    local function details(source,arg)
        if type(arg)~="table" then return source[arg] end
        local result={}
        for id in pairs(arg) do result[id]=source[id] end
        return result
    end
    local function store(label)
        local id="item"..step
        bag[id]={id=id,type=label,name=label,stack=1}
    end
    Inspect.Unit.Lookup=function(spec)
        if spec=="player" then return me.id end
        if spec=="player.target" then return selected end
        if spec=="player.target.target" and me.combat then return me.id end
    end
    Inspect.Unit.List=function() return keys(world) end
    Inspect.Unit.Detail=function(arg)
        if arg==me.id then return me end
        return details(world,arg)
    end
    Inspect.Unit.Castbar=function(id)
        if id==me.id and now<castingUntil then return {remaining=castingUntil-now} end
    end
    Inspect.Shard=function() return {name=me.shard} end
    Inspect.Ability.New.List=function() return keys(book) end
    Inspect.Ability.New.Detail=function(arg) return details(book,arg) end
    Inspect.Quest.List=function() return active and {[quest.id]=true} or {} end
    Inspect.Quest.Detail=function(id) if active and id==quest.id then return quest end end
    Utility={Item={Slot={Quest=function() return "quest" end}}}
    Inspect.Item={List=function(spec)
        assert(spec=="quest")
        if mode=="no-bag" or (mode=="hunt-no-bag" and step==4) then return nil end
        local slots={}
        for id in pairs(bag) do slots["slot"..id]=id end
        return slots
    end,Detail=function(arg) return details(bag,arg) end}
    locked=false
    if taxi.linkEpoch then frames.RiftTaxiLink.click() end
    tick()
    assert(taxi.current and taxi.current.player.id==me.id)
    frames.RiftTaxiLink.click()
    active=true
    advance()
    local function render(x,y,z)
        now=now+.11
        me.coordX,me.coordY,me.coordZ=x,y,z
        -- A clicked unit can remain selected for several updates. A
        -- disappearing target, a new stack and a new journal entry need
        -- not arrive in the same order in every client update.
        if pending and now>=pending then
            local verb=route[step][4]
            if verb=="pickup" then store(route[step][2])
            elseif verb=="acquire" then store("Powder Keg")
            elseif verb=="drop" and huntTool and step==10 then store("Powder Keg")
            elseif verb=="drop" then
                if mode~="group-only" then store("Wolf Pelt") end
                if not huntDelivery then goal.countDone=goal.countDone+1 end
            elseif verb=="deliver" then bag={} end
            advance()
        end
        if grantAt and now>=grantAt then book.keg,grantAt=keg,nil end
        if retained then me[pool]=math.min(100,me[pool]+1.1) end
        for _,a in pairs(byCommand) do
            if type(a)=="table" then
                a.target=selected
                a.currentCooldownRemaining=math.max(0,globalReady-now,(cooldowns[a.id] or 0)-now)
            end
        end
        keg.target=selected
        keg.currentCooldownRemaining=math.max(0,(readyAt or 0)-now)
        handlers.tick()
        assert(taxi.current and frames.RiftTaxiGrid.visible,frames.RiftTaxiLine2.text)
        local grid={}
        for i=1,208 do grid[i]=assert(frames["RiftTaxiCell"..i].rgb) end
        return grid
    end
    local function point(number)
        if hovered then hovered.leave() end
        hovered=assert(frames["RiftTaxiAction"..number])
        assert(hovered.visible)
        hovered.enter()
    end
    local function click()
        assert(hovered and hovered.visible and active and not pending,"unexpected or repeated action")
        local command=assert(hovered.macro)
        if hovered.click then hovered.click() end
        local verb=route[step][4]
        if command=="targetexact "..unitNow.name then
            assert(not locked)
            selected=unitNow.id
            return
        end
        assert(selected==unitNow.id,command)
        local distance=math.sqrt((me.coordX-unitNow.coordX)^2+(me.coordY-unitNow.coordY)^2
            +(me.coordZ-unitNow.coordZ)^2)
        if command=="cast Self Care" and recovery then
            assert(locked and me.health==30)
            me.health=95
            return
        elseif byCommand[command] then
            local a=byCommand[command]
            assert(type(a)=="table" and (verb=="attack" or verb=="drop") and unitNow.health>0)
            assert(a.target==selected and distance<=a.rangeMax and distance>=(a.rangeMin or 0))
            assert(not a.unusable and a.currentCooldownRemaining==0 and now>=castingUntil)
            local cost="cost"..pool:sub(1,1):upper()..pool:sub(2)
            assert(me[pool]>=(a[cost] or 0) and not a.focusMin and not a.focusMax)
            if field and not field.clear(me.coordX,me.coordZ,unitNow.coordX,unitNow.coordZ,true) then return end
            used[#used+1]=a.name
            if retained then
                me[pool]=me[pool]-(a[cost] or 0)
                castingUntil=now+(a.castingTime or 0)
                globalReady=now+1.1
                cooldowns[a.id]=now+(a.cooldown or 0)
            end
            handlers.damage(nil,{caster=me.id,target=selected,damage=50,abilityNew=a.id})
            unitNow.health=unitNow.health-50
            locked=unitNow.health>0
            unitNow.combat,me.combat=locked,locked
            if locked then
                if recovery then me.health=30 end
                return
            end
            local auto=mode=="auto-credit" or mode=="hunt-auto"
                or (step==10 and (mode=="hunt-tool-auto" or mode=="hunt-no-grant"))
            if verb=="drop" and not auto then
                unitNow.loot=mode=="no-rights" and "stranger" or me.id
                if mode=="clear-target" then selected=nil end
                return
            end
        else
            assert(not locked and distance<=3 and verb~="attack")
            if field and not field.clear(me.coordX,me.coordZ,unitNow.coordX,unitNow.coordZ) then return end
            if verb=="grant" then
                assert(command=="cast Powder Keg" and keg.target==selected and now>=readyAt)
            else
                assert(command=="interact",command)
                if verb=="drop" then assert(unitNow.health==0 and unitNow.loot==me.id) end
                if verb=="deliver" then
                    local total={}
                    for _,row in pairs(bag) do total[row.name]=(total[row.name] or 0)+row.stack end
                    if step==3 and mode=="cargo" then
                        assert(total["Sealed Crate"]==1 and total["Field Kit"]==1)
                    else
                        assert(total[step==3 and "Sealed Crate" or "Wolf Pelt"]==2)
                    end
                end
            end
        end
        effects[step]=field and labels[step] or verb
        pending=now+(verb=="pickup" and 1.55 or .63)
    end
    local function receipt()
        assert(complete and not active and #effects==#route)
        local entry=assert(taxi.current.log[#taxi.current.log])
        assert(entry.source=="Event.Quest.Complete" and entry.id==quest.id)
        local hits=(mode=="bounty" or huntTool) and 10 or 8
        assert(entry.objectiveHits==hits and entry.learnedDamage==hits*50)
        if hovered then hovered.leave() end
        if field then return entry.hits end
        return table.concat(effects,",")
    end
    return {render=render,point=point,click=click,receipt=receipt,effects=effects,used=used,
        defenses=function() return 0 end}
end
