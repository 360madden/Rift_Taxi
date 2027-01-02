-- Entry point inside RIFT. Report the player's actual state, fail visibly on
-- partial frames, and save only this add-on's character-local observations.
-- SavedVariables are historical evidence after a UI reload, never live input.
-- /rifttaxi commands only inspect observations and choose a local display.
-- The ten secure controls and the optical link keep their separate geometry.
local addon, taxi = ...
local version = addon.toc and addon.toc.Version or ""
local context = UI.CreateContext("RiftTaxi")
local card = UI.CreateFrame("Frame", "RiftTaxiLive", context)
card:SetPoint("TOPLEFT", UIParent, "TOPLEFT", taxi.left, taxi.top)
card:SetWidth(522)
card:SetHeight(128)
card:SetBackgroundColor(.046, .075, .112, .96)
-- RIFT's click-to-move can receive a click through plain text. Consume
-- clicks on the card even when no selection controls are visible.
card:SetMouseMasking("full")
card:EventAttach(Event.UI.Input.Mouse.Left.Click, function() end, "RiftTaxi card")

local lines = {}
local function line(n, r, g, b)
    local f = UI.CreateFrame("Text", "RiftTaxiLine"..n, card)
    f:SetPoint("TOPLEFT", card, "TOPLEFT", 12, 6+19*(n-1))
    f:SetFontSize(n == 1 and 15 or 14)
    f:SetFontColor(r,g,b)
    f:SetWidth(500)
    f:SetHeight(19)
    f:SetWordwrap(false)
    f:SetMouseMasking("limited")
    lines[n] = f
end
line(1, .54, .81, 1)
line(2, .76, .83, .92)
line(3, .97, .98, 1)
line(4, 1, .82, .42)
line(5, .74, .81, .89)
line(6, .42, .91, .73)

-- Reserve a separate column for distance. Even a translated title
-- should leave the marker visible. Coordinates remain in /rifttaxi status.
local distance = UI.CreateFrame("Text", "RiftTaxiDistance", card)
distance:SetPoint("TOPLEFT", card, "TOPLEFT", 402, 44)
distance:SetWidth(110)
distance:SetHeight(19)
distance:SetFontSize(14)
distance:SetFontColor(.54,.81,1)
distance:SetWordwrap(false)
distance:SetMouseMasking("limited")
distance:SetVisible(false)

local function plain(value)
    return (tostring(value or ""):gsub("%c"," "))
end

