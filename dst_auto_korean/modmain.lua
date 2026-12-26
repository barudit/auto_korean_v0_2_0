-- DST client-only localization prototype. Original implementation.
-- Only whitelisted STRINGS entries are inspected; no arbitrary UI/chat interception.
local G = GLOBAL
local ok_json, json = pcall(G.require, "json")
if not ok_json or type(json) ~= "table" then
    print("[Auto Korean] JSON API unavailable; inactive.")
    return
end
local encode = json.encode_compliant or json.encode
local decode = json.decode
if type(encode) ~= "function" or type(decode) ~= "function" then return end

local URL = "http://127.0.0.1:18746/v1/lookup"
local SCOPE = GetModConfigData("scope") or "new"
local ENABLE_UI = GetModConfigData("ui") ~= false
local ENABLE_DESCRIBE = GetModConfigData("characters") ~= false
local MAX_SCAN = 120000
local MAX_UNIQUE = 12000
local MAX_LEN = 768
local BATCH = 16

local baseline = {}
local done = {}      -- context and original -> reviewed translation
local translated = {} -- paths this mod has changed, used to avoid double translation
local records = {}  -- original -> { {path, keys, original}, ... }
local queue = {}
local head, tail = 1, 0
local unique_count = 0
local active_world = nil
local generation = 0
local busy, wait_ticks, failures = false, 0, 0

local function push(s)
    tail = tail + 1
    queue[tail] = s
end

local function pop()
    if head > tail then return nil end
    local s = queue[head]
    queue[head] = nil
    head = head + 1
    if head > tail then head, tail, queue = 1, 0, {} end
    return s
end

local function keypath(path, key)
    local k = tostring(key)
    return path .. "/" .. type(key) .. ":" .. #k .. ":" .. k
end

