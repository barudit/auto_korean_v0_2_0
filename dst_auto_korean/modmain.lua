-- DST client-only localization prototype. Original implementation.
-- Inspect registered STRINGS text; do not intercept arbitrary UI/chat code.
local G = GLOBAL
-- DST's mod environment intentionally exposes only selected Lua globals.
-- Resolve all base helpers from GLOBAL rather than inheriting the host environment.
local pcall, type = G.pcall, G.type
local pairs, ipairs, next = G.pairs, G.ipairs, G.next
local tostring, tonumber = G.tostring, G.tonumber
local print, math = G.print, G.math
local ok_json, json = pcall(G.require, "json")
if not ok_json or type(json) ~= "table" then
    print("[Auto Korean] JSON API unavailable; inactive.")
    return
end
local encode = json.encode_compliant or json.encode
local decode = json.decode
if type(encode) ~= "function" or type(decode) ~= "function" then return end

local rimuru_layout_ready=false
local function install_rimuru_layout()
    -- Other mod script paths are registered only after their modmain has loaded.
    if rimuru_layout_ready or type(AddClassPostConstruct)~="function"
        or type(G.TUNING)~="table" or type(G.TUNING.RIMURU_MODNAME)~="string" then return end
    local found,install=pcall(G.require,"autoko_rimuru_layout")
    if found and type(install)=="function" then
        local installed,reason=pcall(install,G,AddClassPostConstruct)
        if installed then rimuru_layout_ready=true
        else print("[Auto Korean] Optional guide layout inactive:",reason)end
    end
end
local tree_layout_ready=false
local function install_tree_layout()
    if tree_layout_ready or type(AddClassPostConstruct)~="function"or type(G.rawget(G,"CONFIGS_TREE"))~="table"then return end
    local found,install=pcall(G.require,"autoko_tree_layout")
    if found and type(install)=="function"then
        local installed,reason=pcall(install,G,AddClassPostConstruct)
        if installed then tree_layout_ready=true else print("[Auto Korean] Optional news layout inactive:",reason)end
    end
end
local function schedule_once(entity,...)
    local schedule=entity.DoStaticTaskInTime or entity.DoTaskInTime
    return schedule(entity,...)
end
local function schedule_repeat(entity,...)
    local schedule=entity.DoStaticPeriodicTask or entity.DoPeriodicTask
    return schedule(entity,...)
end
local image_api
local function install_image_translation()
    if image_api or type(AddClassPostConstruct)~="function"then return end
    local found,install=pcall(G.require,"autoko_images")
    if found and type(install)=="function"then
        local good,result=pcall(install,G,AddClassPostConstruct,encode,decode)
        if good then image_api=result else print("[Auto Korean] Optional image translation inactive:",result)end
    end
end
local CLIENT = {name = "dst_auto_korean", version = "0.5.3"}
local URL = "http://127.0.0.1:18746/v1/lookup"
local SCOPE = GetModConfigData("scope") or "new"
local ENABLE_UI = GetModConfigData("ui") ~= false
local ENABLE_DESCRIBE = GetModConfigData("characters") ~= false
local MAX_SCAN = 300000
local MAX_UNIQUE = 20000
local UI_RESERVE = 256
local MAX_LEN = 4096
local BATCH = 16

