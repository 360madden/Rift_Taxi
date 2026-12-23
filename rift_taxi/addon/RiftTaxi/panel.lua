-- Entry point inside RIFT. Report the player's actual state, fail visibly on
-- partial frames, and save only this add-on's character-local observations.
-- SavedVariables are historical evidence after a UI reload, never live input.
local _, taxi = ...
local context = UI.CreateContext("RiftTaxi")
local card = UI.CreateFrame("Frame", "RiftTaxiLive", context)
card:SetPoint("TOPLEFT", UIParent, "TOPLEFT", taxi.left, taxi.top)
card:SetWidth(522)
card:SetHeight(128)
card:SetBackgroundColor(.025, .062, .086, .93)
card:SetMouseMasking("limited")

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

local saved, last, seq, prior = false, -1, 0, nil
local function waiting(msg)
    taxi.invalidate()
    lines[1]:SetText("RIFT TAXI    |    Waiting")
    lines[2]:SetText(tostring(msg))
    for i=3,6 do lines[i]:SetText("") end
    taxi.sync(nil, false)
end
waiting("Reading character")

local function draw(s)
    local p, q, o = s.player, s.quest, s.objective
    lines[1]:SetText("RIFT TAXI    |    "..p.name.."@"..p.shard.."    "..p.calling.." "..tostring(p.level))
    lines[2]:SetText((p.locationName or p.zone).."    /    "..s.learned.." learned    /    "..#s.quests.." quests")
    local m = taxi.nearest(s)
    local mark = m and string.format("    /    Marker  %.0f, %.0f    (%.0f away)", m.x,m.z,m.distance) or ""
    lines[3]:SetText(s.ambiguous and "Multiple Instant Adventures" or (q and q.name..mark or "No active Instant Adventure"))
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
    if not q then
        hint = previous and ("Last IA    "..previous.hits.." hits    "..previous.damage.." damage") or
            "Open Instant Adventure to join a group."
    elseif not s.bound then
        hint = "Action bar unavailable    /    Use your own abilities"
    elseif index then
        hint = string.format("Use %d  %s    /    Face %s  (%.0f away)", index, hint,
            s.target.name or "target", taxi.distance(p,s.target))
    elseif s.target and s.target.name then
        hint = hint.."    /    "..s.target.name
    end
    lines[6]:SetText(hint)
end

local function update()
    local now = Inspect.Time.Frame()
    if now >= last and now - last < .20 then return end
    last, seq = now, seq + 1
    local frame, reason = taxi.sample(now)
    if not frame then waiting(reason) return end
    local s = taxi.observe(frame, prior)
    prior = nil
    s.slots = taxi.profile(s.abilities)
    s.bound = taxi.sync(s, card:GetVisible())
    draw(s)
    if saved then
        RiftTaxiJournal = {version=2, at=now, seq=seq, player=s.player, abilities=s.abilities,
            learned=s.learned, quests=s.quests, completions=s.log, changes=s.changes,
            slots=s.slots, bound=s.bound}
    end
end

Command.Event.Attach(Event.Addon.SavedVariables.Load.End, function(_, id)
    if id == "RiftTaxi" and not saved then saved, prior = true, RiftTaxiJournal end
end, "RiftTaxi saved observations")
Command.Event.Attach(Event.Quest.Complete, function(_, ids)
    local p, t = taxi.player(), Inspect.Time.Frame()
    for id in pairs(ids) do taxi.finish(id, p, t) end
end, "RiftTaxi confirmed adventure")
Command.Event.Attach(Event.Combat.Damage, function(_, info)
    local s = taxi.current
    if s and s.quest and info.caster == s.player.id then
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
