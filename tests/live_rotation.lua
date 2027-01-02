-- Offline Lua 5.1 scenarios for the actual secure-bar policy. The wheel
-- harness supplies the loaded taxi namespace. All names, costs and targets
-- below are invented. No game API, input or saved character data is used.
do
    local function skill(id, description, cost)
        return {name="Demo "..id, id=id, description=description, target="npc",
            rangeMax=25, costEnergy=cost}
    end
    local function scene()
        local book={
            bolt=skill("bolt","Deals 210 to 230 damage. Awards 1 Combo Point.",20),
            volley=skill("volley","Deals 2,000 damage over 4s. Awards 1 Combo Point each second.",38),
            finish=skill("finish","Deals additional damage per Combo Point.\n"..
                "1 Point: Lasts 3s, 190 damage\n2 Points: Lasts 6s, 260 damage\n"..
                "4 Points: 450 to 470 damage\n5 Points: 650 damage",14),
            silence=skill("silence","Interrupts the target.",8),
        }
        book.volley.channeled,book.volley.castingTime,book.volley.cooldown=true,4,30
        book.silence.cooldown=10
        return {player={id="me",coordX=0,coordY=0,coordZ=0,zone="z",combo=0,energy=100,
                combat=true,health=100,healthMax=100},abilities=book,objective={description="Kill scouts"},
            quest={id="q",domain="instant"},bound=true,attacker=true,
            target={id="npc",coordX=8,coordY=0,coordZ=0,zone="z",availability="full",
                name="Scout",health=4000,healthMax=4000,combat=true,relation="hostile"}}
    end
    local function expect(s,id)
        s.slots,s.eligible,s.interrupt=taxi.profile(s.abilities)
        local index,why,interrupt=taxi.decide(s)
        local actual=index and s.slots[index].id or (interrupt==6 and s.interrupt.id or nil)
        assert(actual==id, tostring(id).." expected, got "..tostring(actual).." ("..why..")")
    end

    local s=scene()
    -- Strong channels on durable enemies, immediate damage to finish.
    expect(s,"volley")
    s.target.health=210
    expect(s,"bolt")
    s.target.health=211
    expect(s,"volley")
    s.player.combo,s.target.health=2,260
    expect(s,"finish")
    s.target.health=261
    expect(s,"volley")
    s.player.combo,s.target.health=3,240
    expect(s,"volley") -- no third tier in this book
    s.player.combo,s.target.health=4,451
    expect(s,"volley") -- use the lower end of the explicit range
    s.target.health=450
    expect(s,"finish")
    s.player.combo,s.target.health=5,3000
    expect(s,"finish")
    s.player.combo=0
    s.abilities.bolt.description="Deals 300 damage over 10s."
    s.target.health=175
    expect(s,"volley") -- periodic damage cannot finish immediately
    s.abilities.bolt.description="Deals 2,600 damage to the target over 10 seconds."
    expect(s,"volley") -- don't rank ten seconds of ticks as one instant hit
    s.abilities.bolt.description="Deals 2,600 damage over 10s."
    expect(s,"volley")

    -- A partial spender must be an exact, earned tier with the same
    -- readiness evidence as a full finisher. No missing or borrowed costs.
    for key,value in pairs({unusable=true,currentCooldownRemaining=.1,currentCooldownPaused=true,
            outOfRange=true,rangeMax=5,target="other",costCharge=1,ambiguous=true,castingTime=1}) do
        s=scene()
        s.player.combo,s.target.health=2,235
        s.abilities.finish[key]=value
        expect(s,"volley")
    end
    s=scene()
    s.abilities.finish.description=s.abilities.finish.description.."\n2 Points: 800 damage"
    s.player.combo,s.target.health=2,235
    expect(s,"volley")
    assert(not s.eligible.finish)

    -- A full channel would waste three points. On a durable target
    -- use the ready one-point builder first, then decide again from
    -- actual points. Never queue the finisher on a predicted award.
    s=scene()
    s.player.combo=4
    expect(s,"bolt")
    s.player.combo=5
    expect(s,"finish")
    s.player.combo=4
    s.target.health=2860 -- exactly the three tooltip minimums
    expect(s,"volley")
    s.target.health=4000
    s.player.energy=41 -- short of builder + finisher + ready interrupt
    expect(s,"volley")
    s.player.energy=42
    expect(s,"bolt")
    s.enemyCast={remaining=.9,duration=1.6}
    expect(s,"silence")
    s.enemyCast=nil
    s.abilities.finish.costCharge=2
    s.abilities.bolt.costCharge=2
    s.player.charge=3
    expect(s,"volley")
    s.player.charge=4
    expect(s,"bolt")
    for _,item in ipairs({"bolt","finish"}) do
        local a=s.abilities[item]
        a.target="other"
        expect(s,"volley")
        a.target="npc"
        a.currentCooldownRemaining=.2
        expect(s,"volley")
        a.currentCooldownRemaining=nil
    end
    s.abilities.volley.description="Deals 2,000 damage over 4s. May award 1 Combo Point each second."
    expect(s,"volley")
    s=scene()
    s.player.combo=4
    s.abilities.bolt.description="Deals 210 damage. May award 1 Combo Point."
    expect(s,"volley")
    s.abilities.bolt.description="Deals 210 damage. Awards 1 Attack Point."
    expect(s,"volley")
    s=scene()
    s.player.combo=4
    s.abilities.finish.description=s.abilities.finish.description:gsub("Combo Point","Attack Point")
    expect(s,"volley")

    -- A malformed cost must neither look free nor break resource
    -- arithmetic. An independent, affordable attack stays available.
    for _,invalid in ipairs({-1,0/0,math.huge,"14",false}) do
        s=scene()
        s.player.combo=4
        s.abilities.finish.costEnergy=invalid
        expect(s,"volley")
        assert(not s.eligible.finish)
        s.abilities.bolt.costEnergy=invalid
        expect(s,"volley")
        assert(not s.eligible.bolt)
    end
    s=scene()
    s.player.combo=4
    s.player.energy=0/0
    expect(s,nil)

    -- Protect a near-ready interrupt for a real cast. Missing, expired,
    -- long-cooldown and unfunded interrupts do not justify early spending.
    s=scene()
    s.abilities.volley.currentCooldownRemaining=6
    s.player.combo,s.player.energy=2,23
    expect(s,"bolt")
    s.player.health=67
    expect(s,"bolt")
    s.enemyCast={remaining=1.5,duration=2}
    s.abilities.silence.currentCooldownRemaining=.7
    expect(s,"finish")
    s.abilities.silence.currentCooldownRemaining=.1
    expect(s,"finish") -- instant and both costs are funded
    s.abilities.silence.currentCooldownRemaining=.7
    s.abilities.volley.currentCooldownRemaining=nil
    s.player.energy=90
    expect(s,"bolt") -- don't start a channel across the reaction window
    s.player.energy=23
    s.abilities.volley.currentCooldownRemaining=6
    s.abilities.silence.currentCooldownRemaining=9
    expect(s,"bolt")
    s.abilities.silence.currentCooldownRemaining=1.2
    expect(s,"bolt") -- too little reaction time after the cooldown
    s.abilities.silence.currentCooldownRemaining=.3
    s.abilities.silence.currentCooldownPaused=true
    expect(s,"bolt")
    s.abilities.silence.currentCooldownPaused=nil
    s.abilities.silence.currentCooldownRemaining=nil
    s.abilities.silence.target="wrong"
    expect(s,"bolt")
    s.abilities.silence.target="npc"
    s.player.combo=0
    s.abilities.silence.currentCooldownRemaining=.7
    expect(s,nil) -- committing the sole attack now would strand the interrupt
    s.abilities.silence.currentCooldownRemaining=nil
    s.enemyCast=nil
    expect(s,"bolt") -- sole usable attack
    s.enemyCast={remaining=.8,duration=1.5}
    expect(s,"silence")
    s.enemyCast.uninterruptible=true
    expect(s,"bolt")

    -- Below the existing sustain threshold, keep a ready interrupt
    -- usable near the end of a fight. A routine long fight, an unusable
    -- interrupt or a shot consuming its reserve keeps normal throughput.
    s=scene()
    s.player.health=54
    s.target.health=2001
    expect(s,"volley")
    s.target.health=2000
    expect(s,"bolt")
    s.abilities.silence.currentCooldownRemaining=6
    expect(s,"volley")
    s.abilities.silence.currentCooldownRemaining=nil
    s.player.health=55
    expect(s,"volley")
    s.player.health,s.player.energy=54,40
    s.abilities.bolt.costEnergy=33
    expect(s,"volley")
    s.abilities.bolt.costEnergy=32
    expect(s,"bolt")
    s.enemyCast={remaining=.9,duration=1.6}
    expect(s,"silence")

    -- Prefer an explicit single-target drain under pressure. Never bind
    -- life trades, infer healing from a name or preempt emergency holds.
    s=scene()
    s.abilities.drain=skill("drain","Deals 160 damage. Heals the caster for 130 health.",16)
    s.player.health=51
    expect(s,"drain")
    s.player.health=70
    expect(s,"volley")
    s.player.health=48
    s.enemyCast={remaining=.8,duration=2}
    expect(s,"silence")
    s.enemyCast=nil
    s.abilities.drain.unusable=true
    expect(s,"bolt")
    s.player.health=54
    expect(s,"volley") -- a stronger channel stays available above half health
    s.player.health=48
    s.abilities.bolt.unusable=true
    expect(s,"volley")
    s.abilities.drain.unusable=nil
    s.player.health=34
    expect(s,nil)
    s.player.health=46
    s.abilities.drain.description="Deals 160 damage. Costs 35 health. Heals the caster for 130 health."
    expect(s,"volley")
    assert(not s.eligible.drain)
    print("Adaptive finishers, interrupt reserve, self-sustain and reaction windows passed")
