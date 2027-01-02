-- Rehearse saved English IA instructions against invented client responses.
-- The journal exposed the words and counts, not these spells, object IDs,
-- wave timings, positions or loot rules. Only RGB cells reach the driver.
-- Append to live_addon.lua in the isolated installed-package test.
local function beginFieldwork(mode)
    local drill=mode=="drill" or mode=="missing-gem" or mode=="high-site"
    local thaw=mode=="wassail" or mode=="lost-wassail" or mode=="wrong-wassail"
    local assembly=mode=="assemble" or mode=="unmarked-box"
    local edge=mode=="defense-edge"
    local rift=mode=="defense" or mode=="idle-ally" or edge
    local me=player("field-"..mode)
    me.name,me.calling,me.role,me.availability="Birch","rogue",1,"full"
    me.coordX,me.coordY,me.coordZ,me.health=0,8,0,100
    local ally=player("other")
    ally.player,ally.availability,ally.coordY,ally.coordZ=true,"full",8,0
    local attack={id="shot",name="Ranger Shot",description="Deals 50 damage.",rangeMax=30}
    local tool=drill and {id="tool",name="Place Drill",description="Places a drill on volatile ground."}
        or {id="tool",name="Gnar Probe",description="Uproots a Gorging Monarch."}
    if mode=="wrong-probe" then tool.description="Weakens a Gorging Monarch." end
    local book={shot=attack}
    local world,events={},{}
    local scene=drill and "Drilling for Gems" or rift and "Planar Defense" or "Gnar Gems"
    if thaw then scene="Something for the Chill" end
    if assembly then scene="Assemble With Care" end
    local q={id="fieldwork-"..mode,name=scene,domain="instant"}
    local active,complete,selected,hovered,unit,stage,goal,pending
    local n=1
    local function spawn(id,label,x,relation)
        local t=visible(id,label,x)
        t.zone=me.zone
        t.coordY,t.coordZ,t.relation,t.healthMax=8,0,relation,100
        world[id]=t
        return t
    end
    local function change(nextStage)
        stage,selected,unit,world=nextStage,nil,nil,{}
        if stage=="done" then
            handlers.complete(nil,{[q.id]=true})
            active,complete=false,true
        elseif stage=="thaw" then
            -- No inventory command is valid here. The only positive
            -- response is the simulated grant on the correct guard.
            local x=6*n
            spawn("wrong","Frozen Guard Captain",x-3,"friendly")
            spawn("enemy","Frozen Guard",x-2,"hostile")
            unit=spawn("guard"..n,"Frozen Guard",x,"friendly")
        elseif stage=="assemble" then
            local x=6*n
            spawn("look","Box of Decoration",x-2,"friendly")
            unit=spawn("box"..n,"Box of Decorations",x,nil)
            unit.health,unit.healthMax=nil,nil
            goal.indicator={{x=x,y=8,z=0,radius=mode=="unmarked-box" and 120 or 1}}
        elseif stage=="place" then
            local site=goal.indicator[n]
            -- An eligible-looking gem by a later drill site cannot be
            -- collected before our own first placement.
            spawn("premature","Gem",site.x+8,"friendly")
        elseif stage=="pickup" then
            local site=goal.indicator[n]
            spawn("look","Gemstone",site.x,"friendly")
            spawn("away","Gem",site.x+8,"friendly")
            spawn("other-floor","Gem",site.x,"friendly").coordY=15
            if mode~="missing-gem" then
                unit=spawn("gem"..n,"Gem",site.x+.5,nil)
                unit.health,unit.healthMax=nil,nil
            end
        elseif stage=="approach" then
            -- A point with the event name is not a usable shortcut.
            spawn("fake","Earth Rift",5,"friendly")
        elseif rift then
            local x=(edge and 178 or 5)+6*n
            ally.coordX,ally.combat=x-1,mode~="idle-ally"
            unit=spawn("enemy"..n,n==4 and "Stone Warden" or "Stone Guard",x,"hostile")
            unit.combat=true
            -- A rift is an event. The matching friendly object and
            -- a closer idle enemy must both be ignored.
            spawn("fake","Earth Rift",x-4,"friendly")
            spawn("idle","Stone Guard",x-5,"hostile")
        else
            unit=spawn("monarch"..n,"Gorging Monarch",6*n,"hostile")
            local dead=spawn("stranger","Gorging Monarch",6*n-2,"hostile")
            dead.health,dead.loot=0,"stranger"
        end
    end
    local function advance()
        pending=nil
        if stage=="place" then
            change("pickup")
        elseif stage=="probe" then
            goal={description="Collect Pristine Bellygems from Gorging Monarchs 0/10",count=10,countDone=0}
            q.objective={[2]=goal}
            stage="hunt"  -- same ID and selection
        else
            n=n+1
            if rift then
                change(n>4 and "done" or "fight")
            else
                goal.countDone=n-1
                goal.description=goal.description:gsub("%d+/%d+$",tostring(n-1).."/"..goal.count)
                change(n>goal.count and "done" or (thaw or assembly) and stage or drill and "place" or "hunt")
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
    Inspect.Unit.Lookup=function(spec)
        if spec=="player" then return me.id end
        if spec=="player.target" then return selected end
        if rift and stage=="fight" then
            if spec=="group01" then return ally.id end
            if spec=="group01.target" then return unit.id end
        end
    end
    Inspect.Unit.List=function() return keys(world) end
    Inspect.Unit.Detail=function(arg)
        if arg==me.id then return me end
        if arg==ally.id then return ally end
        return details(world,arg)
    end
    Inspect.Unit.Castbar=function() end
    Inspect.Shard=function() return {name=me.shard} end
    Inspect.Ability.New.List=function() return keys(book) end
    Inspect.Ability.New.Detail=function(arg) return details(book,arg) end
    Inspect.Quest.List=function() return active and {[q.id]=true} or {} end
    Inspect.Quest.Detail=function(id) if active and id==q.id then return q end end
    locked=false
    if taxi.linkEpoch then frames.RiftTaxiLink.click() end
    tick()
    assert(taxi.current and taxi.current.player.id==me.id)
    frames.RiftTaxiLink.click()
    active=true
    if thaw then
        -- Match the recorded tracker and rounded distance. The actual
        -- tooltip and unit positions are unknown. Simulate a new tool
        -- before a portal and a fresh book immediately after loading.
        goal={description="Deliver Wassail to thaw out Frozen Guards at the Chancel of Labors 0/8",
            count=8,countDone=0,indicator={{x=76.56,y=10.84,z=0,radius=120}}}
        q.objective={[1]=goal}
        tool={id="tool",name="Deliver Wassail",description="Thaws out a Frozen Guard."}
        book.tool=tool
        tick()
        assert(taxi.current.task.mode=="use" and not taxi.current.grantReady)
        taxi.invalidate()
        me.zone="z2"
        now=now+3
        if mode=="lost-wassail" then book.tool=nil end
        if mode=="wrong-wassail" then tool.description="Heals a Frozen Guard." end
        change("thaw")
    elseif assembly then
        goal={description="Assemble the Boxes of Decorations 0/8",count=8,countDone=0}
        change("assemble")
    elseif drill then
        goal={description="Place a drill on volatile ground and pick up any gems found 0/8",
            count=8,countDone=0,indicator={}}
        for i=1,8 do
            goal.indicator[i]={x=8*i,y=8,z=0,radius=1}
        end
        -- Use the recorded relative distance and elevation on the
        -- unreachable site, rotated onto this exercise's forward axis.
        if mode=="high-site" then goal.indicator={{x=157.23,y=8+39.69,z=0}} end
        book.tool=tool
        change("place")
    elseif rift then
        goal={description="Close an Earth Rift in Freemarch"}
        if edge then
            -- The observed event center lies beyond the trial radius.
            -- Its near edge can still be reached. No ally is visible yet.
            goal.indicator={{x=225.47,y=8+6.28,z=0,radius=45}}
        end
        change(edge and "approach" or "fight")
    else
        goal={description="Use the Gnar Probe to uproot a Gorging Monarch"}
        book.tool=tool
        change("probe")
    end
    q.objective={[1]=goal}
    local function render(x,y,z)
        now=now+.11
        me.coordX,me.coordY,me.coordZ=x,y,z
        if stage=="approach" and x>=180.47 then change("fight") end
        if pending and now>=pending then advance() end
        attack.target,tool.target=selected,selected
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
        local command=assert(hovered and hovered.visible and hovered.macro)
        assert(active and not pending,mode.." repeated "..command)
        if hovered.click then hovered.click() end
        if stage=="place" then
            local m=goal.indicator[n]
            assert(command=="cast Place Drill" and not selected and math.abs(me.coordX-m.x)<=3
                and m.y==me.coordY and me.coordZ==m.z,command)
        elseif unit and command=="targetexact "..unit.name then
            assert(not selected and not locked and unit.health~=0)
            selected=unit.id
            return
        else
            assert(unit and unit.id==selected,mode.." unexpected "..command)
            local d=math.abs(me.coordX-unit.coordX)
            if stage=="probe" then
                assert(command=="cast Gnar Probe" and mode~="wrong-probe" and d<=3)
            elseif stage=="thaw" then
                assert(mode=="wassail" and command=="cast Deliver Wassail" and d<=3)
                assert(tool.target==unit.id and unit.relation=="friendly")
            elseif stage=="assemble" then
                assert(mode=="assemble" and command=="interact" and d<=3 and not unit.health)
            elseif stage=="hunt" or stage=="fight" then
                assert(command=="cast Ranger Shot" and unit.health>0 and d<=30)
                assert(not rift or ally.combat)
                handlers.damage(nil,{caster=me.id,target=selected,damage=50,abilityNew=attack.id})
                unit.health=unit.health-50
                locked=unit.health>0
                me.combat=locked
                if locked then return end
                if not rift then
                    unit.loot,stage=me.id,"loot"
                    return
                end
            else
                assert(command=="interact" and d<=3 and (stage=="pickup"
                    or (stage=="loot" and unit.loot==me.id and unit.health==0)))
            end
        end
        events[#events+1]=stage
        pending=now+.48
    end
    local function receipt()
        assert(complete and not active and not locked)
        local entry=assert(taxi.current.log[#taxi.current.log])
        assert(entry.source=="Event.Quest.Complete" and entry.id==q.id)
        return table.concat(events,","),entry.hits,entry.objectiveHits
    end
    return {render=render,point=point,click=click,receipt=receipt,effects=events}
end
