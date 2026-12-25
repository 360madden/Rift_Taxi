-- A complete invented IA run through real add-on controls. This chunk
-- follows live_addon.lua and live_tasks.lua in the installed-wheel test.
-- Public client doubles own the instructions, identity, inventory and
-- effects. Python receives only colors and can only hover/click buttons.
-- No fixture calls Taxi's parser or marks its decisions as successful.
local function beginSupplies(name,calling,spell,reach,pool,mode)
    local me=player("actor-"..name)
    me.name,me.calling,me.availability,me.role=name,calling,"full",1
    me.coordX,me.coordY,me.coordZ,me.health,me.energy=0,8,0,100,nil
    me[pool]=100
    local attack={id="spell",name=spell,rangeMax=reach,description="Deals 50 damage."}
    attack["cost"..pool:sub(1,1):upper()..pool:sub(2)]=5
    local book={spell=attack}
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
    if mode=="props" then
        route[1][1]="Bring 2 Sealed Crates to Quartermaster Tia"
        route[10][1]="Destroy the Iron Gate using a Powder Keg"
    end
    local world,bag,effects={},{},{}
    local active,complete,goal,step,selected,hovered,pending,readyAt,unitNow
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
            goal={description=row[1],countDone=0,count=row[4]=="drop" and 2 or 1}
            quest.objective={[step]=goal}
        end
        local attackable=row[4]=="attack" or row[4]=="drop"
        unitNow=unit("u"..step,row[2],row[3],attackable and "hostile" or "friendly")
        if mode=="props" then
            if row[4]=="pickup" or step==8 or step==9 then
                unitNow.health,unitNow.healthMax,unitNow.relation=nil,nil,nil
                goal.indicator={{x=row[3],y=8,z=0,radius=1}}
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
        if row[4]=="grant" then book.keg,readyAt=keg,now+2.6 end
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
    Inspect.Unit.Castbar=function() end
    Inspect.Shard=function() return {name=me.shard} end
    Inspect.Ability.New.List=function() return keys(book) end
    Inspect.Ability.New.Detail=function(arg) return details(book,arg) end
    Inspect.Quest.List=function() return active and {[quest.id]=true} or {} end
    Inspect.Quest.Detail=function(id) if active and id==quest.id then return quest end end
    Utility={Item={Slot={Quest=function() return "quest" end}}}
    Inspect.Item={List=function(spec)
        assert(spec=="quest")
        if mode=="no-bag" then return nil end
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
            if verb=="pickup" then store("Sealed Crate")
            elseif verb=="drop" then
                if mode~="group-only" then store("Wolf Pelt") end
                goal.countDone=goal.countDone+1
            elseif verb=="deliver" then bag={} end
            advance()
        end
        attack.target,keg.target=selected,selected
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
        local distance=math.abs(me.coordX-unitNow.coordX)
        if command=="cast "..spell then
            assert((verb=="attack" or verb=="drop") and distance<=reach and unitNow.health>0)
            handlers.damage(nil,{caster=me.id,target=selected,damage=50,abilityNew=attack.id})
            unitNow.health=unitNow.health-50
            locked=unitNow.health>0
            unitNow.combat,me.combat=locked,locked
            if locked then return end
            if verb=="drop" then
                unitNow.loot=mode=="no-rights" and "stranger" or me.id
                if mode=="clear-target" then selected=nil end
                return
            end
        else
            assert(not locked and distance<=3 and verb~="attack")
            if verb=="grant" then
                assert(command=="cast Powder Keg" and keg.target==selected and now>=readyAt)
            else
                assert(command=="interact",command)
                if verb=="drop" then assert(unitNow.health==0 and unitNow.loot==me.id) end
                if verb=="deliver" then
                    local expected=step==3 and "Sealed Crate" or "Wolf Pelt"
                    local n=0
                    for _,row in pairs(bag) do if row.name==expected then n=n+row.stack end end
                    assert(n==2)
                end
            end
        end
        effects[step]=verb
        pending=now+(verb=="pickup" and 1.55 or .63)
    end
    local function receipt()
        assert(complete and not active and #effects==#route)
        local entry=assert(taxi.current.log[#taxi.current.log])
        assert(entry.source=="Event.Quest.Complete" and entry.id==quest.id)
        assert(entry.objectiveHits==8 and entry.learnedDamage==400)
        if hovered then hovered.leave() end
        return table.concat(effects,",")
    end
    return {render=render,point=point,click=click,receipt=receipt,effects=effects}
end
