-- Appended by the offline add-on and IA field checks to use the same fake public API,
-- event handlers and UI frames as live_addon.lua. Model the effects of
-- actual bound macros. No script strings are evaluated, no real controls
-- are used, and no state is read from a RIFT installation.
local function beginEncounter(name,calling,spell,reach,resource,recovery,mode,retainedBook)
    -- A field supplies only the fake client's spawn points and line of
    -- effect. Its surfaces and the locations of later stages are never
    -- published to the driver as movement or objective progress.
    local field=type(mode)=="table" and mode
    if field and field.supplies then
        return beginSupplies(name,calling,spell,reach,resource,field,recovery)
    end
    local ridge=mode=="ridge" or (field and field.hunt)
    local council=mode=="council"
    local yetis=mode=="yetis"
    local frostpaw=mode=="frostpaw"
    local blackroot=mode=="blackroot"
    local legions=mode=="legions"
    local storm=mode=="storm"
    local village=mode=="gustriders" or legions or storm
    local hunt=mode=="winterguard" or yetis or village or frostpaw or blackroot
    local huntName=blackroot and "Blackroot Treant" or frostpaw and "Frostpaw Stalker"
        or yetis and "Winter Yeti" or "Winterguard Assassin"
    local barrels=mode=="units" or mode=="objects" or (field and field.douse)
    local dens=field and field.den
    local me=player("actor-"..name)
    me.name,me.calling,me.availability,me.role=name,calling,"full",1
    me.coordX,me.coordY,me.coordZ,me.health=0,8,0,100
    if field then
        me.coordX,me.coordY,me.coordZ=field.start.x,field.start.y,field.start.z
    end
    -- player() starts with a rogue's energy. This model supplies
    -- exactly one pool to the current actor and no secondary charges.
    local pools={costPower="power",costMana="mana",costEnergy="energy",costCharge="charge",
        costSpirit="spirit",costPlanarCharge="planarCharge"}
    for _,pool in pairs(pools) do me[pool]=nil end
    me[resource]=100
    local selected,hovered,finishAt,complete
    local deployed={}
    local world={}
    local function spawn(id,label,x,relation)
        local t=visible(id,label,x)
        t.coordY,t.coordZ,t.relation,t.healthMax=8,0,relation,100
        if field then
            -- Put misleading lookalikes at the start. Every actual
            -- objective must have its own explicit, checked spawn.
            local decoy=id=="player" or id=="ally" or id=="similar" or id=="wrong" or id=="bonfire"
            local p=assert(field[id] or (decoy and field.start))
            t.coordX,t.coordY,t.coordZ=p.x,p.y,p.z
        end
        world[id]=t
    end
    if not (council or hunt) and not (field and (field.hunt or field.douse or field.den)) then
        spawn("first","Sentry",20,"hostile")
        if not field then spawn("second","Sentry",35,"hostile") end
        spawn("captive","Captive",46,"friendly")
    end
    local kill={description="Defeat the Sentries",count=2,countDone=0}
    local rescue={description="Free the Captive",count=1,countDone=0}
    local deploy={description="Deploy a Beacon at the camp",count=2,countDone=0,
        indicator={{x=58,y=8,z=0,radius=1},{x=70,y=8,z=0,radius=1}}}
    if field then deploy.indicator={field.site1,field.site2} end
    local quest={id="adventure-"..name,domain="instant",name="The hill camp",
        objective={[1]=kill,[4]=rescue,[8]=deploy}}
    local douse,ambushAt
    local defenses=0
    local inView=false
    local boss,patrolName,leaderName
    if village then
        -- Both counters are open at the start. Only the fake server
        -- awards credit. The Winterguard wording and initial counts
        -- were observed, but unit names, positions and order are modeled.
        patrolName=(legions or storm) and "Storm Legion Invader" or "Rimetaloned Gustrider"
        leaderName=(legions or storm) and "Winterguard Commander" or "Empowered Gustrider"
        kill.description=legions and "Kill Storm Legion Invaders at the Chancel of Labors"
            or storm and "Kill Storm Legion Invaders near the Yule Village"
            or "Kill Rimetaloned Gustriders near the Yule Village"
        kill.count=legions and 9 or 6
        kill.indicator={{x=75,y=35,z=65,radius=legions and 100 or 175}}
        boss={description=legions and "Kill Winterguard Commanders" or storm and "Kill Winterguard Commander"
            or "Kill Empowered Gustrider",
            countDone=0,count=legions and 2 or 1,indicator=kill.indicator}
        quest.objective={[1]=kill,[2]=boss}
    elseif blackroot then
        -- Only the journal and 0/8 were seen at departure. Reuse the
        -- synthetic slanted wall. No Gloamwood landing was measured.
        quest.name="Blood on the Roots"
        kill.description="Kill Blackroot Treants in Grove of the Ancients"
        kill.count=8
        kill.indicator={{x=75,y=8,z=0,radius=75}}
        quest.objective={[1]=kill}
        spawn("similar","Blackroot Treant Keeper",4,"hostile")
    elseif frostpaw then
        -- Rounded, translated marker geometry. The entry slope, cover,
        -- nine spawns and all combat outcomes are model assumptions.
        kill.description="Kill Frostpaw Stalkers"
        kill.count=9
        kill.indicator={{x=216,y=40,z=0,radius=140}}
        quest.objective={[1]=kill}
    elseif hunt then
        -- The ravine's high area marker and objective are based on a
        -- stationary preview. Visibility and every spawn are invented.
        kill.description=yetis and "Kill Winter Yetis at Kestrel's Cry Ravine"
            or "Kill Winterguard Assassins at the Chancel of Labors"
        kill.count=8
        kill.indicator=yetis and {{x=142.5,y=44.25,z=0,radius=140}}
            or {{x=64,y=22,z=0,radius=75}}
        quest.objective={[1]=kill}
    elseif council then
        kill.description="Kill leaders of the Goblin War Council in Sterling Hills 0/2"
        kill.indicator={{x=131,y=8,z=0,radius=20}}
        quest.objective={[1]=kill}
    elseif dens then
        kill.count=3
        quest.objective={[1]=kill}
    elseif ridge then
        kill.description="Kill Ember Crest Creatures in the hollow"
        kill.count=5
        kill.indicator={{x=112,y=31.9375,z=0,radius=120}}
        if field then
            local center=field.creature0
            kill.indicator={{x=center.x,y=center.y,z=center.z,radius=70}}
        end
        quest.objective={[1]=kill}
        spawn("player","Ember Crest Soldier",6,"hostile")
        world.player.player=true
        spawn("ally","Ember Crest Soldier",7,"friendly")
        spawn("similar","Ember Crested Soldier",9,"hostile")
    elseif barrels then
        -- Both variants have a distant area and lookalikes. Only one
        -- exposes the actual implement as a living, unowned unit.
        douse={description="Douse bonfires of mutant hunters using nearby water barrels",
            count=10,countDone=0,indicator={{x=245,y=9,z=0,radius=200}}}
        if field then
            -- Only the marker and radius are modeled on the previous
            -- admission. This is an invented field and set of units.
            local start=field.start
            douse.indicator={{x=start.x+245,y=start.y,z=start.z,radius=200}}
        end
        quest.objective={[1]=douse}
        spawn("wrong","Water Barrel Guard",45,"friendly")
        spawn("bonfire","Bonfire",46,"friendly")
    end
    local cost="cost"..resource:sub(1,1):upper()..resource:sub(2)
    -- A private offline run may supply inert learned abilities without
    -- changing the modeled encounter geometry or any production code.
    local retained=((council or hunt) and retainedBook) or (field and field.book)
    local abilities=retained or {}
    if not retained then
        local attack={id="specific-"..name,name=spell,rangeMax=reach,description="Deals 50 damage."}
        attack[cost]=5
        abilities[attack.id]=attack
    end
    -- Optional captured ability data is transferred as inert values.
    -- The shipped add-on must choose the slots. The fake client owns
    -- target changes, cooldowns, resource supply and fixed model damage.
    local byCommand,used,cooldowns,effects,unavailable={},{},{},{},{}
    local castingUntil,readyAt=0,0
    for _,a in pairs(abilities) do
        local command="cast "..a.name
        unavailable[a.id]=a.unusable
        byCommand[command]=byCommand[command] and "ambiguous" or a
    end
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
    Inspect.Unit.Castbar=function(id)
        if id==me.id and now<castingUntil then return {remaining=castingUntil-now} end
    end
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

    local families={"Sentry","Ravager","Guardian","Archer","Stalker"}
    local function render(x,y,z,heading)
        -- Keep the publication clock independent of the driver's 23 ms
        -- outer loop. Every grid cell uses the real frame's display color.
        now=now+.11
        me.coordX,me.coordY,me.coordZ=x,y,z
        if village and boss.countDone<boss.count then
            -- Battle with an unrelated close attacker gives zero
            -- progress on either line. The third patrol is selectable
            -- before the player can pass the slanted face.
            local n=kill.countDone+boss.countDone
            if n==1 and defenses==0 then
                -- The party counter can arrive before the attacker
                -- becomes selected. Preserve that observable clear.
                if not ambushAt then
                    ambushAt,locked,me.combat=now+.65,true,true
                elseif now>=ambushAt and not world.wildcat then
                    spawn("wildcat","Frostpaw Wildcat",x+2,"hostile")
                    world.wildcat.coordZ=z
                    selected,locked,me.combat,world.wildcat.combat="wildcat",true,true,true
                end
            else
                local id="village"..n
                -- A blind name search at the Storm Legion landing has
                -- no effect. Only walking into view reveals the patrol.
                if not world[id] and (not storm or x>=12) then
                    local label=n<kill.count and patrolName or leaderName
                    if storm then
                        spawn(id,label,31+n*4,"hostile")
                        world[id].coordZ=24+n*3
                    else
                        spawn(id,label,n<2 and 8+n*14 or 78+(n-2)*6,"hostile")
                        if n>=2 then world[id].coordZ=1 end
                    end
                end
            end
        elseif hunt and kill.countDone<kill.count then
            -- Treants are selectable through cover, but the plane below
            -- blocks damage. Other hunts reveal the first unit later.
            inView=inView or blackroot or (frostpaw and x>=70) or (not frostpaw and x>=31 and (yetis or z>=2))
            local id="winter"..kill.countDone
            if inView and not world[id] then
                local at=frostpaw and (84+kill.countDone) or (45+5*kill.countDone)
                spawn(id,huntName,at,"hostile")
                if blackroot then
                    world[id].coordZ=1
                elseif frostpaw then
                    world[id].coordY,world[id].coordZ=1.4,3
                else
                    world[id].coordY,world[id].coordZ=8+.045*at,6+3*(kill.countDone%2)
                end
            end
        elseif council and kill.countDone<kill.count then
            if x>=28 and not ambushAt then
                ambushAt=now
                local angle=heading+math.rad(108)
                spawn("caster","Goblin Flameweaver",x+3*math.cos(angle),"hostile")
                world.caster.coordZ=z+3*math.sin(angle)
                selected,locked,me.combat,world.caster.combat="caster",true,true,true
            elseif world.caster and now-ambushAt>=.35 then
                me.health=math.min(me.health,98)
            elseif defenses==1 and x>=108 then
                -- Invented role names, disclosed one at a time. An
                -- incidental attacker must never satisfy this counter.
                local id="leader"..kill.countDone
                if not world[id] then
                    local name=kill.countDone==0 and "Leader of the Goblin War Council"
                        or "Goblin War Council Leader"
                    spawn(id,name,126+kill.countDone*10,"hostile")
                end
            end
        elseif dens and kill.countDone<kill.count then
            local n=kill.countDone
            local id="den"..n
            local point=field[id]
            kill.description="Destroy Wolf Dens in the thicket "..n.."/3"
            kill.indicator={field["marker"..n]}
            -- Keep the cleared target visible as cleared for a tick.
            -- The fake client then auto-targets an unrelated attacker
            -- in combat. Its defeat can never advance the quest.
            if ambushAt and now>=ambushAt then
                local alpha="alpha"..n
                spawn(alpha,"Shadetouched Alpha",0,"hostile")
                selected,locked,me.combat,world[alpha].combat=alpha,true,true,true
                ambushAt=nil
            elseif defenses==n and not world[id] and (x-point.x)^2+(z-point.z)^2<=57^2 then
                -- Visibility is a modeling assumption. A distant
                -- targetexact attempt can return without a selection.
                spawn(id,"Wolf Den",0,"hostile")
            end
        elseif ridge and kill.countDone<kill.count then
            -- The client exposes a different unit after each kill.
            -- Give no class, name or location information to Python.
            local id="creature"..kill.countDone
            local reveal=x>=32
            if field then
                -- Start with only a family instruction and area marker.
                -- Reveal the first unit on approach. Later units still
                -- need the add-on's actual eligibility and name checks.
                local first=field.creature0
                reveal=kill.countDone>0 or (x-first.x)^2+(z-first.z)^2<=29^2
            end
            if reveal and not world[id] then
                local at=48+12*kill.countDone
                spawn(id,"Ember Crest "..families[kill.countDone+1],at,"hostile")
                if not field then
                    world[id].coordY,world[id].coordZ=8+.13*at,kill.countDone%2==0 and 3 or -3
                end
            end
        elseif barrels and douse.countDone<douse.count then
            local id="barrel"..douse.countDone
            local reveal=mode=="units" and x>=45
            if field then
                local first=field.barrel0
                reveal=not field.missing and (douse.countDone>0 or (x-first.x)^2+(z-first.z)^2<=12^2)
            end
            if reveal and not world[id] then spawn(id,"Water Barrel",55+4*douse.countDone,"friendly") end
        end
        if retained or legions or storm or blackroot then me[resource]=math.min(100,me[resource]+1.1) end
        for _,a in pairs(byCommand) do
            if type(a)=="table" then
                a.target=selected
                if council then
                    -- Model a *withheld* ability, distinct from the
                    -- field fixture that rejects a previously ready shot.
                    local enemy=world.caster
                    a.unusable=unavailable[a.id] or (enemy and ((enemy.coordX-x)*math.cos(heading)
                        +(enemy.coordZ-z)*math.sin(heading)) < .6*taxi.distance(me,enemy))
                end
                a.currentCooldownRemaining=math.max(0,readyAt-now,(cooldowns[a.id] or 0)-now)
            end
        end
        if finishAt and now>=finishAt then
            if not (douse or ridge or dens or council or hunt) and deploy.countDone==0 then
                deploy.countDone,finishAt=1,nil
            elseif field and field.noCredit then
                -- Even a full counter does not justify a receipt.
                deploy.countDone,finishAt=2,nil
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
    local function click(heading)
        assert(hovered and hovered.visible and not complete,"click on missing control")
        local command=assert(hovered.macro)
        if hovered.click then hovered.click() end
        if barrels then
            local id="barrel"..douse.countDone
            local barrel=assert(world[id],"barrel not in the unit list")
            if command=="targetexact Water Barrel" then
                selected=id
            elseif command=="interact" then
                assert(selected==id and taxi.distance(me,barrel)<=3)
                if field and not field.clear(me.coordX,me.coordZ,barrel.coordX,barrel.coordZ) then return end
                douse.countDone,selected,world[id]=douse.countDone+1,nil,nil
                effects[#effects+1]="Used barrel "..douse.countDone
                if douse.countDone==douse.count then finishAt=now+.55 end
            else
                error("unexpected action for water barrels: "..command)
            end
        elseif dens and (command=="targetexact Wolf Den" or command=="target wolf den") then
            assert(not locked and kill.countDone<3)
            local id="den"..kill.countDone
            if world[id] then selected=id end
        elseif village and command:match("^target") then
            local id="village"..(kill.countDone+boss.countDone)
            if storm and not world[id] then
                local expected=kill.countDone<kill.count and patrolName or leaderName
                assert(not locked and (command=="target "..expected:lower() or command=="targetexact "..expected),command)
                return
            end
            local label=assert(world[id]).name
            assert(not locked and (command=="target "..label:lower() or command=="targetexact "..label),command)
            selected=id
        elseif hunt and (command=="target "..huntName:lower() or command=="targetexact "..huntName) then
            assert(not locked and kill.countDone<kill.count)
            local id="winter"..kill.countDone
            if world[id] then selected=id end
        elseif council and command:match("^targetexact ") then
            local id="leader"..kill.countDone
            assert(defenses==1 and not locked and world[id] and command=="targetexact "..world[id].name)
            selected=id
        elseif ridge and command:match("^targetexact ") then
            local id="creature"..kill.countDone
            assert(not locked and world[id] and command=="targetexact "..world[id].name)
            selected=id
        elseif command=="targetexact Sentry" then
            assert(not locked and kill.countDone<2)
            selected=kill.countDone==0 and "first" or "second"
        elseif byCommand[command] then
            local attack=byCommand[command]
            assert(type(attack)=="table","ambiguous ability selected")
            local unit=assert(world[selected])
            local squared=(unit.coordX-me.coordX)^2+(unit.coordY-me.coordY)^2+(unit.coordZ-me.coordZ)^2
            -- Verify the client independently of the spell classifier.
            -- A second pool, an unmodeled focus constraint or a minimum
            -- range is never implicitly satisfied by this harness.
            assert(unit.relation=="hostile" and math.sqrt(squared)<=attack.rangeMax
                and math.sqrt(squared)>=(attack.rangeMin or 0))
            for key,pool in pairs(pools) do assert((me[pool] or 0)>=(attack[key] or 0)) end
            assert(not attack.focusMin and not attack.focusMax and me.health>=35)
            assert(not (attack.passive or attack.continuous or attack.stealthRequired
                or attack.autoattack or attack.positioned))
            assert(not attack.unusable and attack.currentCooldownRemaining==0 and now>=castingUntil)
            -- A ready command is only an attempt. Cover must prevent
            -- damage independently of the navigator's choice of path.
            if field and not field.clear(me.coordX,me.coordZ,unit.coordX,unit.coordZ,true) then return end
            if storm or legions or frostpaw or blackroot then
                -- This client independently withholds damage outside a
                -- modeled 120-degree cone. Use the actual simulated yaw
                -- at release, regardless of the last published grid.
                local dx,dz=unit.coordX-me.coordX,unit.coordZ-me.coordZ
                if dx*math.cos(heading)+dz*math.sin(heading)<.5*math.sqrt(dx*dx+dz*dz) then return end
            end
            if (blackroot or (village and not storm)) and unit.coordX>36.7 then
                -- Intersect the line of fire with the independent
                -- client's cover plane through (35.5,0), ending at Z=2.
                local a=me.coordX-35.5-.55*me.coordZ
                local b=unit.coordX-35.5-.55*unit.coordZ
                if a<=0 and b>0 and me.coordZ-a*(unit.coordZ-me.coordZ)/(b-a)<2 then return end
            end
            me[resource]=me[resource]-(attack[cost] or 0)
            used[#used+1]=attack.name
            if retained then
                castingUntil=now+(attack.castingTime or 0)
                readyAt=now+1.1
                cooldowns[attack.id]=now+(attack.cooldown or 0)
            end
            handlers.damage(nil,{caster=me.id,target=selected,damage=50,abilityNew=attack.id})
            unit.health=unit.health-50
            if unit.health>0 then
                me.health=recovery=="blocked" and 47 or recovery and 30 or 68
                locked,me.combat,unit.combat=true,true,true
            else
                world[selected]=nil
                locked,me.combat,selected=false,false,nil
                if recovery=="blocked" then me.health=100 end
                if village and unit.id=="wildcat" then
                    assert(defenses==0 and kill.countDone==1 and boss.countDone==0)
                    defenses=1
                    return
                end
                if village and unit.name==leaderName then
                    assert(kill.countDone==kill.count and boss.countDone<boss.count and defenses==1)
                    boss.countDone=boss.countDone+1
                    if boss.countDone==boss.count then finishAt=now+.55 end
                    return
                end
                if council and unit.id=="caster" then
                    assert(kill.countDone==0 and defenses==0)
                    defenses=1
                    return
                end
                if dens and unit.name=="Shadetouched Alpha" then
                    assert(kill.countDone==defenses+1)
                    defenses=defenses+1
                    return
                end
                if blackroot then assert(unit.name=="Blackroot Treant") end
                kill.countDone=kill.countDone+1
                if dens then
                    assert(unit.name=="Wolf Den" and kill.countDone==defenses+1)
                    effects[#effects+1]="Destroyed den "..kill.countDone
                    if kill.countDone<kill.count then ambushAt=now+.32 end
                else
                    effects[#effects+1]="Defeated "..unit.name
                    if field and not ridge and kill.countDone==1 then spawn("second","Sentry",35,"hostile") end
                end
                if (ridge or dens or council or hunt) and not village and kill.countDone==kill.count then
                    finishAt=now+.55
                end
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
            local npc=assert(world.captive)
            assert(selected=="captive" and taxi.distance(me,npc)<=3)
            if field and not field.clear(me.coordX,me.coordZ,npc.coordX,npc.coordZ) then return end
            rescue.countDone,selected,world.captive=1,nil,nil
            effects[#effects+1]="Freed captive"
            abilities.beacon={id="beacon",name="Deploy Beacon",description="Deploys a beacon."}
        elseif command=="cast Deploy Beacon" then
            -- Terrain can make the second indexed site nearer. Both sites
            -- stay visible. Accept either order, once per physical site.
            local location
            for _,site in ipairs(deploy.indicator) do
                local squared=(me.coordX-site.x)^2+(me.coordY-site.y)^2+(me.coordZ-site.z)^2
                if squared<=9 then
                    assert(not location and not deployed[site],"ambiguous or repeated beacon")
                    location=site
                end
            end
            assert(not selected and rescue.countDone==1 and not locked and location)
            if field and not field.clear(me.coordX,me.coordZ,location.x,location.z) then return end
            assert(not finishAt,"duplicate quest tool")
            deployed[location]=true
            effects[#effects+1]=location==deploy.indicator[1] and "Placed beacon A" or "Placed beacon B"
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
        if village then
            local hits=2*(kill.count+boss.count)
            assert(defenses==1 and kill.countDone==kill.count and boss.countDone==boss.count)
            assert(entry.hits==hits+2 and entry.objectiveHits==hits and entry.learnedDamage==(hits+2)*50)
        elseif hunt then
            local hits=2*kill.count
            assert(inView and kill.countDone==kill.count and entry.hits==hits)
            assert(entry.objectiveHits==hits and entry.learnedDamage==50*hits)
        elseif council then
            assert(kill.countDone==2 and defenses==1 and entry.hits==6)
            assert(entry.objectiveHits==4 and entry.learnedDamage==300)
        elseif dens then
            assert(kill.countDone==3 and defenses==2 and entry.hits==10)
            assert(entry.objectiveHits==6 and entry.learnedDamage==500)
        elseif ridge then
            assert(kill.countDone==5 and entry.objectiveHits==10 and entry.learnedDamage==500)
        elseif barrels then
            assert(douse.countDone==10 and entry.hits==0)
        else
            assert(kill.countDone==2 and rescue.countDone==1)
            assert(deployed[deploy.indicator[1]] and deployed[deploy.indicator[2]])
            assert(entry.objectiveHits==4 and entry.learnedDamage==200)
        end
        if hovered then hovered.leave() end
        return entry.hits
    end
    return {render=render,point=point,click=click,receipt=receipt,changeActor=changeActor,
        used=used,effects=effects,defenses=function() return defenses end}
end

return samplesForPython,frames,beginEncounter
