local strings = GLOBAL.STRINGS
strings.NAMES.AUTO_KOREAN_SMOKE_1 = "Crystal Lantern"
strings.RECIPE_DESC.AUTO_KOREAN_SMOKE_1 = "A lamp for the cold night."
strings.NAMES.AUTO_KOREAN_SMOKE_2 = "Moonlit Workshop"
AddSimPostInit(function()
    local world = GLOBAL.TheWorld
    if world then
        world:DoTaskInTime(25, function()
            print("[Auto Korean Smoke Test] NAMES: " .. tostring(strings.NAMES.AUTO_KOREAN_SMOKE_1))
            print("[Auto Korean Smoke Test] RECIPE_DESC: " .. tostring(strings.RECIPE_DESC.AUTO_KOREAN_SMOKE_1))
            print("[Auto Korean Smoke Test] NAMES: " .. tostring(strings.NAMES.AUTO_KOREAN_SMOKE_2))
        end)
    end
end)
