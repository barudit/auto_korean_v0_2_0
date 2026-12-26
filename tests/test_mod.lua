-- Standalone mock harness (not a DST runtime test).
local captured, callback, response
local post_init, prefab_init
local scheduled, periodic = {}, {}
local options = {scope = "new", ui = true, characters = true}
local world = {}
function world:DoTaskInTime(delay, fn) scheduled[#scheduled + 1] = {delay, fn} end
function world:DoPeriodicTask(period, fn, start) periodic[period] = fn end
function GetModConfigData(name) return options[name] end
function AddSimPostInit(fn) post_init = fn end
function AddPrefabPostInit(name, fn) prefab_init = fn end
local mock_json = {
    encode = function(payload) captured = payload.items; return "mock-json-request" end,
    decode = function(_) return response end,
}
GLOBAL = {
    require = function(_) return mock_json end,
    STRINGS = {
        NAMES = {BASE = "Base Name", LOCAL = "기존 한글"},
        RECIPE_DESC = {}, ACTIONS = {}, UI = {},
        CHARACTERS = {MOCK = {DESCRIBE = {}}},
    },
    TheWorld = world,
    TheNet = {IsDedicated = function() return false end},
    TheSim = {QueryServer = function(self, url, cb, method, body, timeout)
        assert(url == "http://127.0.0.1:18746/v1/lookup")
        assert(method == "POST" and body == "mock-json-request" and timeout == 10)
        callback = cb
    end},
}
dofile("dst_auto_korean/modmain.lua")
local s = GLOBAL.STRINGS
s.NAMES.NEW = "Crystal Lantern"
s.NAMES.DUPLICATE = "Crystal Lantern"
s.NAMES.FORMAT = "Use %s"
s.NAMES.CODE = "a_key"
s.UI.MOCK_LABEL = "Moonlit Workshop"
s.CHARACTERS.MOCK.DESCRIBE.X = "A lamp for the cold night."
post_init()
assert(periodic[2] and periodic[45])
for _, job in ipairs(scheduled) do if job[1] == 2 then job[2]() end end
periodic[2]()
assert(#captured == 4)
local translations = {
    ["Crystal Lantern"] = "수정 등불",
    ["Moonlit Workshop"] = "달빛 작업장",
    ["A lamp for the cold night."] = "추운 밤을 위한 등불.",
}
response = {results = {}}
for i, item in ipairs(captured) do
    local text = item.text
    assert(type(item.context) == "string" and item.context:find("STRINGS", 1, true))
    assert(translations[text], "Unexpected source: " .. text)
    response.results[i] = {state = "ready", text = translations[text]}
end
-- Concurrent change must be preserved.
s.NAMES.DUPLICATE = "Changed elsewhere"
callback("mock-response", true, 200)
assert(s.NAMES.NEW == "수정 등불")
assert(s.NAMES.DUPLICATE == "Changed elsewhere")
assert(s.NAMES.BASE == "Base Name" and s.NAMES.LOCAL == "기존 한글")
assert(s.NAMES.FORMAT == "Use %s" and s.NAMES.CODE == "a_key")
assert(s.UI.MOCK_LABEL == "달빛 작업장")
assert(s.CHARACTERS.MOCK.DESCRIBE.X == "추운 밤을 위한 등불.")
periodic[45]()
periodic[2]()
assert(#captured == 1 and captured[1].text == "Changed elsewhere")
callback("", false, 0)
assert(s.NAMES.DUPLICATE == "Changed elsewhere")
periodic[2](); periodic[2](); periodic[2]()
response = {results = {{state = "review"}}}
callback("mock-response", true, 200)
assert(s.NAMES.DUPLICATE == "Changed elsewhere")
print("Lua mock integration passed.")