local baseline = {}
local review_wait = {}
local recent_numbers,number_cursor={},0
local done = {}      -- context and original -> reviewed translation
local owned_records = {}
local by_name = {}
local translated = {} -- paths this mod has changed, used to avoid double translation
local ui_watch = G.setmetatable({}, {__mode = "k"})
local UI_OWNER = {}
local sleeping={}
local revision=nil
local capture_ui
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
    -- Prioritize labels and recipes, then other registered text namespaces.
    local roots = {"NAMES", "RECIPE_DESC", "ACTIONS"}
    local seen = {NAMES=true, RECIPE_DESC=true, ACTIONS=true, CHARACTERS=true, UI=true}
    if ENABLE_UI then roots[#roots + 1] = "UI" end
    for root, node in pairs(strings) do
        if type(root) == "string" and type(node) == "table" and not seen[root] then
            roots[#roots + 1] = root
        end
    end
    for _, root in ipairs(roots) do
        walk(strings[root], keypath("", root), {root}, 1)
    end
    if ENABLE_DESCRIBE and type(strings.CHARACTERS) == "table" then
        local start = keypath("", "CHARACTERS")
        for character, data in pairs(strings.CHARACTERS) do
            if type(character) == "string" and type(data) == "table" then
                walk(data, keypath(start, character), {"CHARACTERS", character}, 1)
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

local function contains_cjk(s)
    for i = 1, #s - 2 do
        local a, b, c = s:byte(i, i + 2)
        if c >= 128 and c <= 191 then
            if (a == 227 and ((b >= 129 and b <= 131) or b == 135 or (b >= 144 and b <= 191))) or (a >= 228 and a <= 233)
                or (a == 239 and b >= 164 and b <= 171) then return true end
        end
    end
    return false
end
local function candidate(s)
    if #s < 2 or #s > MAX_LEN or (contains_hangul(s) and not contains_cjk(s)) then return false end
    -- Keep renderable placeholders; skip code identifiers, paths and control characters.
    if s:find("\\", 1, true) or s:find("[%z\001-\008\011-\031\127]")
        or s:find("://", 1, true) or (s:find("/", 1, true) and s:match("^[%w_%.%/%-]+$"))
        or s:match("^%s*[%d%p%s]+$") or s:match("^[%w_%-]+%.[%w]+$")
        or s:match("^[%w_%-]+_[%w_%-]+$") then return false end
    local lower = s:lower()
    for _, modifier in ipairs({"ctrl+", "control+", "alt+", "shift+"}) do
        if lower:sub(1, #modifier) == modifier and s:match("^[%w%+%-%s]+$") then return false end
    end
    return s:find("[A-Za-z]") ~= nil or s:find("[\128-\255]") ~= nil
end

local function widget_alive(widget)
    if type(widget) ~= "table" then return false end
    local inst = widget.inst
    if inst and type(inst.IsValid) == "function" then
        local ok, valid = pcall(inst.IsValid, inst)
        return ok and valid == true
    end
    return true
end
local function forget_ui(widget)
    local identity = widget._autoko_identity
    if identity and records[identity] then
        records[identity][widget] = nil
        if next(records[identity]) == nil then records[identity] = nil; unique_count = math.max(0, unique_count - 1) end
    end
    widget._autoko_identity = nil
    ui_watch[widget] = nil
end

-- Text.size already includes the game's language scaling factor.
local function set_pixels(widget, px)
    local loc=G.rawget(G,"LOC")
    local factor=loc and type(loc.GetTextScale)=="function" and loc.GetTextScale() or 1
    if type(factor)~="number" or factor<=0 then factor=1 end
    widget:SetSize(px/factor)
    widget._autoko_applied_size=widget.size
end

local function restore_label(widget)
    local size=widget._autoko_start_size
    if size and widget.size==widget._autoko_applied_size then
        local busy=widget._autoko_busy
        widget._autoko_busy=true
        pcall(set_pixels,widget,size)
        widget._autoko_busy=busy
    end
    widget._autoko_start_size=nil
    widget._autoko_applied_size=nil
    widget._autoko_overflow=nil
    widget._autoko_full_translation=nil
end

local function fit_box(widget,box,value)
    local base=widget.size
    if type(base)~="number" or base<12 or type(widget.SetSize)~="function" or #value>1200 then return false end
    local floor=math.max(12,math.floor(base*.65),math.min(base,box.minimum or 12))
    local size=base
    local compact=value:gsub("%s","")
    for attempt=1,5 do
        if attempt>1 then
            if size<=floor then break end
            size=math.max(floor,math.floor(base*(1-attempt*.08)))
            widget._autoko_start_size=base
            set_pixels(widget,size)
        end
        if box.multi then
            local lines=math.min(24,math.floor(box.lines*base/size))
            box.fn(widget,value,lines,box.width,box.chars,false,false,nil,box.split)
        else
            box.fn(widget,value,box.width,box.chars,false)
        end
        local shown=widget:GetString()
        if type(shown)=="string" and shown:gsub("%s","")==compact then
            widget._autoko_overflow=false
            return true
        end
    end
    -- If the box cannot fit even at the readable minimum, retain every
    -- character instead of leaving the last truncated measurement on screen.
    return false
end

local function fit_label(widget,record,value)
    if widget._autoko_reflow or not record.context or not record.context:match("^CUSTOM_UI%.") then return end
    if type(widget.GetRegionSize)~="function" or type(widget.SetSize)~="function" then return end
    if widget._autoko_box then
        local ok,fit=pcall(fit_box,widget,widget._autoko_box,value)
        if not ok or not fit then
            widget._autoko_base_set(widget,value)
            widget._autoko_overflow=true
        end
        widget._autoko_full_translation=value
        return
    end
    local size=widget._autoko_start_size or widget.size
    if type(size)~="number" or size<14 or not record.original_width then return end
    local limit=record.original_width
    if limit<60 or value:find("\n",1,true) then return end
    local width=widget:GetRegionSize()
    if type(width)~="number" or width<=limit+4 then return end
    widget._autoko_start_size=size
    local next_size=math.max(12,math.floor(size*.75),math.floor(size*limit/width))
    set_pixels(widget,next_size)
    widget._autoko_overflow=widget:GetRegionSize()>limit+4
    widget._autoko_full_translation=value
end

local function apply(record, result)
    if type(result) ~= "string" or #result > MAX_LEN * 4 or not contains_hangul(result) then return end
    if record.widget then
        local widget = record.widget
        if not widget_alive(widget) or widget._autoko_owner ~= UI_OWNER then return end
        if widget._autoko_source ~= record.original then return end
        local ok, current = pcall(widget.GetString, widget)
        if not ok or (current ~= record.original and current ~= widget._autoko_shown) then return end
        if current==widget._autoko_shown and (current==result or widget._autoko_full_translation==result) then return end
        if widget._autoko_start_size then restore_label(widget) end
        widget._autoko_busy = true
        if not record.original_width and type(widget.GetRegionSize)=="function" then
            local measured,w=pcall(widget.GetRegionSize,widget)
            if measured and type(w)=="number"then record.original_width=w end
        end
        local changed = pcall(widget._autoko_base_set, widget, result)
        if changed then pcall(fit_label,widget,record,result) end
        widget._autoko_busy = false
        if changed then
            if type(widget._autoko_reflow)=="function" then pcall(widget._autoko_reflow,result) end
            local valid,shown=pcall(widget.GetString,widget)
            widget._autoko_shown=valid and shown or result
        end
        return
    end
    local target = G.STRINGS
    for i = 1, #record.keys - 1 do
        if type(target) ~= "table" then return end
        target = target[record.keys[i]]
    end
    if type(target) ~= "table" then return end
    local key = record.keys[#record.keys]
    -- Never overwrite strings changed by another mod while translation was pending.
    if target[key] == record.original or target[key] == translated[record.path] then
        target[key] = result
        translated[record.path] = result
        owned_records[record.path] = record
    end
end

-- Read visible Text widgets as data; never execute or rewrite another mod's code.
local function ui_context(widget)
    if type(widget.SetEditing) == "function" then return nil end
    local parts, node = {}, widget
    for _ = 1, 10 do
        if type(node) ~= "table" then break end
        if node.shown == false then return nil end
        local name = tostring(node.name or "widget")
        local lower = name:lower()
        if lower=="followtext"then
            if not ENABLE_DESCRIBE then return nil end
            local target=node.target
            local talker=target and target.components and target.components.talker
            if not talker or talker._autoko_game_speech~=true or type(target.prefab)~="string"then return nil end
            local stem="DIALOGUE."..target.prefab:upper():gsub("[^%w_]","_")
            if type(talker._autoko_examine)=="string"then return stem..".DESCRIBE."..talker._autoko_examine end
            return stem..".NATIVE_TALKER"
        end
        for _, denied in ipairs({"chat", "console", "textedit", "textentry", "textbox", "playername", "playerbadge", "netplayer"}) do
            if lower:find(denied, 1, true) then return nil end
        end
        parts[#parts + 1] = name:gsub("[^%w_]", "_"):sub(1, 48)
        node = node.parent
    end
    return "CUSTOM_UI." .. G.table.concat(parts, ".")
end
capture_ui = function(widget, source)
    if not ENABLE_UI or not active_world or type(source) ~= "string" or not candidate(source) then return end
    if not widget_alive(widget) or widget._autoko_owner ~= UI_OWNER then return end
    local context = ui_context(widget)
    if not context then return end
    if context:sub(1,9)=="DIALOGUE."and not widget._autoko_reflow and type(widget.SetMultilineTruncatedString)=="function"then
        widget._autoko_reflow=function(value)
            local self=widget
            local busy=self._autoko_busy;self._autoko_busy=true
            local good=pcall(self.SetMultilineTruncatedString,self,value,10,500)
            local shown=self:GetString()
            self._autoko_speech_wrap_ok=good and shown:gsub("%s","")==value:gsub("%s","")
            if not self._autoko_speech_wrap_ok then
                if self.ResetRegionSize then self:ResetRegionSize()end
                self._autoko_base_set(self,value)
            end
            self._autoko_full_translation=value;self._autoko_busy=busy
        end
    end
    local identity = "UI\0" .. context .. "\0" .. source
    local previous = widget._autoko_identity
    if previous and previous ~= identity and records[previous] then
        records[previous][widget] = nil
        if next(records[previous]) == nil then records[previous] = nil; unique_count = math.max(0, unique_count - 1) end
    end
    widget._autoko_identity = identity
    local record = {widget = widget, original = source, context = context, priority = true}
    widget._autoko_source = source
    if type(done[identity]) == "string" then apply(record, done[identity]); return end
    if records[identity] == nil then
        if unique_count >= MAX_UNIQUE then return end
        records[identity] = {}
        unique_count = unique_count + 1
        head = head - 1; queue[head] = identity
    end
    records[identity][widget] = records[identity][widget] or record
end
-- Native truncation writes directly to TextWidget. Capture the full input once,
-- not each recursive line rendered by SetMultilineTruncatedString_Impl.
local function watch_box(widget,method,multi,auto)
    local base=widget[method]
    if type(base)~="function" then return end
    widget[method]=function(self,value,...)
        if self._autoko_busy or not ENABLE_UI or self._autoko_reflow or type(self.SetEditing)=="function" then
            return base(self,value,...)
        end
        restore_label(self)
        self._autoko_box=nil
        self._autoko_busy=true
        local ok,ret=pcall(base,self,value,...)
        self._autoko_busy=false
        if not ok then G.error(ret,0) end
        self._autoko_source,self._autoko_shown=value,nil
        if type(value)~="string" or not candidate(value) then return ret end
        local first,second,third,ellipses,shrink,minimum,split=...
        local width=multi and second or first
        local lines=multi and first or 1
        local chars=second
        if multi then chars=third end
        if auto then chars=nil end
        if multi and second==nil then width=nil end
        if type(lines)=="number" and lines>=1 and lines<=24
            and (type(width)=="number" and width>0 or multi and type(width)=="table")
            and (chars==nil or type(chars)=="number") then
            self._autoko_box={fn=auto and self.SetTruncatedString or base,multi=multi,width=width,lines=lines,chars=chars,
                minimum=type(minimum)=="number" and minimum or nil,split=split}
        end
        self._autoko_shown=self:GetString()
        capture_ui(self,value)
        return ret
    end
end
local function watch_ui(widget)
    if not widget_alive(widget) or type(widget.SetString) ~= "function" or type(widget.GetString) ~= "function" then return end
    ui_watch[widget] = true
    if widget._autoko_owner == UI_OWNER then return end
    local original = widget._autoko_base_set or widget.SetString
    widget._autoko_base_set, widget._autoko_owner = original, UI_OWNER
    watch_box(widget,"SetTruncatedString",false)
    watch_box(widget,"SetMultilineTruncatedString",true)
    if type(widget.SetTruncatedString)=="function" then watch_box(widget,"SetAutoSizingString",false,true) end
    widget.SetString = function(self, value)
        if not self._autoko_busy then
            restore_label(self)
            self._autoko_box=nil
        end
        local result = original(self, value)
        if not self._autoko_busy then
            self._autoko_source, self._autoko_shown = value, nil
            capture_ui(self, value)
        end
        return result
    end
end
-- Distinguish scripted native speech from player-authored chat before the Text setter runs.
if type(AddComponentPostInit)=="function"then
    -- Track only the prefab of a recent examine action. Do not keep player names,
    -- input events, chat text, or a reference to the target entity.
    local recent=G.setmetatable({},{__mode="k"})
    local function remember(controller,action)
        local actor=controller.inst
        if type(actor)~="table" then return end
        recent[actor]=nil
        if type(action)~="table" or type(action.action)~="table" or action.action.id~="LOOKAT" then return end
        local target=action.target or action.invobject
        if type(target)~="table" or type(target.prefab)~="string" or #target.prefab>96 then return end
        if not target.prefab:match("^[%w_]+$") then return end
        if target.HasTag and target:HasTag("player")then return end
        local clock=G.rawget(G,"GetTime")
        if type(clock)=="function"then recent[actor]={key=target.prefab:upper(),time=clock(),world=active_world}end
    end
    AddComponentPostInit("playercontroller",function(controller)
        local original=controller.DoAction
        if type(original)~="function"or controller._autoko_observe then return end
        controller._autoko_observe=true
        controller.DoAction=function(self,action,...)
            pcall(remember,self,action)
            return original(self,action,...)
        end
    end)
    local function inspection(talker)
        local actor=talker.inst
        if type(actor)~="table"then return end
        local event=recent[actor]
        recent[actor]=nil
        if not event or not active_world or event.world~=active_world or not talker._autoko_game_speech then return end
        local elapsed=G.GetTime()-event.time
        if elapsed>=0 and elapsed<=2.5 then return event.key end
    end
    AddComponentPostInit("talker",function(talker)
        local original=talker.Say
        if type(original)~="function"or talker._autoko_speech_hook then return end
        talker._autoko_speech_hook=true
        talker.Say=function(self,script,duration,noanim,force,nobroadcast,colour,filter,author,...)
            local authored=type(author)=="string"and author~=""
            self._autoko_game_speech=not authored and(filter==nil or filter==G.TEXT_FILTER_CTX_GAME or filter==G.TEXT_FILTER_CTX_UNKNOWN)
            local ok,key=pcall(inspection,self)
            self._autoko_examine=(ok and key)or nil
            return original(self,script,duration,noanim,force,nobroadcast,colour,filter,author,...)
        end
    end)
end
local function discover_ui()
    local seen, count = {}, 0
    local function walk(node, depth)
        if type(node) ~= "table" or seen[node] or depth > 24 or count >= 3000 then return end
        seen[node], count = true, count + 1
        watch_ui(node)
        if image_api then image_api.observe(node)end
        if type(node.children) == "table" then
            for key, value in pairs(node.children) do
                local child = type(key) == "table" and key or value
                walk(child, depth + 1)
            end
        end
    end
    local player = G.ThePlayer
    if player then walk(player.HUD, 1) end
    if G.TheFrontEnd and type(G.TheFrontEnd.GetActiveScreen) == "function" then
        local ok, screen = pcall(G.TheFrontEnd.GetActiveScreen, G.TheFrontEnd)
        if ok then walk(screen, 1) end
    end
end
if ENABLE_UI and type(AddClassPostConstruct) == "function" then
    install_image_translation()
    AddClassPostConstruct("widgets/text", watch_ui)
end

if SCOPE == "new" then
    scan(function(path, _, value) baseline[path] = value end)
end

local function collect()
    local added = 0
    scan(function(path, keys, value)
        if translated[path]==value then
            local owner=owned_records[path]
            if not owner then return end
            local id=path.."\0"..owner.original
            if done[id]~=nil and not review_wait[id] then return end
            value=owner.original
        end
        if (SCOPE == "new" and baseline[path] == value) or not candidate(value) then return end
        local context = "STRINGS"
        local simple = true
        for _, key in ipairs(keys) do
            if type(key) ~= "string" or not key:match("^[%w_]+$") then simple = false end
            context = context .. "." .. tostring(key)
        end
        if not simple then context = "ENCODED_STRINGS" .. path end
        local identity = path .. "\0" .. value
        local record = {path = path, keys = keys, original = value, context = context}
        if done[identity] == false and review_wait[identity] then
            review_wait[identity] = review_wait[identity] - 1
            if review_wait[identity] <= 0 then
                done[identity], review_wait[identity] = nil, nil
            end
        end
        if done[identity] ~= nil then
            if done[identity] ~= false then apply(record, done[identity]) end
            return
        end
        if records[identity] == nil then
            if unique_count >= MAX_UNIQUE - UI_RESERVE then return end
            records[identity] = {[path] = record}
            if keys[1] == "NAMES" then by_name[keys[2]] = identity end
            unique_count = unique_count + 1
            push(identity)
            added = added + 1
        end
    end)
    if ENABLE_UI then
        discover_ui()
        for widget in pairs(ui_watch) do
            if not widget_alive(widget) or widget._autoko_owner ~= UI_OWNER then
                forget_ui(widget)
            else
                local ok, value = pcall(widget.GetString, widget)
                if ok then
                    if value == widget._autoko_shown then value = widget._autoko_source end
                    capture_ui(widget, value)
                else forget_ui(widget) end
            end
        end
    end
    if added > 0 then print("[Auto Korean] Queued " .. added .. " unique strings.") end
end

local function finish_one(original, value, retry_review)
    done[original] = value
    if retry_review then review_wait[original] = 3 end
    if value ~= false then
        for _, record in pairs(records[original] or {}) do apply(record, value) end
    end
    if records[original] then unique_count = math.max(0, unique_count - 1) end
    records[original] = nil
end

local function failed(batch, reason)
    for _, original in ipairs(batch) do push(original) end
    failures = failures + 1
    wait_ticks = math.ceil(2.5 * math.min(60, 2 ^ math.min(failures, 6)))
    if failures == 1 or failures % 5 == 0 then
        print("[Auto Korean] Local companion unavailable (" .. reason .. "); keeping originals.")
    end
end

local function prioritize_visible()
    local function mark(entity)
        if type(entity) ~= "table" or type(entity.prefab) ~= "string" then return end
        local identity = by_name[entity.prefab:upper()]
        local _, record = next(records[identity] or {})
        if record and not record.priority then
            record.priority = true
            head = head - 1; queue[head] = identity
        end
    end
    pcall(function()
        if G.TheInput then mark(G.TheInput:GetWorldEntityUnderMouse()) end
        local player = G.ThePlayer
        local inventory = player and player.replica and player.replica.inventory
        if inventory then
            for _, entity in pairs(inventory:GetItems() or {}) do mark(entity) end
            for _, entity in pairs(inventory:GetEquips() or {}) do mark(entity) end
            mark(inventory:GetActiveItem())
        end
    end)
end

local function retry_later(identity,seconds)
    local world,token,bucket=active_world,generation,records[identity]
    if not world or not bucket or sleeping[identity]==bucket then return end
    sleeping[identity]=bucket
    schedule_once(world,seconds,function()
        if token~=generation or sleeping[identity]~=bucket then return end
        sleeping[identity]=nil
        if records[identity]~=bucket or not next(bucket)then return end
        local urgent=false
        for _,record in pairs(bucket)do
            if record.priority and (not record.widget or widget_alive(record.widget))then urgent=true;break end
        end
        if urgent then head=head-1;queue[head]=identity else push(identity)end
    end)
end

local function tick()
    if busy or head > tail then return end
    if wait_ticks > 0 then wait_ticks = wait_ticks - 1; return end
    prioritize_visible()
    local batch, included = {}, {}
    while #batch < BATCH do
        local original = pop()
        if not original then break end
        if records[original] and sleeping[original]~=records[original] and next(records[original]) and not included[original] then
            included[original] = true; batch[#batch + 1] = original
        end
    end
    if #batch == 0 then return end
    local items = {}
    for i, identity in ipairs(batch) do
        local _, record = next(records[identity] or {})
        if not record then failed(batch, "record"); return end
        items[i] = {text = record.original, context = record.context, priority = record.priority == true}
    end
    local ok, body = pcall(encode, {items = items, client = CLIENT})
    if not ok or type(body) ~= "string" then failed(batch, "encode"); return end
    local current_generation = generation
    busy = true
    local handled = false
    local function callback(result, success, status)
        if handled or current_generation ~= generation then return end
        handled = true
        busy = false
        if not success or tonumber(status) ~= 200 or type(result) ~= "string" or #result > 1024 * 1024 then
            failed(batch, "http=" .. tostring(status) .. ", success=" .. tostring(success) .. ", body=" .. type(result)); return
        end
        local decoded, payload = pcall(decode, result)
        if not decoded or type(payload) ~= "table" or type(payload.results) ~= "table" or #payload.results ~= #batch then
            failed(batch, "response"); return
        end
        failures = 0
        local front_budget = 8
        local function retry(identity)
            local urgent = false
            for _, record in pairs(records[identity] or {}) do
                if record.widget and record.priority and widget_alive(record.widget) then urgent = true; break end
            end
            if urgent and front_budget > 0 then
                head = head - 1; queue[head] = identity; front_budget = front_budget - 1
            else push(identity) end
        end
        for i, original in ipairs(batch) do
            local item = payload.results[i]
            if type(item) == "table" and item.state == "ready" and type(item.text) == "string"
                and #item.text <= MAX_LEN * 4 and contains_hangul(item.text) then
                if item.refresh_pending then
                    for _, record in pairs(records[original] or {}) do apply(record, item.text) end
                    if type(item.retry_seconds)=="number"then
                        retry_later(original,math.max(.25,math.min(3,item.retry_seconds)))
                    else retry(original)end
                else
                    if item.numeric_form==true and original:sub(1,3)=="UI\0" then
                        number_cursor=number_cursor%256+1
                        local old=recent_numbers[number_cursor]
                        if old and old~=original then done[old]=nil end
                        recent_numbers[number_cursor]=original
                    end
                    finish_one(original, item.text)
                end
            elseif type(item) == "table" and (item.state == "skip" or item.state == "review") then
                if item.state=="review"and type(item.text)=="string"and contains_hangul(item.text)then
                    for _,record in pairs(records[original]or{})do apply(record,item.text)end
                end
                finish_one(original, false, item.state == "review")
            else
                if type(item) == "table" and type(item.text) == "string" then
                    for _, record in pairs(records[original] or {}) do apply(record, item.text) end
                end
                retry(original)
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
        schedule_once(active_world,15,function()
            if not handled and current_generation == generation then
                handled = true; busy = false; failed(batch, "timeout")
            end
        end)
    end
end

local function heartbeat()
    local token=generation
    -- Counts only. Do not transmit label contents or widget references for diagnostics.
    local fitted,overflow=0,0
    for widget in pairs(ui_watch) do
        if widget_alive(widget) and widget._autoko_overflow~=nil and ui_context(widget) then
            if widget._autoko_overflow then overflow=overflow+1
            elseif widget._autoko_start_size or widget._autoko_box then fitted=fitted+1 end
        end
    end
    CLIENT.layout={fit=fitted,overflow=overflow}
    local ok, body = pcall(encode, {heartbeat = true, client = CLIENT})
    if not ok or type(body) ~= "string" then return end
    pcall(function()
        G.TheSim:QueryServer(URL, function(raw, success, status)
            if token~=generation or not success or tonumber(status)~=200 or type(raw)~="string" or #raw>4096 then return end
            local valid,payload=pcall(decode,raw)
            if not valid or type(payload)~="table" or type(payload.revision)~="string" or #payload.revision~=24 then return end
            if revision and revision~=payload.revision then
                -- Keep displayed Korean while the next scan rechecks only translations we own.
                done,review_wait={},{}
                recent_numbers,number_cursor={},0
                if image_api and image_api.invalidate then image_api.invalidate() end
            end
            revision=payload.revision
        end, "POST", body, 10)
    end)
end
local function reuse_base_item_prefixes()
    -- Context-specific wet item adjectives from the user's existing Korean base.
    local values={CLOTHING={"Soaked","축축한"},DESICCANT={"Damp","눅눅한"},
        DESICCANT_FULL={"Saturated","포화된"},FOOD={"Soggy","눅눅한"},
        FUEL={"Water-Logged","물기있는"},GENERIC={"Wet","물 묻은"},
        POUCH={"Soggy","축축한"},RABBITHOLE={"Collapsed","무너진"},
        TOOL={"Slippery","미끄러운"},WETGOOP={"Very","질척한"}}
    local target=G.STRINGS and G.STRINGS.WET_PREFIX
    if type(target)~="table"then return end
    for key,pair in pairs(values)do if target[key]==pair[1]then target[key]=pair[2]end end
end
local function prefer_native_korean()
    -- Use the installed mod's own locale API, preserving unrelated configuration.
    local manager = G.ModManager
    if not manager or type(manager.GetMod) ~= "function" then return end
    local ok, mod = pcall(manager.GetMod, manager, "workshop-3721602498")
    if not ok or type(mod) ~= "table" then return end
    local loaded, locale = pcall(G.require, "suigintou/i18n")
    if not loaded or type(locale) ~= "table" or type(locale.SetConfigReader) ~= "function"
        or type(locale.Table) ~= "function" then return end
    -- The native language resolver gives TUNING precedence over its config reader.
    -- Refresh cached text-only tables too: widgets may capture them before world init.
    local text_modules = {"suigintou/blackwing_text", "suigintou/dragonwhip/strings", "suigintou/alice_game/strings"}
    local cached_text = {}
    for _, name in ipairs(text_modules) do
        local found, factory = pcall(G.require, name)
        if found and type(factory) == "function" then
            local valid, values = pcall(factory)
            if valid and type(values) == "table" then cached_text[name] = {factory, values} end
        end
    end
    if type(G.TUNING) == "table" then G.TUNING.SUIGINTOU_LANGUAGE = "ko" end
    local function copy_text(target, source)
        for key, value in pairs(source) do
            if type(value) == "string" then target[key] = value
            elseif type(value) == "table" then
                if type(target[key]) ~= "table" then target[key] = {} end
                copy_text(target[key], value)
            end
        end
    end
    local original_reader = mod.GetModConfigData
    locale.SetConfigReader(function(key, ...)
        if key == "language" then return "ko" end
        if type(original_reader) == "function" then return original_reader(key, ...) end
    end)
    for _, record in pairs(cached_text) do
        local valid, values = pcall(record[1])
        if valid and type(values) == "table" and values ~= record[2] then copy_text(record[2], values) end
    end
    local good, reviewed = pcall(G.require, "autoko_suigintou_reviewed")
    if good and type(reviewed) == "table" then
        for path, target in pairs(reviewed.paths or reviewed) do
            local parent, key = path:match("^(.*)%.([^.]*)$")
            if parent and type(target) == "string" then
                local valid, node = pcall(locale.Table, parent)
                if valid and type(node) == "table" then node[tonumber(key) or key] = target end
            end
        end
    end
    if good and type(reviewed) == "table" and type(reviewed.exact) == "table"
        and type(locale.Localize) == "function" and not locale._autoko_localize then
        local original = locale.Localize
        local exact = reviewed.exact
        locale.Localize = function(source, english, language)
            if (language or locale.GetLanguage()) == "ko" then
                if type(source) == "string" and exact[source] then return exact[source] end
                if type(english) == "string" and exact[english] then return exact[english] end
            end
            return original(source, english, language)
        end
        locale._autoko_localize = true
    end
    local found_layout, layout = pcall(G.require, "suigintou/localized_text")
    if found_layout and type(layout) == "table" and type(layout.Fit) == "function" and not layout._autoko_fit then
        local original_fit = layout.Fit
        layout.Fit = function(widget, text, width, height, size, minimum)
            if locale.GetLanguage() ~= "ko" then return original_fit(widget, text, width, height, size, minimum) end
            for font_size = size, minimum or size, -1 do
                widget:SetSize(font_size)
                if widget:SetMultilineTruncatedString_Impl(text, math.max(1, math.floor(height / (font_size + 2))), width, nil, true) then break end
            end
            widget:SetRegionSize(width, height)
        end
        layout._autoko_fit = true
    end
    for category, namespace in pairs({names="NAMES", recipe_desc="RECIPE_DESC"}) do
        local valid, values = pcall(locale.Table, category)
        local target = G.STRINGS and G.STRINGS[namespace]
        if valid and type(values) == "table" and type(target) == "table" then
            for key, value in pairs(values) do
                if type(value) == "string" and contains_hangul(value)
                    and type(target[key]) == "string" and not contains_hangul(target[key]) then target[key] = value end
            end
        end
    end
    if good and type(reviewed.names) == "table" and G.STRINGS and G.STRINGS.NAMES then
        for key,value in pairs(reviewed.names) do
            local current=G.STRINGS.NAMES[key]
            if type(current)=="string" and not contains_hangul(current) then G.STRINGS.NAMES[key]=value end
        end
    end
    print("[Auto Korean] Existing Suigintou Korean locale connected.")
end
local function start(world)
    if world == nil or world == active_world then return end
    if G.TheNet and G.TheNet:IsDedicated() then return end
    if ENABLE_UI then install_rimuru_layout();install_tree_layout()end
    reuse_base_item_prefixes()
    prefer_native_korean()
    -- A new world session rereads original text and refreshes machine drafts.
    for path, record in pairs(owned_records) do
        local target = G.STRINGS
        for i = 1, #record.keys - 1 do target = type(target) == "table" and target[record.keys[i]] or nil end
        local key = record.keys[#record.keys]
        if type(target) == "table" and target[key] == translated[path] then target[key] = record.original end
    end
    done, review_wait, translated, owned_records = {}, {}, {}, {}
    recent_numbers,number_cursor={},0
    records, by_name, unique_count = {}, {}, 0
    sleeping={}
    revision=nil
    active_world = world
    generation = generation + 1
    if image_api then image_api.start(world,URL,CLIENT)end
    busy, wait_ticks, failures = false, 0, 0
    queue, head, tail = {}, 1, 0
    for original in pairs(records) do push(original) end
    -- Wait for other mods to finish initializing, then rescan slowly for late strings.
    schedule_once(world,1,heartbeat)
    schedule_repeat(world,30,heartbeat,31)
    schedule_once(world,0.4,collect)
    schedule_repeat(world,0.1,tick,0.5)
    schedule_repeat(world,2,collect,4)
    print("[Auto Korean] Client translation scheduled.")
end

AddSimPostInit(function() start(G.TheWorld) end)
AddPrefabPostInit("world", function(inst)
    schedule_once(inst,1,function()start(inst)end)
end)