end

do
    -- A fresh namespace keeps these synthetic attribution samples separate
    -- from the UI harness. No game clock or player identity is read.
    local meter={}
    for _,name in ipairs({"objectives","tasks","mapdata","map","model"}) do
        assert(loadfile("rift_taxi/addon/RiftTaxi/"..name..".lua"))({},meter)
    end
    local actor=player("solo")
    local function watch(at,id)
        local state=sample(at,actor,{quest(id or "road",0,9)})
        state.target={id="npc",name="Scout",health=3000,availability="full",
            zone=actor.zone,relation="hostile"}
        return meter.observe(state).contribution
    end
    local function hit(at,amount,caster,recipient)
        return meter.hit({caster=caster or actor.id,target=recipient or "npc",damage=amount},actor,at)
    end
    local c=watch(10)
    assert(meter.dps(c,10)==0 and hit(10,100) and hit(10,200))
    assert(not hit(10,500,"ally") and not hit(10,500,nil,"other"))
    assert(not hit(10,-10) and not hit(12,500) and not hit(0/0,500))
    assert(c.hits==2 and c.damage==300 and meter.dps(c,10)==60)
    for time=11,14 do assert(watch(time)==c) end
    assert(hit(14.2,105) and meter.dps(c,14.99)==81)
    assert(meter.dps(c,15)==21 and meter.dps(c,19.2)==0)
    assert(watch(15,"next")~=c and meter.dps(meter.current.contribution,15)==0)
    assert(hit(15,20))
    actor=player("another")
    c=watch(15.1,"next")
    assert(meter.dps(c,15.1)==0 and c.hits==0)
    -- On an implausibly dense burst suppress the incomplete rate.
    -- The ordinary totals remain exact and expiry restores the display.
    for n=1,300 do assert(hit(15.1+n/1000,10)) end
    assert(c.hits==300 and c.damage==3000 and not meter.dps(c,15.5))
    assert(meter.dps(c,21)==0)
    print("Rolling personal DPS attribution and expiry passed")
