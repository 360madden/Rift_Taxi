-- Sparse, local IA experience observations. No scan, targeting, UI, chat
-- or input. A bar change, a listed reward and personal quest credit are
-- different facts. Never infer a payout from their proximity or equality.
local _,taxi=...
local active,pending,listening
local limit=2147483647
local function whole(n)
    return type(n)=="number" and n>=0 and n<=limit and n%1==0
end
local function bar(t,raw)
    if type(raw)=="table" and whole(raw.accumulated) and whole(raw.needed)
        and raw.needed>0 and raw.accumulated<=raw.needed then
        -- Never carry rested, guild or attunement XP into the bar. Level
        -- from Unit.Detail may be a mentor level during an adventure.
        return {at=t,accumulated=raw.accumulated,needed=raw.needed}
    end
end
local function inspect(t)
    if type(Inspect.Experience)~="function" then return end
    local ok,raw=pcall(Inspect.Experience)
    if ok then return bar(t,raw) end
end

-- Called only at the character save boundary. Do not repurpose the
-- current combat sample or a restored bar as one end of a new window.
-- Recheck the player on both sides of the optional experience read.
function taxi.saveXP(book)
    local s=taxi.current
    if not s or s.quest or s.ambiguous or s.player~=book.player or s.at~=book.at
        or s.log~=book.completions or not whole(s.player.level) or s.player.level<1 then return end
    for _,q in pairs(s.quests) do
        if q.domain=="instant" then return end
    end
    local now=Inspect.Time.Frame()
    if not (now>=s.at and now-s.at<=.35) then return end
    local function matches()
        local u=taxi.player(true)
        return taxi.sameOwner(s.player,u) and u.level==s.player.level and not u.mentoring
    end
    if not matches() then return end
    local p=inspect(now)
    if not p then return end
    local stamp=Inspect.Time.Server()
    if type(stamp)~="number" or not (stamp>=1 and stamp<253402300800) or not matches() then return end
    p.level,p.serverTime,p.unmentored=s.player.level,math.floor(stamp),true
    return p
end

-- Historical copies have no callbacks, links or identity in live state.
-- Only copy the documented fields, with times tied to the event containing
-- them. Restoring a save cannot schedule a delayed reading.
function taxi.copyXP(x,start,stop)
    if type(x)~="table" or (x.follow~=nil and not x.finish) then return end
    local out={}
    for _,k in ipairs({"first","prior","finish","follow"}) do
        local p=x[k]
        if p~=nil then
            local at=type(p)=="table" and p.at
            if type(at)~="number" or not (
                (k=="first" and at==start) or (k=="finish" and at==stop)
                or (k=="prior" and at>=start and at<=stop)
                or (k=="follow" and at>=stop+1.499 and at<=stop+2.501)) then return end
            out[k]=bar(at,p)
            if not out[k] then return end
        end
    end
    for _,k in ipairs({"listed","pulses"}) do
        if x[k]~=nil and not whole(x[k]) then return end
        out[k]=x[k]
    end
    for _,k in ipairs({"reset","lateReset","overlap"}) do
        if x[k]~=nil then
            if x[k]~=true or (k~="reset" and not out.follow) then return end
            out[k]=true
        end
    end
    if next(out) then return out end
end

-- The optional event is a change hint. No API calls, allocation, combat
-- work or event queue here. A decrease can indicate a rollover even when
-- the next coalesced bar reading is already greater than the previous one.
local function track(state,value,cap)
    if not whole(value) then return end
    if (state.last and value<state.last) or (cap and state.cap and cap~=state.cap) then
        state.reset=true
    end
    state.last=value
    if cap then state.cap=cap end
end
local function pulse(_,value)
    if not active and not pending then return end
    if active then
        active.dirty=true
        if active.x.pulses<limit then active.x.pulses=active.x.pulses+1 end
        track(active,value)
    end
    if pending then track(pending,value) end
end
function taxi.xpListen()
    local evt=Event.Experience and Event.Experience.Accumulated
    if evt and not listening then
        listening=pcall(Command.Event.Attach,evt,pulse,"RiftTaxi IA experience change")
    end
end

-- The model replaces contribution on a fresh quest, a zone change, a
-- gap or a change of character. Never import a bar from the last instance.
-- Optional API reads happen only at a boundary or after a pulse, at most
-- once per normal display sample. Continuous changes cost at most one
-- extra read per second. A missed read creates no catch-up work.
function taxi.xpFrame(s)
    if not s or s.ambiguous then active,pending=nil,nil return end
    if not s.quest then active=nil end
    if not s.quest and not pending then return end
    local t=s.at
    local follow
    if pending then
        local age=t-pending.at
        if not taxi.sameOwner(pending.owner,s.player) or t<pending.tick
            or t-pending.tick>1 or age>2.5 then
            pending=nil
        else
            pending.tick=t
            if s.quest then pending.overlap=true end
            if age>=1.5 then follow,pending=pending,nil end
        end
    end
    local key
    if s.quest then
        if not active or active.contribution~=s.contribution then
            active={contribution=s.contribution,x={},read=t}
            if listening then active.x.pulses=0 end
            -- The first saved frame can arrive after the IA began. Keep
            -- the narrower interval without manufacturing a baseline.
            local start=s.contribution.started
            key=(start and start~=t) and "prior" or "first"
        elseif active.dirty and t-active.read>=1 then
            key="prior"
        end
        local listed=s.quest.rewardExperience
        if whole(listed) then active.x.listed=listed end
    end
    if not key and not follow then return end
    local p=inspect(t)
    if key then
        active.read,active.dirty=t,nil
        if p then
            active.x[key]=p
            track(active,p.accumulated,p.needed)
        end
    end
    if follow and p then
        -- Do not alias two completion histories when calls coincide.
        follow.x.follow=bar(t,p)
        track(follow,p.accumulated,p.needed)
        follow.x.overlap,follow.x.lateReset=follow.overlap,follow.reset
    end
end

-- Only called after taxi.finish accepted an actual Event.Quest.Complete.
-- One independent event read, then at most one later reading on the same
-- identity and floor's zone. A second finish supersedes an unsettled tail.
function taxi.xpFinish(s,entry)
    local state=active
    active,pending=nil,nil
    if not state or state.contribution~=s.contribution then return end
    local x=state.x
    local p=inspect(entry.at)
    if p then
        x.finish=p
        track(state,p.accumulated,p.needed)
    end
    x.reset=state.reset
    if not next(x) then return end
    entry.experience=x
    if p then
        local u=s.player
        pending={at=entry.at,tick=entry.at,x=x,last=p.accumulated,cap=p.needed,
            owner={id=u.id,name=u.name,calling=u.calling,shard=u.shard,zone=u.zone}}
    end
end
