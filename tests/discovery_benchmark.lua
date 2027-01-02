-- Fast contract for the synthetic timing harness. Use the installed Lua
-- implementation and no real game or timer. CI asserts semantic invariants
-- and API row limits only. CPU thresholds depend on the measuring host.
local exercise=...
assert(type(exercise)=="function","missing synthetic study")
for _,mode in ipairs({0,8,16,24}) do
    for _,case in ipairs({"sparse","burst","missed","combat","loading","none","far"}) do
        local setup,tick,results=exercise(case,mode,.5)
        for frame=0,36*60-1 do
            setup(frame)
            tick()
        end
        local r=results()
        assert(r.falseMatches==0 and r.unsafeReads==0,case)
        assert(r.rows>0 and r.batches>0 and r.lists>0)
        if mode~=0 then
            assert(r.peakBatch<=mode and r.rows<=36*48)
            assert(r.peakQueue<=384)
            assert(r.observerSamples>0 and r.observerEndpoints>=1 and r.observerEndpoints<=32,
                "the synthetic workload must exercise bounded location capture")
        end
        if case=="none" or case=="far" then
            assert(not r.first)
            if case=="far" and mode~=0 then
                assert(r.distant)
                if mode==8 then assert(r.pairs>=1 and r.repeatDelay<.35) end
                if mode==24 then assert(r.pairs==0) end
            end
        else
            assert(r.first and r.first>=r.arrival,case)
            if case=="missed" and mode~=0 then assert(r.first-r.arrival<4) end
        end
    end
end
-- A separate 96-row sensitivity test quantifies the sweep-time tradeoff.
-- No live command can request this budget. Keep each batch at eight.
do
    local setup,tick,results=exercise("crowd",8,.5,96)
    for frame=0,21*60-1 do setup(frame) tick() end
    local r=results()
    assert(r.first and r.first<=20 and r.observed==1920 and r.peakBatch==8)
end

-- Include the real add-on model at 5 Hz alongside the 60 Hz observer.
-- Terrain, history and player movement must not increase scan work.
for _,case in ipairs({"sparse","crowd","missed","loading","none","far","hunt"}) do
    local function trial(options)
        local setup,tick,results=exercise(case,8,.5,48,options)
        for frame=0,12*60-1 do setup(frame) tick() end
        return results()
    end
    local old=trial()
    local mapped=trial({areas=8,sites=8,moving=true})
    assert(mapped.mapSamples==(case=="loading" and 35 or 60),"model not measured")
    assert(mapped.historySamples==mapped.mapSamples and mapped.peakBatch<=8)
    for _,field in ipairs({"rows","batches","lookups","lists","first","distant","unsafeReads",
            "falseMatches","oldest","overflows","pairs","errors"}) do
        assert(old[field]==mapped[field],case.."/"..field)
    end
end

-- The panel passes a start clock even when List takes less than a
-- single clock tick. Compare both modes on exactly the same roster.
do
    local function trial(timed)
        local setup,tick,finish=exercise("sparse",8,.25,48,{areas=2,sites=8,moving=true,clocked=timed})
        setup(0)
        local _,_,rows=tick()
        local start=finish()
        assert(start.lists==1 and rows==(timed and 0 or 8),"wrong first frame for timed survey")
        for i=1,179 do setup(i) tick() end
        return finish()
    end
    local basic,clocked=trial(false),trial(true)
    assert(basic.deferred==nil and clocked.deferred==1)
    assert(clocked.first-basic.first>0 and clocked.first-basic.first<=1/60+1e-8)
    for _,key in ipairs({"rows","batches","lists","pairs","observed","mapSamples","historySamples"}) do
        assert(clocked[key]==basic[key],"clocked regression in "..key)
    end
end

-- Visible, unlinked hunts follow findNearby at 5 Hz. This is a different
-- workload from both the hidden survey and the linked controller.
for _,case in ipairs({"far","hunt","none","loading","combat"}) do
    local setup,tick,results=exercise(case,"panel",.5,48,{areas=2,sites=8,moving=true})
    for frame=0,18*60-1 do setup(frame) tick() end
    local r=results()
    assert(r.modelSamples==(case=="loading" and 65 or 90) and r.mapSamples==r.modelSamples)
    assert(r.errors==0 and r.falseMatches==0 and r.unsafeReads==0)
    if case=="far" then
        assert(r.hints>0 and not r.first and r.rechecks==0)
    elseif case=="none" then assert(r.hints==0 and not r.first)
    else assert(r.hints==0 and r.first) end
end
