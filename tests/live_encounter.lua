-- Appended only by check_live_addon.py to use the same fake public API,
-- event handlers and UI frames as live_addon.lua. Model the effects of
-- actual bound macros. No script strings are evaluated, no real controls
-- are used, and no state is read from a RIFT installation.
local function beginEncounter(name,calling,spell,reach,resource,recovery,barrels)
    local me=player("actor-"..name)
    me.name,me.calling,me.availability,me.role=name,calling,"full",1
    me.coordX,me.coordY,me.coordZ,me.health=0,8,0,100
    me[resource]=100
    local selected,hovered,finishAt,complete
    local world={}
    local function spawn(id,label,x,relation)
        local t=visible(id,label,x)
        t.coordY,t.coordZ,t.relation,t.healthMax=8,0,relation,100
        world[id]=t
    end
    spawn("first","Sentry",20,"hostile")
    spawn("second","Sentry",35,"hostile")
    spawn("captive","Captive",46,"friendly")
    local kill={description="Defeat the Sentries",count=2,countDone=0}
    local rescue={description="Free the Captive",count=1,countDone=0}
    local deploy={description="Deploy a Beacon at the camp",count=2,countDone=0,
        indicator={{x=58,y=8,z=0,radius=1},{x=70,y=8,z=0,radius=1}}}
    local quest={id="adventure-"..name,domain="instant",name="The hill camp",
        objective={[1]=kill,[4]=rescue,[8]=deploy}}
    local douse
    if barrels then
        -- Both variants have a distant area and lookalikes. Only one
        -- exposes the actual implement as a living, unowned unit.
        douse={description="Douse bonfires of mutant hunters using nearby water barrels",
            count=10,countDone=0,indicator={{x=245,y=9,z=0,radius=200}}}
        quest.objective={[1]=douse}
        spawn("wrong","Water Barrel Guard",45,"friendly")
        spawn("bonfire","Bonfire",46,"friendly")
    end
    local attack={id="specific-"..name,name=spell,rangeMax=reach,description="Deals 50 damage."}
    attack["cost"..resource:sub(1,1):upper()..resource:sub(2)]=5
    local abilities={[attack.id]=attack}
    if recovery then
        abilities.aid={id="aid",name="Self Care",target=me.id,
            description="Heals you for 65% of maximum health."}
    end
    local function keys(map)
        local result={}
        for id in pairs(map) do result[id]=true end
        return result
    end
    local function subset(map,request)
        if type(request)~="table" then return map[request] end
        local result={}
        for key in pairs(request) do result[key]=map[key] end
        return result
    end
    Inspect.Unit.Lookup=function(spec)
        if spec=="player" then return me.id end
        if spec=="player.target" then return selected end
        if spec=="player.target.target" and me.combat then return me.id end
    end
    Inspect.Unit.List=function() return keys(world) end
    Inspect.Unit.Detail=function(id)
        if id==me.id then return me end
        return subset(world,id)
    end
    Inspect.Unit.Castbar=function() end
    Inspect.Shard=function() return {name=me.shard} end
    Inspect.Ability.New.List=function() return keys(abilities) end
    Inspect.Ability.New.Detail=function(id) return subset(abilities,id) end
    local active=false
    Inspect.Quest.List=function() return active and {[quest.id]=true} or {} end
    Inspect.Quest.Detail=function(id) if active and id==quest.id then return quest end end
    locked=false
    if taxi.linkEpoch then frames.RiftTaxiLink.click() end
    tick()
    assert(taxi.current and taxi.current.player.id==me.id)
    frames.RiftTaxiLink.click()
    active=true

    local function render(x)
        -- Keep the publication clock independent of the driver's 23 ms
        -- outer loop. Every grid cell uses the real frame's display color.
        now=now+.11
        me.coordX=x
        if barrels=="units" and x>=45 and douse.countDone<douse.count then
            local id="barrel"..douse.countDone
            if not world[id] then spawn(id,"Water Barrel",55+4*douse.countDone,"friendly") end
        end
        attack.target=selected
        if finishAt and now>=finishAt then
            if not douse and deploy.countDone==0 then
                deploy.countDone,finishAt=1,nil
            else
                handlers.complete(nil,{[quest.id]=true})
                active,complete,finishAt=false,true,nil
            end
        end
        handlers.tick()
        assert(taxi.current and frames.RiftTaxiGrid.visible,frames.RiftTaxiLine2.text)
        local grid={}
        for i=1,208 do grid[i]=assert(frames["RiftTaxiCell"..i].rgb) end
        return grid
    end
    local function point(number)
        if hovered then hovered.leave() end
        hovered=frames["RiftTaxiAction"..number]
        assert(hovered and hovered.visible,"cursor outside visible button")
        hovered.enter()
    end
    local function click()
        assert(hovered and hovered.visible and not complete,"click on missing control")
        local command=assert(hovered.macro)
        if hovered.click then hovered.click() end
        if barrels then
            local id="barrel"..douse.countDone
            local barrel=assert(world[id],"barrel not in the unit list")
            if command=="targetexact Water Barrel" then
                selected=id
            elseif command=="interact" then
                assert(selected==id and math.abs(me.coordX-barrel.coordX)<=3)
                douse.countDone,selected,world[id]=douse.countDone+1,nil,nil
                if douse.countDone==douse.count then finishAt=now+.55 end
            else
                error("unexpected action for water barrels: "..command)
            end
        elseif command=="targetexact Sentry" then
            assert(not locked and kill.countDone<2)
            selected=kill.countDone==0 and "first" or "second"
        elseif command=="cast "..spell then
            local unit=assert(world[selected])
            assert(unit.relation=="hostile" and math.abs(unit.coordX-me.coordX)<=reach)
            assert(me[resource]>=5 and me.health>=35)
            me[resource]=me[resource]-5
            handlers.damage(nil,{caster=me.id,target=selected,damage=50,abilityNew=attack.id})
            unit.health=unit.health-50
            if unit.health>0 then
                me.health=recovery=="blocked" and 47 or recovery and 30 or 68
                locked,me.combat,unit.combat=true,true,true
            else
                world[selected]=nil
                locked,me.combat,selected=false,false,nil
                if recovery=="blocked" then me.health=100 end
                kill.countDone=kill.countDone+1
            end
        elseif command=="cast Self Care" then
            assert(recovery and locked)
            if recovery=="blocked" then
                -- The client rejected the heal despite nominal readiness.
                -- A second, independent action must resolve this fight.
                assert(me.health==47)
            else
                assert(me.health==30)
                me.health=95
            end
        elseif command=="targetexact Captive" then
            assert(not locked and kill.countDone==2)
            selected="captive"
        elseif command=="interact" then
            assert(selected=="captive" and math.abs(me.coordX-46)<=3)
            rescue.countDone,selected,world.captive=1,nil,nil
            abilities.beacon={id="beacon",name="Deploy Beacon",description="Deploys a beacon."}
        elseif command=="cast Deploy Beacon" then
            local location=deploy.indicator[deploy.countDone+1]
            assert(not selected and rescue.countDone==1 and not locked and math.abs(me.coordX-location.x)<=3)
            assert(not finishAt,"duplicate quest tool")
            finishAt=now+.55
        else
            error("unexpected secure command "..command)
        end
    end
    local function changeActor() me.id,me.name="other-actor","Other" end
    local function receipt()
        assert(complete and not active)
        local entry=assert(taxi.current.log[#taxi.current.log])
        assert(entry.source=="Event.Quest.Complete" and entry.id==quest.id)
        if barrels then
            assert(douse.countDone==10 and entry.hits==0)
        else
            assert(kill.countDone==2 and rescue.countDone==1)
            assert(entry.objectiveHits==4 and entry.learnedDamage==200)
        end
        if hovered then hovered.leave() end
        return entry.hits
    end
    return {render=render,point=point,click=click,receipt=receipt,changeActor=changeActor}
end

return samplesForPython,frames,beginEncounter
