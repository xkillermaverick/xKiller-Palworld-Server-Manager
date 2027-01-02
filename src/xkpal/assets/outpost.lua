-- xKiller Outpost: writes down what players say to everybody, so that the app can answer them in the chat.
-- It changes nothing in the game. The app takes it out again under Rules, "Hear the chat".

api_version = "1.3.0.0"

local notes = "sapp\\outpost.txt"

-- One line for the file. A tab or a new line in it would become something else.
local function plain(text)
    return (tostring(text or ""):gsub("[%c]", " "))
end

function OnScriptLoad()
    register_callback(cb["EVENT_CHAT"], "OnChat")
end

function OnScriptUnload() end

-- The kind is 0 for everybody, 1 for the team and 2 for a vehicle. Older versions of SAPP do not tell it.
function OnChat(player, message, kind)
    if kind == nil or tonumber(kind) == 0 then
        local file = io.open(notes, "a")
        if file then
            file:write(plain(get_var(player, "$name")), "\t", plain(message), "\n")
            file:close()
        end
    end
    return true
end
