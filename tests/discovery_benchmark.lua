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