-- Lua 5.1 string lengths are bytes. Cut only before an entire UTF-8
-- sequence. Use a conservative budget for wide glyphs and retain full
-- values in the model, slash output, secure bindings and status grid.
local function fit(value, budget)
    local text=plain(value)
    if #text*1.5<=budget then return text end
    local used,cut=0,0
    for offset,glyph in text:gmatch("()([%z\1-\127\194-\244][\128-\191]*)") do
        local units=(#glyph>1 and 2) or (glyph:find("[WM@]") and 1.5) or 1
        used=used+units
        if used<=budget-3 then cut=offset+#glyph-1 end
        if used>budget then return text:sub(1,cut).."..." end
    end
    return text
end

local function fresh()
    local s=taxi.current
    if not s then return end
    local age=Inspect.Time.Frame()-s.at
    if not (age>=0 and age<=.5) then return end
    local current=taxi.player()
    if taxi.sameOwner(s.player,current) and current.role==s.player.role then return s,current end
end

local function chooseQuest(auto)
    local s,current=fresh()
    if not s or not card:GetVisible() or not s.options or #s.options==0 or s.player.combat
        or current.combat or Inspect.System.Secure()~=false then return end
    if auto then
        s.choice,s.watched=nil,nil
        return "Automatic quest selection"
    end
    local selected=s.choice or (s.personal and s.personal.id)
    local nextIndex=1
    for i,q in ipairs(s.options) do
        if q.id==selected then nextIndex=i%#s.options+1 break end
    end
    local quest=s.options[nextIndex]
    s.choice=quest.id
    return "Following   "..plain(quest.name)
end

-- These are local display preferences. Neither control writes to RIFT's
-- quest tracker or issues any ability, movement or interaction commands.
local function selector(name,caption,x,width,auto)
    local box=UI.CreateFrame("Frame","RiftTaxi"..name,card)
    box:SetPoint("TOPLEFT",card,"TOPLEFT",x,3)
    box:SetLayer(2)
    box:SetWidth(width)
    box:SetHeight(22)
    box:SetBackgroundColor(.13,.24,.34,.98)
    box:SetMouseMasking("full")
    box:SetVisible(false)
    local text=UI.CreateFrame("Text","RiftTaxi"..name.."Label",box)
    text:SetFontSize(13)
    text:SetFontColor(.92,1,.98)
    text:SetText(caption)
    text:SetPoint("CENTER",box,"CENTER",0,0)
    text:SetMouseMasking("limited")
    box:EventAttach(Event.UI.Input.Mouse.Left.Click,function()
        chooseQuest(auto)
    end,"RiftTaxi "..name)
    return box
end
local nextQuest=selector("NextQuest","Next quest",373,87,false)
local autoQuest=selector("Auto","Auto",464,52,true)
local function showSelectors(show)
    lines[1]:SetWidth(show and 355 or 500)
    nextQuest:SetVisible(show)
    autoQuest:SetVisible(show)
end

local saved, last, seq, prior = false, -1, 0, nil
local details, pendingBlock, quietColor
taxi.installLink(card)
local function waiting(msg)
    details,pendingBlock=nil,nil
    distance:SetVisible(false)
    taxi.showLink(nil)
    taxi.syncTarget(nil,false)
    taxi.syncUtilities(nil,false)
    taxi.invalidate()
    taxi.xpFrame(nil)
    showSelectors(false)
    lines[1]:SetText("RIFT TAXI    |    Waiting")
    lines[2]:SetText(fit(msg,57))
    for i=3,6 do lines[i]:SetText("") end
    taxi.sync(nil, false)
end
waiting("Reading character")

-- This is a local reminder, never an AFK verdict or a credit signal.
-- Track three DPS windows (15 s) within one continuous IA observation.
-- A metre from the anchor absorbs jitter while still catching slow walks.
-- Damage can be meaningful for an entire stationary defense. Conversely
-- a party counter, combat flag or banner says nothing about local input.
-- Contribution is in memory only and is replaced on transfer or a gap.
local function quietIA(s,shown)
    local c,p=s.contribution,s.player
    if not c or not s.quest then return end
    if not shown or not s.objective or s.departure or p.afk or p.pvp or not (p.health and p.health>0)
        or not (p.coordX and p.coordY and p.coordZ) then
        c.activeAt=nil
        return
    end
    local target=s.target and s.target.id
    if not c.activeAt or s.casting or c.activeRole~=p.role or c.activeTarget~=target
        or (c.lastAt and c.lastAt>=c.activeAt)
        or (p.coordX-c.activeX)^2+(p.coordY-c.activeY)^2+(p.coordZ-c.activeZ)^2>=1 then
        c.activeAt,c.activeRole,c.activeTarget=s.at,p.role,target
        c.activeX,c.activeY,c.activeZ=p.coordX,p.coordY,p.coordZ
        return
    end
    if s.at-c.activeAt>=15 then return math.floor(s.at-c.activeAt) end
end

local function draw(s,shown)
    local p, q, o = s.player, s.quest or s.personal, s.objective
    local selectable=s.options~=nil and #s.options>0 and not p.combat and Inspect.System.Secure()==false
    showSelectors(selectable)
    local identity="RIFT TAXI  "..version.."   /   "..p.name.."@"..p.shard
    local profile=p.calling.." "..tostring(p.level or "?").."   /   "..s.learned.." learned   /   "
        ..#s.quests.." quests   /   "..(p.locationName or p.zone)
    lines[1]:SetText(fit(identity,selectable and 40 or 55))
    lines[2]:SetText(fit(profile,60))
    local m = taxi.activeMarker(s)
    local title = s.ambiguous and "Multiple Instant Adventures"
        or (q and (s.personal and "Quest   /   " or "IA   /   ")..q.name or "No active Instant Adventure")
    local mark=m and string.format("   /   Marker  %.0f, %.0f   (%.0f away)",m.x,m.z,m.distance) or ""
    local map=s.map and m==s.map.marker and s.map
    local area,advice,observedArea
    if map then
        area=map.choice.."/"..map.count
        mark=string.format("   /   Area %s   center %.0f, %.0f   radius %.0f m   edge %.0f m   ground %s",
            area,m.x,m.z,m.radius,map.edge,map.ground)
        if s.mapSight then
            local v=s.mapSight
            observedArea=v.area.."/"..map.count
            advice=string.format("Seen %.0f m   /   %s",v.distance,v.name)
            mark=mark..string.format("   /   Seen in area %s at %.0f, %.0f",observedArea,v.x,v.z)
        elseif map.ground=="high" or map.ground=="low" then
            advice="Check elevation at the near edge"
        elseif map.lead then
            advice=string.format("Historical %s   /   %.0f, %.0f",map.lead.source,map.lead.x,map.lead.z)
        elseif map.historyRise then advice=taxi.floorAdvice(map.historyRise)
        elseif map.reference then advice="Historical reports in this area" end
        if advice then mark=mark.."   /   "..advice end
    end
    lines[3]:SetWidth(m and 380 or 500)
    lines[3]:SetText(fit(title,m and 44 or 60))
    distance:SetVisible(m~=nil)
    if map then
        distance:SetText(map.inside and "Inside "..area or string.format("%d m to edge",math.ceil(map.edge)))
    elseif m then distance:SetText(string.format("%.0f away",m.distance)) end
    -- Keep confirmed numerical progress at the front of the objective,
    -- even if the journal repeats it at the end of a long description.
    local goal=o and (o.description or "See quest tracker")
        or (s.personal and q.complete and "Objectives complete")
        or (q and "Waiting for quest confirmation" or "IA group completions   "..s.finished)
    if o and type(o.count)=="number" and type(o.countDone)=="number"
        and o.count>0 and o.count%1==0 and o.countDone>=0 and o.countDone%1==0
        and o.countDone<=o.count then
        local count=o.countDone.."/"..o.count
        local label,done,total=goal:match("^(.-)%s+(%d+)%s*/%s*(%d+)%s*$")
        if tonumber(done)==o.countDone and tonumber(total)==o.count then goal=label end
        local a,b=goal:match("^%s*(%d+)%s*/%s*(%d+)")
        if tonumber(a)~=o.countDone or tonumber(b)~=o.count then goal=count.."   "..goal end
    end
    lines[4]:SetText(fit(goal,60))
    local combat = p.combat and "Combat" or "Ready"
    local c = s.contribution
    local previous = s.log[#s.log]
    local rate=c and taxi.dps(c,s.at)
    local stats = c and ((rate and string.format("%.0f",rate) or "--").." DPS (5s)  "
        ..c.hits.." hits ("..c.objectiveHits.." obj)  "..c.damage.." dmg") or
        (previous and ((previous.historical and "Previous  " or "Group  ")..previous.name)
        or (s.slots[1] and "Primary  "..s.slots[1].name or "No matching single-target attack"))
    local live="Live "..seq.."  "..combat.."  "..stats
    local quiet=quietIA(s,shown)
    if quiet then live="Check activity   /   "..quiet.." s without movement, cast or tracked hit" end
    if quietColor~=(quiet~=nil) then
        quietColor=quiet~=nil
        if quietColor then lines[5]:SetFontColor(1,.66,.35)
        else lines[5]:SetFontColor(.74,.81,.89) end
    end
    lines[5]:SetText(fit(live,60))
    local index, hint, utility = taxi.decide(s)
    local hold = taxi.hold(s)
    local urgent=false
    -- The status grid only reports whether a button is ready. Preserve
    -- the first sustained refusal on this target's existing IA journal
    -- row so a post-run review need not infer it from a zero button.
    local row=s.quest and s.changes and s.changes[#s.changes]
    if row and row.reason=="attacker" and row.kind=="observed" and row.id==s.quest.id
        and s.target and not index and not utility and not hold and not s.recoverReady and s.bound then
        if not pendingBlock or pendingBlock.row~=row or pendingBlock.target~=s.target.id
            or s.at-pendingBlock.last>.5 then
            pendingBlock={row=row,target=s.target.id,since=s.at}
        end
        pendingBlock.last=s.at
        if s.at-pendingBlock.since>=2 then
            row.attackBlock=row.attackBlock or hint
            urgent=true
            hint="Under attack   /   "..hint
        end
    else
        pendingBlock=nil
    end
    if s.recoverReady then
        hint="Recover    /    "..s.heal.name
    elseif hold then
        hint = hold
    elseif s.ambiguous then
        hint = "Waiting for a single active adventure"
    elseif not q and p.combat and previous and not previous.historical and s.at-previous.at<=90 then
        urgent=true
        hint="Still in combat after IA - take control"
    elseif not q then
        hint = previous and ("Group event   /   "..(previous.objectiveHits or "?").." objective hits   /   Credit unknown") or
            "Join an Instant Adventure or choose a watched quest."
    elseif s.personal and q.complete then
        hint = "Ready to turn in    /    Visit the quest giver"
    elseif not o then
        hint = "Waiting for quest confirmation"
    elseif s.departure then
        hint="At departure   /   Check the IA travel prompt"
    elseif s.toolReady then
        hint="Quest    /    "..s.tool.name
    elseif s.grantReady then
        hint="Quest    /    "..s.task.grant.name
    elseif taxi.selectedRole(s) then
        hint="Possible match   /   Check tooltip for "..s.target.name
    elseif s.task and not taxi.targetReason(s,s.target) then
        local messages={unverified_bag="Waiting for quest bag details",
            need_tool="Missing matching targeted quest ability",need_items="Missing required quest items",
            drop="Hunt",collect="Collect",container="Open",deliver="Deliver to",operate="Operate",use="Use tool on"}
        local action=s.interaction=="loot" and "Loot" or s.task.supply and "Find" or messages[s.task.mode]
        local noun=taxi.taskSubject(s.task)
        hint=action..(noun and "    /    "..noun or "")
    elseif s.tool and not m and not taxi.targetReason(s,s.target) then
        hint="Waiting for quest progress or an eligible placement site"
    elseif s.nearby and s.nearby.escort then
        hint=string.format("Stay with %s    /    %.0f away",s.nearby.name,s.nearby.distance)
    elseif not taxi.killSubject(o) and not taxi.targetReason(s,s.target) then
        hint = taxi.interaction(o,m)
    elseif s.nearby then
        hint = string.format("Look for %s    /    %.0f away",s.nearby.name,s.nearby.distance)
    elseif not s.bound then
        hint = "Action bar unavailable    /    Use your own abilities"
    elseif index then
        local reason=taxi.targetReason(s,s.target)
        local verb=reason=="attacker" and "Defend" or (reason=="assist" and "Assist" or "Use")
        hint = string.format("%s %d  %s    /    Face %s  (%.0f away)", verb, index, hint,
            s.target.name or "target", taxi.distance(p,s.target))
    elseif s.target and s.target.name then
        hint = hint.."    /    "..s.target.name
    end
    if advice and not (hold or urgent or s.departure or p.combat or s.target or s.nearby or s.recoverReady
        or s.grantReady or s.toolReady or s.interaction) then
        hint="Area "..(observedArea or area).."   /   "..advice
    end
    if s.recoveryGuide then
        hint,urgent=s.recoveryGuide[1],true
    end
    if urgent then lines[6]:SetFontColor(1,.55,.35)
    else lines[6]:SetFontColor(.42,.91,.73) end
    lines[6]:SetText(fit(hint,60))
    details={identity,profile,title..mark,goal,live,hint}
end

-- The optional study runs only where the existing display already skips
-- findNearby. Save the bounded history for this character. Keep all live
-- unit IDs, the schedule and the opt-in out of SavedVariables.
local survey,study,studyOwner
local function sameStudyOwner(p)
    return studyOwner and p and p.id==studyOwner.id and p.name==studyOwner.name
        and p.shard==studyOwner.shard and p.calling==studyOwner.calling
end

local function stopStudy(reason)
    if not survey then return end
    survey.scene=nil
    study.stop=reason or "off"
    survey=nil
end

-- One explicit observation window. Real can advance during a loading
-- gap even if the last rendered frame did not change. Check every entry
-- point including availability callbacks. An unusable clock ends the
-- session. Do not save absolute clock or deadline values in the journal.
local studySeconds=60
local function studyClock()
    local ok,t=pcall(Inspect.Time.Real)
    if ok and type(t)=="number" and t>=0 and t<math.huge then return t end
end

local function inWindow()
    local now=studyClock()
    if not now or now<survey.lastReal then stopStudy("clock") return end
    survey.lastReal=now
    if now>=survey.stopReal then
        study.stats.elapsed=studySeconds
        stopStudy("time_limit")
        return
    end
    study.stats.elapsed=now-survey.startedReal
    return now
end

-- Compare Real only with Real, never with the frame clock. Record the
-- worst measured slice and threshold crossings including engine calls.
-- Event callbacks and active slices have separate distributions.
local function measure(stats,start,event)
    if not start then return end
    local elapsed=math.max(0,(Inspect.Time.Real()-start)*1000000)
    if event then
        stats.maxEventUs=math.max(stats.maxEventUs or 0,elapsed)
    else
        stats.timed=(stats.timed or 0)+1
        stats.maxSliceUs=math.max(stats.maxSliceUs or 0,elapsed)
        if elapsed>250 then stats.over250=(stats.over250 or 0)+1 end
        if elapsed>500 then stats.over500=(stats.over500 or 0)+1 end
    end
end

-- Reuse both player reads even if another part of the sample fails.
-- A boss can hurt the observer before the combat flag changes. Compare
-- measured HP at the same scale, never across a role or zone change.
local function watchPlayer(p)
    if not survey or not sameStudyOwner(p) then return end
    local life,prior=taxi.life(p),survey.vitals
    local reason=life=="down" and "player_down" or p.combat and "combat"
    if not reason and life=="alive" and p.health<=p.healthMax then
        if prior and prior.zone==p.zone and prior.role==p.role and prior.healthMax==p.healthMax
            and p.health<prior.health then reason="health_loss" end
        survey.vitals=p
    end
    if not reason or not inWindow() then return end
    stopStudy(reason)
    study.interruption=taxi.recoveryPoint(p,Inspect.Time.Frame())
    if reason=="health_loss" then
        study.interruption.previousHealth=prior.health
        print("RIFT Taxi   Survey stopped after HP fell. Take control now.")
    elseif reason=="player_down" then print("RIFT Taxi   Survey stopped at zero HP. Check /rifttaxi recovery.")
    else print("RIFT Taxi   Survey stopped for combat. Take control now.") end
end

local function studyTick()
    local start=inWindow()
    if not start then return end
    if card:GetVisible() or taxi.linkEpoch then stopStudy("display") return end
    local s=taxi.current
    if s and not sameStudyOwner(s.player) then stopStudy("identity") return end
    local stats=study.stats
    local before=stats.lists+stats.batches
    survey:update(s,Inspect.Time.Frame(),start)
    if before~=stats.lists+stats.batches then measure(stats,start,false) end
end

local function studyEvent(kind,units)
    local start=inWindow()
    if not start then return end
    survey:notify(kind,units,Inspect.Time.Frame())
    measure(study.stats,start,true)
end

local attached={}
local function listen(kind,event)
    if not event or attached[kind] then return end
    attached[kind]=pcall(Command.Event.Attach,event,function(_,units)
        if survey and not pcall(studyEvent,kind,units) then
            study.stats.errors=study.stats.errors+1
            stopStudy("error")
        end
    end,"RiftTaxi survey "..kind)
end

-- Optional, one-shot readiness notice. The player and highlight layout
-- already exist at the display's 5 Hz cadence. Hold only this observation
-- in memory. A notice cannot start a survey or survive a reload.
local alert
local function healthy(p)
    return p and not p.combat and not p.afk and not p.pvp and taxi.life(p)=="alive" and p.health==p.healthMax
end

local function alertPlayer(p)
    local owner=alert and alert.owner
    if owner and (not healthy(p) or p.id~=owner.id or p.shard~=owner.shard
        or p.name~=owner.name or p.calling~=owner.calling or p.role~=owner.role) then alert=nil end
end

-- Use the survey scene limit, including the command's fresh player
-- read. A same-zone teleport can leave the map and slot unchanged.
local function sameSite(a,p)
    return p.zone==a.zone and type(p.coordX)=="number" and type(p.coordY)=="number"
        and type(p.coordZ)=="number"
        and (p.coordX-a.x)^2+(p.coordY-a.y)^2+(p.coordZ-a.z)^2<=24^2
end

local function samePreview(a,s,wall)
    local o=s.objective
    return a.layout and wall>=a.last and wall-a.last<.35 and s.at>=a.at and s.at-a.at<.35
        and s.map and s.map.layout==a.layout and s.contribution==a.run
        and s.quest and s.quest.name==a.title and s.quest.id==a.id
        and sameSite(a,s.player) and not s.departure and not s.tool and s.index==1
        and o and (o.countDone==a.done or type(a.done)=="number" and type(o.countDone)=="number"
            and o.countDone>a.done) and taxi.objectiveOpen(o)
end

local function alertTick(s)
    local a,wall=alert,studyClock()
    if not wall or wall<a.last or wall>=a.expires or survey or taxi.linkEpoch or card:GetVisible()
        or Inspect.System.Secure()~=false then alert=nil return end
    -- Some assignments publish areas in town before teleport. A changed
    -- zone is mandatory even when a hub profile is absent or a unit is selected.
    if not s or s.player.zone==a.owner.zone or not s.map or s.departure or s.index~=1
        or s.tool or s.casting or not s.quest
        or s.ambiguous or s.quest.complete or s.quest.failed or not taxi.objectiveOpen(s.objective) then
        if a.ready then alert=nil else a.layout,a.last=nil,wall end
        return
    end
    if not samePreview(a,s,wall) then
        if a.ready then alert=nil return end
        a.first,a.layout,a.run,a.title,a.id,a.zone=wall,s.map.layout,s.contribution,s.quest.name,s.quest.id,s.player.zone
        a.x,a.y,a.z=s.player.coordX,s.player.coordY,s.player.coordZ
        a.samples,a.checked=0,false
    end
    a.at,a.last,a.done,a.samples=s.at,wall,s.objective.countDone,a.samples+1
    if a.ready or a.samples<3 or wall-a.first<.35 or a.checked then return end
    a.checked=true
    local plan,line=taxi.propPreview(s,Inspect.Time.Frame())
    if not plan then return end
    a.ready,a.mode,a.subject,a.line=true,plan.mode,plan.subject,line
    a.expires=math.min(a.expires,wall+30)
    print("RIFT Taxi   survey ready   "..plan.mode.."   "..plain(plan.subject)
        .."   "..plain(a.title).."   "..plain(line).."   Timer off.")
end

local function requestAlert()
    local s,p=fresh()
    local wall=studyClock()
    if not wall or not s or not healthy(p) or not healthy(s.player) or s.casting
        or Inspect.Time.Frame()-s.at>=.35 or Inspect.System.Secure()~=false then
        print("RIFT Taxi   Wait for a fresh player at full HP. Timer off.")
        return
    end
    alert={owner=p,last=wall,expires=wall+300}
    print("RIFT Taxi   Waiting up to 300 s for a mapped prop objective after transfer. Timer off.")
end

local function confirmedPlan(a,s,p)
    if not a or not a.ready or not healthy(p) or not sameSite(a,p) then return end
    local plan,line=taxi.propPreview(s,Inspect.Time.Frame())
    if not plan or line~=a.line or plan.mode~=a.mode or plan.subject~=a.subject then return end
    local observed,cast=pcall(Inspect.Unit.Castbar,p.id)
    if not observed or cast then return end
    local ok,same=pcall(taxi.recheckObjective,s)
    if not ok or not same then return end
    -- One instant for the final freshness check and the 60-second cap.
    local wall=studyClock()
    if wall and wall<a.expires and samePreview(a,s,wall) then return plan,wall end
end

local function surveyCommand(verb)
    -- Repeating "on" cannot renew a running window, even when a stalled
    -- display has yet to observe that its budget is exhausted.
    local wasRunning=survey~=nil
    local started
    if survey then inWindow() end
    local here=verb=="survey here"
    local notice=here and alert
    if verb=="survey off" then stopStudy() end
    if verb~="survey" and verb~="survey check" then alert=nil end
    if (verb=="survey on" or verb=="survey check" or verb=="survey alert" or here) and not wasRunning then
        if card:GetVisible() or taxi.linkEpoch then
            print("RIFT Taxi   Turn off IA link and use /rifttaxi hide first.")
            return
        end
        if verb=="survey alert" then requestAlert() return end
        local s,current=fresh()
        if not s or current.combat or taxi.life(current)~="alive" then
            print("RIFT Taxi   Wait for a fresh player outside combat.")
            return
        end
        -- Check again on every start. A preview is never a cached grant.
        -- A marker alone needs no unit budget and is still recorded in the
        -- ordinary journal. Leave an existing study intact on refusal.
        local plan,start
        if here then
            plan,start=confirmedPlan(notice,s,current)
            if not plan then
                print("RIFT Taxi   No current matching prop notice. Timer off.")
                return
            end
        else
            plan=taxi.surveyPlan(s,Inspect.Time.Frame())
        end
        if s.departure then
            print("RIFT Taxi   At departure. Check IA travel before surveying. Timer off.")
            return
        elseif not plan then
            print("RIFT Taxi   Wait for a fresh open IA outside combat.")
            return
        elseif not plan.subject then
            print("RIFT Taxi   No searchable unit ("..plan.mode.."). Timer off.")
            return
        end
        start=start or studyClock()
        if not start then
            print("RIFT Taxi   Survey unavailable without a real-time clock.")
            return
        end
        if verb=="survey check" then
            print("RIFT Taxi   survey ready   "..plan.mode.."   "..plain(plan.subject))
            return
        end
        local events=Event.Unit and Event.Unit.Availability or {}
        listen("full",events.Full)
        listen("partial",events.Partial)
        listen("none",events.None)
        local details=Event.Unit and Event.Unit.Detail
        listen("zone",details and details.Zone)
        survey=taxi.newSurvey(8)
        if current.health<=current.healthMax then survey.vitals=current end
        started=plan.subject
        survey.startedReal,survey.lastReal,survey.stopReal=start,start,start+studySeconds
        study,studyOwner=survey.book,taxi.current.player
        study.stats.elapsed,study.stats.windowSeconds=0,studySeconds
        -- Bind provenance to the book that started, never a later save.
        if version:match("^%d+%.%d+%.%d+$") then study.addonVersion=version end
        study.events=not not (attached.full and attached.partial and attached.none)
        study.zoneEvents=not not attached.zone
        -- Even a first-tick interruption before the next complete sample
        -- must leave its stop and elapsed time in this character's journal.
        if saved and RiftTaxiJournal and sameStudyOwner(RiftTaxiJournal.player) then
            RiftTaxiJournal.discovery=study
        end
    end
    local stats=study and study.stats
    local state=survey and "on" or "off"
    local info=stats and string.format("   %d rows   %d lists   %d errors   %d overflows",
        stats.rows,stats.lists,stats.errors,stats.overflows) or ""
    if study and not study.events then info=info.."   incomplete event support" end
    if study then
        info=info..string.format("   %.1f / %d s",stats.elapsed,stats.windowSeconds)
        if study.stop then info=info.."   "..study.stop end
    end
    if started then info=info.."   "..fit(plain(started),64) end
    print("RIFT Taxi   survey "..state..info)
end

local function update()
    local now = Inspect.Time.Frame()
    if now >= last and now - last < (taxi.linkEpoch and .10 or .20) then return end
    last, seq = now, seq + 1
    local watching=survey and studyOwner
    local frame, reason = taxi.sample(now,watching and watchPlayer or alert and alertPlayer)
    if not frame then
        if alert and not pcall(alertTick,nil) then alert=nil end
        waiting(reason)
        return
    end
    watching=watching and sameStudyOwner(frame.player)
    local shown=card:GetVisible()
    local s = taxi.observe(frame, prior, shown and taxi.life(frame.player)=="alive" and taxi.findNearby)
    prior = nil
    local incident=taxi.observeRecovery(s,watching)
    s.slots, s.eligible, s.interrupt = taxi.profile(s.abilities)
    s.bound = taxi.sync(s,shown)
    taxi.syncTarget(s,shown)
    taxi.syncUtilities(s,shown)
    draw(s,shown)
    taxi.showLink(shown and s or nil,seq)
    if alert and not pcall(alertTick,s) then alert=nil end
    if study and not sameStudyOwner(s.player) then
        stopStudy("identity")
        study,studyOwner=nil,nil
    end
    if saved then
        -- Optional progression reads run after the core observations and
        -- secure controls. Missing XP data cannot invalidate a good frame.
        if not pcall(taxi.xpFrame,s) then taxi.xpFrame(nil) end
        RiftTaxiJournal = {version=2, at=now, seq=seq, player=s.player, abilities=s.abilities,
            learned=s.learned, quests=s.quests, completions=s.log, changes=s.changes, turnIns=s.turnIns,
            slots=s.slots, interrupt=s.interrupt, bound=s.bound, discovery=study, recovery=incident}
    end
end

Command.Event.Attach(Event.Addon.SavedVariables.Load.End, function(_, id)
    if id == "RiftTaxi" and not saved then
        saved,prior=true,RiftTaxiJournal
        if type(prior)=="table" then prior.saveXP=nil end
    end
end, "RiftTaxi saved observations")
local saving=Event.Addon.SavedVariables.Save
if saving and saving.Begin then
    pcall(Command.Event.Attach,saving.Begin,function(_,id)
        local book=RiftTaxiJournal
        if id~="RiftTaxi" or not saved or type(book)~="table" then return end
        book.saveXP=nil
        local ok,reading=pcall(taxi.saveXP,book)
        if ok then book.saveXP=reading end
    end,"RiftTaxi save experience")
end
taxi.xpListen()
Command.Event.Attach(Event.Quest.Complete, function(_, ids)
    local p, t = taxi.player(), Inspect.Time.Frame()
    for id in pairs(ids) do
        local s=taxi.current
        local ia=s and s.quest
        if taxi.finish(id,p,t) and ia then
            -- This optional Unix timestamp is evidence for later analysis
            -- only. The event is already settled by the normal frame clock.
            local entry=s.log[#s.log]
            entry.addonVersion=version
            -- Zero means link off. Leave old journals without this field
            -- distinguishable from an explicit off-link group completion.
            entry.linkEpoch=taxi.linkEpoch or 0
            local ok,stamp=pcall(Inspect.Time.Server)
            if ok and type(stamp)=="number" and stamp>0 and stamp<253402300800 then
                entry.serverTime=stamp
            end
            if not pcall(taxi.xpFinish,s,entry) then taxi.xpFrame(nil) end
        end
    end
end, "RiftTaxi confirmed quest")
Command.Event.Attach(Event.Combat.Damage, function(_, info)
    local s = taxi.current
    if s and (s.quest or s.personal) and info.caster == s.player.id then
        if not info.abilityNew and info.ability then
            local ok, a = pcall(Inspect.Ability.New.Detail, info.ability)
            if ok and a then
                info = {caster=info.caster, target=info.target, damage=info.damage,
                    abilityNew=a.idNew, abilityName=info.abilityName, ability=info.ability}
            end
        end
        taxi.hit(info, taxi.player(), Inspect.Time.Frame())
    end
end, "RiftTaxi own damage")
Command.Event.Attach(Event.System.Update.End, function()
    local ok, err = pcall(update)
    if not ok then alert=nil waiting(err) end
    -- Failure here must never invoke waiting(), erase the player sample
    -- or prevent the normal target/release controls from updating.
    if survey and not pcall(studyTick) then
        study.stats.errors=study.stats.errors+1
        stopStudy("error")
    end
end, "RiftTaxi live display")
-- A local console command cannot enable the grid, arm a trial, send
-- chat, alter RIFT tracking or invoke a secure action. Keep exact verbs
-- so a typo cannot be interpreted as the old no-argument toggle.
local function slash(_,args)
    local verb=(args or ""):lower():match("^%s*(.-)%s*$")
    if verb=="help" then
        print("/rifttaxi   Toggle panel   |   show   hide   status   map   next   auto")
        print("map   Compare current IA circles. * marks the suggested search area.")
        print("next cycles watched quests. auto restores automatic selection.")
        print("recovery   Check live HP, location, party and return guidance.")
        print("survey   survey check   survey on   survey off    60 s hidden panel IA observations only.")
        print("survey alert   Show one mapped prop notice. survey here   Start for that notice only.")
    elseif verb=="survey" or verb=="survey check" or verb=="survey on" or verb=="survey off"
        or verb=="survey alert" or verb=="survey here" then
        surveyCommand(verb)
    elseif verb=="recovery" then
        -- Re-read the player, even between panel ticks. A previously
        -- saved death or a leftover teleport question is never current.
        local current=taxi.player()
        if not current then
            print("RIFT Taxi   Waiting for a fresh character sample.")
            return
        end
        local s=taxi.current
        local age=s and Inspect.Time.Frame()-s.at
        if not (s and age>=0 and age<.35 and taxi.sameOwner(s.player,current)
            and s.player.role==current.role) then s=nil end
        local party=false
        for i=1,20 do
            local unit=Inspect.Unit.Lookup(string.format("group%02d",i))
            if unit and unit~=current.id then party=true break end
        end
        print("RIFT Taxi   "..plain(current.locationName or current.zone).."   "
            ..(taxi.life(current) and current.health.."/"..current.healthMax.." HP" or "HP unknown")
            ..(party and "   Grouped" or "   No other group member seen")
            ..(not s and "   IA unknown" or (s.quest or s.ambiguous) and "   IA active" or "   No active IA"))
        for _,line in ipairs(taxi.recoveryGuide(s,current)) do print("RIFT Taxi   "..line) end
    elseif verb=="map" then
        local s=fresh()
        if not s or Inspect.Time.Frame()-s.at>=.35 then
            print("RIFT Taxi   Waiting for a fresh character sample.")
        elseif not s.map or taxi.linkEpoch then
            print("RIFT Taxi   No passive IA area comparison available.")
        else
            for _,line in ipairs(taxi.mapLines(s)) do print(plain(line)) end
        end
    elseif verb=="status" then
        if not fresh() or not details then
            print("RIFT Taxi   Waiting for a fresh character sample.")
            return
        end
        print(plain(details[1])..(taxi.linkEpoch and "   /   IA link on" or "   /   IA link off"))
        for i=2,#details do print(plain(details[i])) end
    elseif verb=="next" or verb=="auto" then
        print(chooseQuest(verb=="auto") or "Show the panel and select a watched quest outside combat.")
    elseif verb=="" or verb=="show" or verb=="hide" then
        local visible=verb=="show" or (verb=="" and not card:GetVisible())
        if Inspect.System.Secure()~=false or (taxi.current and taxi.current.player.combat) then
            print("RIFT Taxi   Change the panel outside combat.")
        elseif not visible and taxi.linkEpoch then
            print("RIFT Taxi   Turn off IA link before hiding the panel.")
        else
            if visible then alert=nil stopStudy("display") end
            card:SetVisible(visible)
        end
    else
        print("RIFT Taxi   Use /rifttaxi help for commands.")
    end
end
Command.Event.Attach(Command.Slash.Register("rifttaxi"), slash, "RiftTaxi panel commands")