end

do
    -- Some bulk book entries lack descriptions. A fresh singular lookup
    -- must describe the same exact ability, including resource costs.
    local prior,oldApi=taxi.current,Inspect.Ability.New
    local base={idNew="E",id="legacy",name="Learned bolt",costEnergy=15,rangeMax=12,target="mob"}
    local one={idNew="E",id="legacy",name="Learned bolt",costEnergy=15,rangeMax=12,target="mob",
        description="Deals 325 damage."}
    local probes=0
    Inspect.Ability.New={List=function() return {E=true} end,Detail=function(id)
        if type(id)=="table" then return {E=base} end
        assert(id=="E")
        probes=probes+1
        return one
    end}
    local function read(at)
        taxi.current=assert(taxi.sample(at))
        return taxi.current.abilities.E
    end
    local a=read(501)
    assert(a.description==one.description and a.target==base.target and a.legacyId=="legacy")
    one.description=nil
    assert(not read(501.1).description and not read(501.2).description and probes==2)
    one.description="Deals 180 damage."
    assert(read(505).description==one.description and probes==3)
    for key,value in pairs({idNew="elsewhere",id="wrong",name="Another",passive=true,costMana=99,
            costEnergy=2,rangeMax=30,stealthRequired=true,channeled=true,positioned=true}) do
        local old=one[key]
        one[key]=value
        assert(not read(510+probes*5).description,key)
        one[key]=old
    end
    one.unusable=true
    assert(read(700).unusable)
    one.unusable,one.target=nil,"wrong"
    assert(read(704).unusable)
    one.target,one.currentCooldownRemaining="mob",1.5
    assert(read(708).currentCooldownRemaining==1.5)
    base.description="Deals 70 damage."
    local count=probes
    assert(read(709).description==base.description and probes==count)
    Inspect.Ability.New,taxi.current=oldApi,prior
    print("Bounded fallback for missing learned tooltips passed")
end