local function append(keys, key)
    local result = {}
    for i = 1, #keys do result[i] = keys[i] end
    result[#result + 1] = key
    return result
end

local function scan(visit)
    local strings = G.STRINGS
    if type(strings) ~= "table" then return end
    local n = 0
    local active = {}
    local function walk(node, path, keys, depth)
        if type(node) ~= "table" or active[node] or depth > 12 or n >= MAX_SCAN then return end
        active[node] = true
        for key, value in pairs(node) do
            n = n + 1
            if n > MAX_SCAN then break end
            if type(key) == "string" or type(key) == "number" then
                local p = keypath(path, key)
                local k = append(keys, key)
                if type(value) == "table" then
                    walk(value, p, k, depth + 1)
                elseif type(value) == "string" then
                    visit(p, k, value)
                end
            end
        end
        active[node] = nil
    end
    local roots = {"NAMES", "RECIPE_DESC", "ACTIONS"}
    if ENABLE_UI then roots[#roots + 1] = "UI" end
    for _, root in ipairs(roots) do
        walk(strings[root], keypath("", root), {root}, 1)
    end
    if ENABLE_DESCRIBE and type(strings.CHARACTERS) == "table" then
        local start = keypath("", "CHARACTERS")
        for character, data in pairs(strings.CHARACTERS) do
            if type(character) == "string" and type(data) == "table" then
                walk(data.DESCRIBE, keypath(keypath(start, character), "DESCRIBE"),
                    {"CHARACTERS", character, "DESCRIBE"}, 1)
            end
        end
    end
end

local function contains_hangul(s)
    -- UTF-8 ranges: Hangul Jamo, compatibility jamo and precomposed syllables.
    for i = 1, #s - 2 do
        local a, b, c = s:byte(i, i + 2)
        if c >= 128 and c <= 191 then
            if (a == 225 and b >= 132 and b <= 135)
                or (a == 227 and b >= 132 and b <= 134)
                or (a == 234 and b >= 176 and b <= 191)
                or (a >= 235 and a <= 236 and b >= 128 and b <= 191)
                or (a == 237 and b >= 128 and b <= 158) then return true end
        end
    end
    return false
end

local function candidate(s)
    if #s < 2 or #s > MAX_LEN or contains_hangul(s) then return false end
    -- Skip format strings, markup, commands, paths, placeholders, control characters.
    if s:find("%%") or s:find("[{}<>\\]") or s:find("[%z\001-\008\011-\031\127]")
        or s:find("://", 1, true) or s:find("/", 1, true)
        or s:match("^%s*[%d%p%s]+$") or s:match("^[%w_%-]+%.[%w]+$")
        or s:match("^[%w_%-]+_[%w_%-]+$") then return false end
    return s:find("[A-Za-z]") ~= nil or s:find("[\128-\255]") ~= nil
end

local function apply(record, result)
    if type(result) ~= "string" or #result > MAX_LEN * 4 or not contains_hangul(result) then return end
    local target = G.STRINGS
    for i = 1, #record.keys - 1 do
        if type(target) ~= "table" then return end
        target = target[record.keys[i]]
    end
    if type(target) ~= "table" then return end
    local key = record.keys[#record.keys]
    -- Never overwrite strings changed by another mod while translation was pending.
    if target[key] == record.original then
        target[key] = result
        translated[record.path] = result
    end
end

if SCOPE == "new" then
    scan(function(path, _, value) baseline[path] = value end)
end

local function collect()
    local added = 0
    scan(function(path, keys, value)
        if translated[path] == value or (SCOPE == "new" and baseline[path] == value) or not candidate(value) then return end
        local context = "STRINGS"
        local simple = true
        for _, key in ipairs(keys) do
            if type(key) ~= "string" or not key:match("^[%w_]+$") then simple = false end
            context = context .. "." .. tostring(key)
        end
        if not simple then context = "ENCODED_STRINGS" .. path end
        local identity = path .. "\0" .. value
        local record = {path = path, keys = keys, original = value, context = context}
        if done[identity] ~= nil then
            if done[identity] ~= false then apply(record, done[identity]) end
            return
        end
        if records[identity] == nil then
            if unique_count >= MAX_UNIQUE then return end
            records[identity] = {[path] = record}
            unique_count = unique_count + 1
            push(identity)
            added = added + 1
        end
    end)
    if added > 0 then print("[Auto Korean] Queued " .. added .. " unique strings.") end
end

local function finish_one(original, value)
    done[original] = value
    if value ~= false then
        for _, record in pairs(records[original] or {}) do apply(record, value) end
    end
    records[original] = nil
end

local function failed(batch, reason)
    for _, original in ipairs(batch) do push(original) end
    failures = failures + 1
    wait_ticks = math.min(60, 2 ^ math.min(failures, 6))
    if failures == 1 or failures % 5 == 0 then
        print("[Auto Korean] Local companion unavailable (" .. reason .. "); keeping originals.")
    end
end

local function tick()
    if busy or head > tail then return end
    if wait_ticks > 0 then wait_ticks = wait_ticks - 1; return end
    local batch = {}
    for i = 1, BATCH do
        local original = pop()
        if not original then break end
        batch[#batch + 1] = original
    end
    if #batch == 0 then return end
    local items = {}
    for i, identity in ipairs(batch) do
        local _, record = next(records[identity] or {})
        if not record then failed(batch, "record"); return end
        items[i] = {text = record.original, context = record.context}
    end
    local ok, body = pcall(encode, {items = items})
    if not ok or type(body) ~= "string" then failed(batch, "encode"); return end
    local current_generation = generation
    busy = true
    local handled = false
    local function callback(result, success, status)
        if handled or current_generation ~= generation then return end
        handled = true
        busy = false
        if not success or tonumber(status) ~= 200 or type(result) ~= "string" or #result > 100000 then
            failed(batch, "connection"); return
        end
        local decoded, payload = pcall(decode, result)
        if not decoded or type(payload) ~= "table" or type(payload.results) ~= "table" or #payload.results ~= #batch then
            failed(batch, "response"); return
        end
        failures = 0
        for i, original in ipairs(batch) do
            local item = payload.results[i]
            if type(item) == "table" and item.state == "ready" and type(item.text) == "string"
                and #item.text <= MAX_LEN * 4 and contains_hangul(item.text) then
                finish_one(original, item.text)
            elseif type(item) == "table" and (item.state == "skip" or item.state == "review") then
                finish_one(original, false)
            else
                push(original)
            end
        end
    end
    local sent = pcall(function()
        G.TheSim:QueryServer(URL, callback, "POST", body, 10)
    end)
    if not sent and not handled then
        handled = true
        busy = false
        failed(batch, "API")
    end
    -- Defensive timeout in case the engine never invokes the callback.
    if not handled and active_world then
        active_world:DoTaskInTime(15, function()
            if not handled and current_generation == generation then
                handled = true; busy = false; failed(batch, "timeout")
            end
        end)
    end
end

local function start(world)
    if world == nil or world == active_world then return end
    if G.TheNet and G.TheNet:IsDedicated() then return end
    active_world = world
    generation = generation + 1
    busy, wait_ticks, failures = false, 0, 0
    queue, head, tail = {}, 1, 0
    for original in pairs(records) do push(original) end
    -- Wait for other mods to finish initializing, then rescan slowly for late strings.
    world:DoTaskInTime(2, collect)
    world:DoPeriodicTask(2, tick, 3)
    world:DoPeriodicTask(45, collect, 47)
    print("[Auto Korean] Client translation scheduled.")
end

AddSimPostInit(function() start(G.TheWorld) end)
AddPrefabPostInit("world", function(inst)
    inst:DoTaskInTime(1, function() start(inst) end)
end)
