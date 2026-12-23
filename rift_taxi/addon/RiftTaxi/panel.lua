-- Entry point inside RIFT. Report the player's actual state, fail visibly on
-- partial frames, and save only this add-on's character-local observations.
-- SavedVariables are historical evidence after a UI reload, never live input.
local addon, taxi = ...
local version = addon.toc and addon.toc.Version or ""
local context = UI.CreateContext("RiftTaxi")
local card = UI.CreateFrame("Frame", "RiftTaxiLive", context)
card:SetPoint("TOPLEFT", UIParent, "TOPLEFT", taxi.left, taxi.top)
card:SetWidth(522)
card:SetHeight(128)
card:SetBackgroundColor(.025, .062, .086, .93)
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
    f:SetHeight(21)
    f:SetMouseMasking("limited")
    lines[n] = f
end
line(1, .35, .95, .82)
line(2, .91, .94, .99)
line(3, .76, .83, .92)
line(4, 1, .83, .46)
line(5, .76, .83, .92)
line(6, .40, .96, .82)

-- These are local display preferences. Neither control writes to RIFT's
-- quest tracker or issues any ability, movement or interaction commands.
local function selector(name,caption,x,width,auto)
    local box=UI.CreateFrame("Frame","RiftTaxi"..name,card)
    box:SetPoint("TOPLEFT",card,"TOPLEFT",x,3)
    box:SetLayer(2)
    box:SetWidth(width)
    box:SetHeight(22)
    box:SetBackgroundColor(.05,.25,.31,.98)
    box:SetMouseMasking("full")
    box:SetVisible(false)
    local text=UI.CreateFrame("Text","RiftTaxi"..name.."Label",box)
    text:SetFontSize(13)
    text:SetFontColor(.92,1,.98)
    text:SetText(caption)
    text:SetPoint("CENTER",box,"CENTER",0,0)
    text:SetMouseMasking("limited")
    box:EventAttach(Event.UI.Input.Mouse.Left.Click,function()
        local s=taxi.current
        if not s or not s.options or #s.options==0 or s.player.combat
            or Inspect.System.Secure()~=false then return end
        local age=Inspect.Time.Frame()-s.at
        if age<0 or age>.5 then return end
        if auto then
            s.choice,s.watched=nil,nil
            return
        end
        local current=s.choice or (s.personal and s.personal.id)
        local nextIndex=1
        for i,q in ipairs(s.options) do
            if q.id==current then nextIndex=i%#s.options+1 break end
        end
        s.choice=s.options[nextIndex].id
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
taxi.installLink(card)
local function waiting(msg)
    taxi.showLink(nil)
    taxi.syncTarget(nil,false)
    taxi.syncUtilities(nil,false)
    taxi.invalidate()
    showSelectors(false)
    lines[1]:SetText("RIFT TAXI    |    Waiting")
    lines[2]:SetText(tostring(msg))
    for i=3,6 do lines[i]:SetText("") end
    taxi.sync(nil, false)
end
waiting("Reading character")

local function draw(s)
    local p, q, o = s.player, s.quest or s.personal, s.objective
    showSelectors(s.options~=nil and #s.options>0 and not p.combat and Inspect.System.Secure()==false)
    -- Keep the level away from the buttons, even on a long name or shard.
    lines[1]:SetText("RIFT TAXI  "..version.."    |    "..p.name.."@"..p.shard)
    lines[2]:SetText(p.calling.." "..tostring(p.level or "?").."   /   "..s.learned.." learned   /   "
        ..#s.quests.." quests   /   "..(p.locationName or p.zone))
    local m = taxi.nearest(s)
    if s.tool then m=s.site end
    local mark = m and string.format("    /    Marker  %.0f, %.0f    (%.0f away)", m.x,m.z,m.distance) or ""
    local title = s.personal and "Quest    " or "IA    "
    lines[3]:SetText(s.ambiguous and "Multiple Instant Adventures"
        or (q and title..q.name..mark or "No active Instant Adventure"))
    local count = o and o.count and not (o.description or ""):match("%d+%s*/%s*%d+")
        and (tostring(o.countDone or 0).."/"..o.count.."    ") or ""
    lines[4]:SetText(o and (count..(o.description or "See quest tracker")) or
        (q and "Waiting for quest confirmation" or "IA completions    "..s.finished))
    local combat = p.combat and "In combat" or "Out of combat"
    local c = s.contribution
    local previous = s.log[#s.log]
    local stats = c and ("Hits  "..c.hits.."    Damage  "..c.damage) or
        (previous and ((previous.historical and "Previous  " or "Confirmed  ")..previous.name)
        or (s.slots[1] and "Primary  "..s.slots[1].name or "No matching single-target attack"))
    lines[5]:SetText("Live  "..seq.."    /    "..combat.."    /    "..stats)
    local index, hint = taxi.decide(s)
    local hold = taxi.hold(s)
    if s.recoverReady then
        hint="Recover    /    "..s.heal.name
    elseif hold then
        hint = hold
    elseif s.ambiguous then
        hint = "Waiting for a single active adventure"
    elseif not q then
        hint = previous and ("Last IA    "..previous.hits.." hits    "..previous.damage.." damage") or
            "Join an Instant Adventure or choose a watched quest."
    elseif s.personal and q.complete then
        hint = "Ready to turn in    /    Visit the quest giver"
    elseif not o then
        hint = "Waiting for quest confirmation"
    elseif s.toolReady then
        hint="Quest    /    "..s.tool.name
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
    lines[6]:SetText(hint)
end

local function update()
    local now = Inspect.Time.Frame()
    if now >= last and now - last < (taxi.linkEpoch and .10 or .20) then return end
    last, seq = now, seq + 1
    local frame, reason = taxi.sample(now)
    if not frame then waiting(reason) return end
    local s = taxi.observe(frame, prior)
    prior = nil
    if card:GetVisible() then s.nearby=taxi.findNearby(s) end
    s.slots, s.eligible, s.interrupt = taxi.profile(s.abilities)
    s.bound = taxi.sync(s, card:GetVisible())
    taxi.syncTarget(s,card:GetVisible())
    taxi.syncUtilities(s,card:GetVisible())
    draw(s)
    taxi.showLink(card:GetVisible() and s or nil,seq)
    if saved then
        RiftTaxiJournal = {version=2, at=now, seq=seq, player=s.player, abilities=s.abilities,
            learned=s.learned, quests=s.quests, completions=s.log, changes=s.changes, turnIns=s.turnIns,
            slots=s.slots, interrupt=s.interrupt, bound=s.bound}
    end
end

Command.Event.Attach(Event.Addon.SavedVariables.Load.End, function(_, id)
    if id == "RiftTaxi" and not saved then saved, prior = true, RiftTaxiJournal end
end, "RiftTaxi saved observations")
Command.Event.Attach(Event.Quest.Complete, function(_, ids)
    local p, t = taxi.player(), Inspect.Time.Frame()
    for id in pairs(ids) do taxi.finish(id, p, t) end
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
    if not ok then waiting(err) end
end, "RiftTaxi live display")
table.insert(Command.Slash.Register("rifttaxi"), {function()
    if Inspect.System.Secure() == false then card:SetVisible(not card:GetVisible()) end
end, "RiftTaxi", "Toggle the live display"})
