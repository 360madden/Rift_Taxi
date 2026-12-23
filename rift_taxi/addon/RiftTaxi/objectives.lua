-- RIFT Taxi's English objective rules, used by the live journal, combat
-- guidance and direct damage accounting. No client calls, targeting, macro
-- construction or quest credit here. Match only an explicit combat goal.
local _, taxi = ...
local kills = {kill=true, defeat=true, slay=true, eliminate=true, destroy=true}
local stop = {["in"]=true, at=true, on=true, near=true, from=true, by=true,
    around=true, inside=true, outside=true, within=true, along=true, across=true,
    throughout=true, during=true, ["while"]=true, using=true, with=true, before=true,
    ["for"]=true, ["and"]=true, ["or"]=true, to=true}
local articles = {the=true, a=true, an=true}
local young = {calf=true, cub=true, pup=true, hatchling=true, whelp=true}

local function words(text)
    if type(text) ~= "string" then return "" end
    return text:lower():gsub("[^%w']+", " "):match("^%s*(.-)%s*$")
end

-- Remove counts and the location clause before matching. Do not promote
-- the object of "free", "protect" or "collect" to an enemy. For compound
-- requests we can safely recognize the first complete name only.
function taxi.killSubject(obj)
    if not obj or type(obj.description) ~= "string" then return end
    local label = obj.description:gsub("%d+%s*/%s*%d+%s*%.?%s*$", "")
    local verb, tail = words(label):match("^(%a+) (.+)$")
    if not kills[verb] then return end
    local nouns = {}
    for token in tail:gmatch("%S+") do
        if stop[token] then break end
        if #nouns > 0 or not (articles[token] or token:match("^%d+$")) then
            nouns[#nouns+1] = token
        end
    end
    local subject = table.concat(nouns, " ")
    if #subject >= 3 then return subject end
end

-- Only compare whole words. The extra family rule applies to a plural
-- request, with one prefix (Roaming Leatherback) or an age suffix
-- (Leatherback Calf). "Leatherback Hunter" is a different creature.
local function plural(subject, name)
    return subject == name.."s"
        or (name:match("[^aeiou]y$") and subject == name:sub(1,-2).."ies")
        or (name:match("lf$") and subject == name:sub(1,-2).."ves")
        or ((name:match("[sxz]$") or name:match("[cs]h$")) and subject == name.."es")
end

function taxi.matches(subject, name)
    if not subject then return false end
    local unit = words(name)
    if #unit < 3 then return false end
    if unit == subject or plural(subject, unit) then return true end
    local suffix, age = unit:match("^(.+) (%a+)$")
    if young[age] and plural(subject, suffix) then return true end
    local family = unit:match("^%a+ (.+)$")
    return family and #family >= 5 and plural(subject, family) or false
end

-- Inspect.Unit.Detail specifies NO relation for a neutral unit. Require
-- full availability and explicit objective evidence in that case. Group
-- and self-defense exceptions can only apply to a hostile non-player.
function taxi.targetReason(s, t)
    local p = s.player
    if not t or not t.id or t.id == p.id or t.player or t.owner or t.pvp or t.offline
        or t.availability ~= "full" or t.blocked or (t.zone and t.zone ~= p.zone)
        or (t.relation ~= nil and t.relation ~= "hostile")
        or type(t.health) ~= "number" or not (t.health > 0 and t.health < math.huge)
        then return end
    local hostile = t.relation == "hostile"
    if hostile and t == s.target and s.attacker then return "attacker" end
    if hostile and t == s.target and s.groupTarget then return "assist" end
    if t.tagged ~= "other" and taxi.matches(taxi.killSubject(s.objective), t.name) then
        return "objective"
    end
end
