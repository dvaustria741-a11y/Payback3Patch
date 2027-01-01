local suppliedSettings = nil
local players = game:GetService("Players")
local runService = game:GetService("RunService")
local httpService = game:GetService("HttpService")
local input = game:GetService("UserInputService")
local player = players.LocalPlayer
local owner = player:WaitForChild("PlayerGui")
local gameModules = game:GetService("ReplicatedStorage"):WaitForChild("KnightFork", 20)
if not gameModules then return end

local matchRules = require(gameModules:WaitForChild("MatchRules"))
local chessRules = require(gameModules:WaitForChild("Rules"))
local gameEngine = require(gameModules:WaitForChild("ChessBot"))
local renderArrows = require(gameModules:WaitForChild("BoardArrows"))
local library = assert(loadstring(game:HttpGet("https://raw.githubusercontent.com/Toluwer/Reborn/main/src/Reborn.luau?t=" .. DateTime.now().UnixTimestampMillis)))()
local settings = {
    suggestions = true, autoplay = false, spokenMoves = false, arrows = true, yourTurn = true, autoExecute = false,
    engine = input.TouchEnabled and not input.KeyboardEnabled and "Online Stockfish" or "Stockfish",
    strength = "Maximum", elo = 2000, thinkTime = 700, thinking = "Fixed", onlineDepth = 18,
    humanTiming = false, speechVolume = 80, predictReply = false, replyColor = "#3b82f6",
}
local settingsPath = "phonk-chess.json"
if type(suppliedSettings) == "table" then
    for key, default in pairs(settings) do
        if type(suppliedSettings[key]) == type(default) then settings[key] = suppliedSettings[key] end
    end
end
if type(readfile) == "function" then
    local ok, data = pcall(function() return httpService:JSONDecode(readfile(settingsPath)) end)
    if ok and type(data) == "table" then
        local oldNames = {suggestions = "Enabled", autoplay = "AutoPlay", arrows = "Arrows", yourTurn = "YourTurn", elo = "Elo", thinkTime = "ThinkTime", thinking = "ThinkingMode", humanTiming = "AdaptivePacing"}
        for key, default in pairs(settings) do
            local value = data[key]
            if value == nil and oldNames[key] then value = data[oldNames[key]] end
            if type(value) == type(default) then settings[key] = value end
        end
        if data.Full == false and data.strength == nil then settings.strength = "Custom" end
    end
end
if not table.find({"Stockfish", "Online Stockfish", "Game engine"}, settings.engine) then settings.engine = "Game engine" end
if not table.find({"Maximum", "Custom", "My rating"}, settings.strength) or settings.engine ~= "Stockfish" then settings.strength = "Maximum" end
if settings.thinking == "Adaptive" then settings.thinking = "Clock budget" end
if settings.thinking ~= "Clock budget" then settings.thinking = "Fixed" end
settings.thinkTime = math.clamp(settings.thinkTime, 100, 3000)
settings.onlineDepth = math.clamp(settings.onlineDepth, 6, 18)
settings.speechVolume = math.clamp(settings.speechVolume, 0, 100)

local state = {running = true, runId = httpService:GenerateGUID(false), generation = 0, engineMin = 1320, engineMax = 3190}
local connections, controls = {}, {}
local displayedText = {}
local resolved, window, timingSection
local arrows = {}
local replyArrows = {}
local speech = {generation = 0}
local refreshEngine, invalidate, unload, queueReload

local function connect(signal, callback)
    local connection = signal:Connect(callback)
    connections[#connections + 1] = connection
    return connection
end

local function save()
    if type(writefile) == "function" then pcall(writefile, settingsPath, httpService:JSONEncode(settings)) end
end

local function setText(name, value)
    local control = controls[name]
    value = tostring(value)
    if control and displayedText[name] ~= value then
        displayedText[name] = value
        control:Set(value)
        control:SetVisible(value ~= "")
    end
end

local function upvalues(callback)
    if type(debug.getupvalues) == "function" then
        local ok, values = pcall(debug.getupvalues, callback)
        if ok and type(values) == "table" then return values end
    end
    local values = {}
    for index = 1, 180 do
        local ok, value = pcall(debug.getupvalue, callback, index)
        if not ok then break end
        if value ~= nil then values[index] = value end
    end
    return values
end

local function isPosition(value)
    return type(value) == "table" and type(value.pos) == "table"
        and (value.side == "w" or value.side == "b") and type(value.ply) == "number"
end

local function resolveBoard()
    if type(getconnections) ~= "function" then return nil end
    local geometry, selected
    for _, connection in ipairs(getconnections(runService.PreRender)) do
        if type(connection.Function) ~= "function" then continue end
        for _, callback in pairs(upvalues(connection.Function)) do
            if type(callback) ~= "function" then continue end
            local found = {callback = callback}
            for index, value in pairs(upvalues(callback)) do
                if isPosition(value) then found.position = index
                elseif type(value) == "table" then
                    if type(value.submit) == "function" and type(value.poll) == "function" then found.menu = index end
                    if type(value.choose) == "function" and type(value.canPlay) == "function" then found.board = index end
                    if type(value.point) == "function" and type(value.uv) == "function" then found.geometry = index; geometry = value end
                end
            end
            if found.position and found.menu and found.board then selected = found end
            if selected and geometry then selected.geometryValue = geometry; return selected end
        end
    end
    return selected
end

local function readBoard()
    if not resolved and os.clock() >= (state.resolveAt or 0) then
        resolved = resolveBoard()
        state.resolveAt = os.clock() + 1
    end
    if not resolved then return nil end
    local values = upvalues(resolved.callback)
    local position = values[resolved.position]
    local menu, board = values[resolved.menu], values[resolved.board]
    if not isPosition(position) or type(menu) ~= "table" or type(board) ~= "table" then resolved = nil; return nil end
    local geometry = resolved.geometry and values[resolved.geometry] or resolved.geometryValue
    if not geometry then resolved = nil end
    return {position = position, menu = menu, board = board, geometry = geometry, match = menu.match}
end

local function boardGui()
    local gui = player:FindFirstChildOfClass("PlayerGui")
    local fork = gui and gui:FindFirstChild("ForkStudy")
    local backdrop = fork and fork:FindFirstChild("Backdrop")
    local stage = backdrop and backdrop:FindFirstChild("Stage")
    return fork, stage and stage:FindFirstChild("HitArea")
end

local function toFen(position)
    local rows = {}
    for rank = 8, 1, -1 do
        local row, empty = "", 0
        for file = 1, 8 do
            local code = position.pos[string.char(96 + file) .. rank]
            if code then
                if empty > 0 then row ..= empty; empty = 0 end
                local letter = code:sub(2)
                row ..= code:sub(1, 1) == "w" and letter:upper() or letter
            else empty += 1 end
        end
        if empty > 0 then row ..= empty end
        rows[#rows + 1] = row
    end
    local rights = position.rights and position.rights ~= "" and position.rights or "-"
    local ep = position.ep and position.ep ~= "" and position.ep or "-"
    return table.concat(rows, "/") .. " " .. position.side .. " " .. rights .. " " .. ep
        .. " " .. math.floor(tonumber(position.half) or 0) .. " " .. (math.floor(position.ply / 2) + 1)
end

local function legalMove(position, move)
    if type(move) ~= "string" or not move:match("^[a-h][1-8][a-h][1-8][qrbn]?$") then return false end
    local from, to = move:sub(1, 2), move:sub(3, 4)
    local piece = position.pos[from]
    if not piece or piece:sub(1, 1) ~= position.side then return false end
    local promotion = piece:sub(2) == "p" and (to:sub(2) == "1" or to:sub(2) == "8")
    if promotion ~= (#move == 5) then return false end
    return matchRules.moves(position, from)[to] ~= nil
end

local function snapshot()
    local core = readBoard()
    local fork, hit = boardGui()
    if not core or not fork or not hit then return nil, "Waiting for board" end
    if not core.match then return nil, "Start a match" end
    if core.menu.ended or core.position.result or fork:GetAttribute("MatchOver") then return nil, "Match finished" end
    if fork:GetAttribute("ReviewPly") ~= nil then return nil, "Reviewing" end
    local clocks = core.match.clocks
    if clocks and clocks.ply and clocks.ply ~= core.position.ply then return nil, "Board is updating" end
    if core.menu.waiting or (core.menu.queue and #core.menu.queue > 0) then return nil, "Board is updating" end
    if settings.yourTurn and not settings.predictReply and core.match.color ~= core.position.side then return nil, "Opponent's turn" end
    core.position = table.clone(core.position)
    core.position.pos = table.clone(core.position.pos)
    core.fen = toFen(core.position)
    core.matchId = tostring(core.match.id)
    core.opponent = core.match.color ~= core.position.side
    return core
end

local function rating(core)
    local value = core and core.match and tonumber(core.match.ownElo)
    return value and value == value and value >= 0 and value < 10000 and math.floor(value) or nil
end

local function opponentRating(core)
    local value = core and core.match and tonumber(core.match.opponentElo)
    return value and value == value and value >= 0 and value < 10000 and math.floor(value) or nil
end

local function clockSeconds(core, side)
    local clocks = core and core.match and core.match.clocks
    local remaining = clocks and tonumber(clocks[side])
    if not remaining then return nil end
    if clocks.side == side and tonumber(clocks.since) then
        remaining -= math.max(0, workspace:GetServerTimeNow() - clocks.since)
    end
    return math.max(0, remaining)
end

local function searchBudget(core)
    local milliseconds = settings.thinkTime
    local remaining = clockSeconds(core, core.position.side)
    if settings.thinking == "Clock budget" and remaining then
        local increment = tonumber(core.match.clocks.increment) or 0
        milliseconds = math.min(3000, remaining * 1000 / 30 + increment * 500)
    end
    if remaining then milliseconds = math.min(milliseconds, math.max(25, remaining * 1000 - 350)) end
    return math.max(25, math.floor(milliseconds))
end

local function thinkingDelay(core)
    local elo = rating(core)
    if not elo then return nil end
    local legal, captures, pieces = 0, 0, 0
    for square, code in pairs(core.position.pos) do
        pieces += 1
        if code:sub(1, 1) == core.position.side then
            for _, nextPosition in pairs(matchRules.moves(core.position, square)) do
                legal += 1
                if nextPosition.cap then captures += 1 end
            end
        end
    end
    local remaining = clockSeconds(core, core.position.side)
    if legal <= 1 then return remaining and math.min(0.4, remaining * 0.1) or 0.4 end
    local checked = chessRules.checked(core.position.pos, core.position.side)
    local complexity = math.clamp(legal / 36 + captures / 10 + (checked and 0.5 or 0), 0.3, 2)
    local familiarity = math.clamp((elo - 400) / 2400, 0, 1)
    local seconds = (1.2 + complexity * 2.4) * (1.3 - familiarity * 0.55)
    if core.position.ply < 12 and captures == 0 and not checked then seconds *= 0.5 end
    if pieces < 8 then seconds *= 0.8 end
    if remaining then
        local increment = tonumber(core.match.clocks.increment) or 0
        seconds = math.min(seconds, math.max(0, remaining - 0.35), remaining / 28 + increment * 0.6)
        if remaining < 10 then seconds = math.min(seconds, remaining * 0.08) end
    end
    return math.max(0, seconds)
end

local function clearArrow(layer)
    layer = layer or arrows
    if layer.renderer then pcall(layer.renderer.clear) end
    layer.move = nil
end

local function drawArrow(core, move, predicted)
    local layer = predicted and replyArrows or arrows
    local _, hit = boardGui()
    if not hit or not core.geometry or (predicted and not settings.predictReply)
        or (not predicted and (not settings.arrows or not (settings.suggestions or settings.autoplay))) then clearArrow(layer); return end
    if layer.host and (layer.host.Parent ~= hit or layer.geometry ~= core.geometry) then
        layer.host:Destroy()
        layer = {}
        if predicted then replyArrows = layer else arrows = layer end
    end
    if not layer.host then
        local host = Instance.new("Frame")
        host.Name, host.BackgroundTransparency, host.Size = predicted and "MovePrediction" or "MoveSuggestion", 1, UDim2.fromScale(1, 1)
        host.Active, host.Interactable, host.Parent = false, false, hit
        local facade = {MouseEnabled = true, KeyboardEnabled = true, TouchEnabled = false, InputEnded = {}, WindowFocusReleased = {}, GetFocusedTextBox = function() return nil end}
        local ended
        local renderer = renderArrows(host, core.geometry, function(event) return event.square end,
            function(signal, callback) if signal == facade.InputEnded then ended = callback end end,
            function() return true end, facade)
        layer = {host = host, geometry = core.geometry, renderer = renderer, ended = ended}
        if predicted then replyArrows = layer else arrows = layer end
    end
    local flipped = tostring(core.geometry.point("a1"))
    if layer.move == move and layer.flipped == flipped then return end
    layer.renderer.clear()
    layer.renderer.press({UserInputType = Enum.UserInputType.MouseButton2, square = move:sub(1, 2)})
    layer.ended({UserInputType = Enum.UserInputType.MouseButton2, UserInputState = Enum.UserInputState.End, square = move:sub(3, 4)})
    if predicted then
        local color = Color3.fromHex(settings.replyColor)
        for _,frame in ipairs(layer.host:GetDescendants()) do
            if frame:IsA("Frame") then frame.BackgroundColor3 = color end
        end
    end
    layer.move, layer.flipped = move, flipped
end

local pieceNames = {p = "Pawn", n = "Knight", b = "Bishop", r = "Rook", q = "Queen", k = "King"}
local rankNames = {"one", "two", "three", "four", "five", "six", "seven", "eight"}
local function spokenMove(core, move)
    local from, to = move:sub(1, 2), move:sub(3, 4)
    local piece = core.position.pos[from]
    if not piece then return nil end
    local function square(value) return value:sub(1, 1) .. " " .. rankNames[tonumber(value:sub(2))] end
    local sentence = pieceNames[piece:sub(2)] .. " from " .. square(from) .. " to " .. square(to) .. "."
    if #move == 5 then sentence ..= " Promote to " .. pieceNames[move:sub(5)]:lower() .. "." end
    if piece:sub(2) == "k" and math.abs(from:byte() - to:byte()) == 2 then
        sentence = (to:sub(1, 1) == "g" and "Castle kingside. " or "Castle queenside. ") .. sentence
    end
    return sentence
end

local function stopSpeech()
    speech.generation += 1
    if speech.source then pcall(function() speech.source:Pause() end) end
end

local function speak(core, move, repeatMove)
    if not settings.spokenMoves or (not repeatMove and speech.fen == core.fen) then return end
    local sentence = spokenMove(core, move)
    if not sentence then return end
    stopSpeech()
    local generation = speech.generation
    speech.fen = core.fen
    if speech.source then speech.source:Destroy(); speech.source = nil end
    setText("speech", sentence)
    task.spawn(function()
        local ok, reason = pcall(function()
            if not speech.folder then
                speech.folder = Instance.new("Folder")
                speech.folder.Name, speech.folder.Parent = "ChessVoice", game:GetService("SoundService")
                local output = Instance.new("AudioDeviceOutput")
                output.Parent = speech.folder
                speech.wire = Instance.new("Wire")
                speech.wire.TargetInstance, speech.wire.Parent = output, speech.folder
            end
            if generation ~= speech.generation then return end
            speech.source = Instance.new("AudioTextToSpeech")
            speech.source.VoiceId, speech.source.AutoLocalize, speech.source.Parent = "1", false, speech.folder
            speech.wire.SourceInstance = speech.source
            speech.source.Text, speech.source.Volume = sentence, settings.speechVolume / 100
            local loaded = speech.source:LoadAsync()
            local current = snapshot()
            if state.running and generation == speech.generation and settings.spokenMoves and current and current.fen == core.fen then
                assert(loaded == Enum.AssetFetchStatus.Success, "Speech could not load")
                speech.source.TimePosition = 0
                speech.source:Play()
            end
        end)
        if not ok and state.running and generation == speech.generation then setText("speech", "Speech unavailable"); state.speechError = tostring(reason) end
    end)
end

local function active()
    return settings.suggestions or settings.autoplay or settings.spokenMoves or settings.predictReply
end

invalidate = function()
    state.generation += 1
    state.key, state.result, state.pending, state.attempt = nil, nil, nil, nil
    state.prediction = nil
    clearArrow()
    clearArrow(replyArrows)
    stopSpeech()
    speech.fen = nil
    if state.cloudSocket then pcall(function() state.cloudSocket:Close() end); state.cloudSocket = nil end
end

local function sendJson(url, payload, token)
    local send = request or http_request or (http and http.request)
    assert(type(send) == "function", "HTTP requests unavailable")
    local options = {Url = url, Method = payload and "POST" or "GET", Headers = {}}
    if payload then options.Headers["Content-Type"], options.Body = "application/json", httpService:JSONEncode(payload) end
    if token then options.Headers.Authorization = "Bearer " .. token end
    local response = send(options)
    assert(type(response) == "table" and type(response.Body) == "string", "Engine did not respond")
    if response.StatusCode == 429 then error("Online engine rate limit. Retrying shortly.", 0) end
    local ok, decoded = pcall(httpService.JSONDecode, httpService, response.Body)
    assert(ok and type(decoded) == "table", "Engine returned an invalid response")
    assert(tonumber(response.StatusCode) == 200, decoded.error or "Engine request failed")
    return decoded
end

local function connectStockfish()
    local data = sendJson("http://127.0.0.1:24819/health")
    assert(type(data.name) == "string" and data.name:match("^Stockfish ") and type(data.token) == "string", "Unexpected helper response")
    assert(data.ready ~= false, "Stockfish is restarting")
    state.token, state.engineName = data.token, data.name
    if type(data.elo) == "table" and type(data.elo.min) == "number" and type(data.elo.max) == "number"
        and data.elo.min >= 0 and data.elo.max <= 10000 and data.elo.min <= data.elo.max then
        state.engineMin, state.engineMax = data.elo.min, data.elo.max
    end
    if refreshEngine then refreshEngine() end
end

local function engineStrength(core)
    if settings.strength == "Maximum" then return true, state.engineMax end
    local requested = settings.strength == "My rating" and rating(core) or settings.elo
    assert(requested, "Your match rating is unavailable")
    return false, math.clamp(requested, state.engineMin, state.engineMax)
end

local function cloudAnalysis(core, generation)
    local sockets = WebSocket or websocket
    if not sockets or type(sockets.connect) ~= "function" or os.clock() < (state.cloudRetryAt or 0) then return nil end
    local socket, message, closed
    local ok, result = pcall(function()
        socket = sockets.connect("wss://chess-api.com/v1")
        state.cloudSocket = socket
        local best, finished
        message = socket.OnMessage:Connect(function(body)
            local valid, data = pcall(httpService.JSONDecode, httpService, body)
            if not valid or type(data) ~= "table" then return end
            if data.fen and data.fen ~= core.fen then return end
            if data.type == "info" and type(data.text) == "string" and data.text:lower():find("queue", 1, true) then finished = true end
            if type(data.move) == "string" then best = data end
            if data.type == "bestmove" then finished = true end
        end)
        closed = socket.OnClose:Connect(function() finished = true end)
        socket:Send(httpService:JSONEncode({fen = core.fen, depth = settings.onlineDepth, variants = 1, maxThinkingTime = 100}))
        local deadline = os.clock() + 2.5
        repeat task.wait(0.05) until finished or os.clock() >= deadline or generation ~= state.generation or not state.running
        if best and legalMove(core.position, best.move) then
            return {move = best.move, fen = core.fen, evaluation = tonumber(best.eval), mate = tonumber(best.mate), depth = tonumber(best.depth), engine = "Online Stockfish"}
        end
    end)
    if message then message:Disconnect() end
    if closed then closed:Disconnect() end
    if socket then pcall(function() socket:Close() end) end
    if state.cloudSocket == socket then state.cloudSocket = nil end
    if ok and result then return result end
    state.cloudRetryAt = os.clock() + 60
end

local function onlineAnalysis(core, generation)
    local cloud = cloudAnalysis(core, generation)
    if cloud then return cloud end
    if generation ~= state.generation or not state.running then error("Position changed", 0) end
    local depth = math.min(settings.onlineDepth, 15)
    local data = sendJson("https://stockfish.online/api/s/v2.php?fen=" .. httpService:UrlEncode(core.fen) .. "&depth=" .. depth)
    assert(data.success == true, data.data or data.error or "Online engine unavailable")
    local move = type(data.bestmove) == "string" and data.bestmove:match("bestmove ([a-h][1-8][a-h][1-8][qrbn]?)")
    return {move = move, fen = core.fen, evaluation = data.evaluation, mate = data.mate, depth = depth, engine = "Online Stockfish"}
end

local function analyze(core, generation, forOpponent)
    if settings.engine == "Stockfish" then
        if not state.token then connectStockfish() end
        local full, elo
        local opponentElo = forOpponent and opponentRating(core)
        if forOpponent then
            full = opponentElo == nil
            elo = math.clamp(opponentElo or state.engineMax, state.engineMin, state.engineMax)
        else full, elo = engineStrength(core) end
        local data = sendJson("http://127.0.0.1:24819/analyze", {fen = core.fen, full = full, elo = elo, milliseconds = searchBudget(core)}, state.token)
        local value, mate
        if data.score then
            local sign = core.position.side == "w" and 1 or -1
            if data.score.type == "mate" then mate = data.score.value * sign else value = data.score.value * sign / 100 end
        end
        local reply = data.full and data.pv and data.pv[1] == data.move and data.pv[2] or nil
        return {move = data.move, fen = data.fen, evaluation = value, mate = mate, depth = data.depth, engine = data.engine, reply = reply,
            model = opponentElo and "rating" or "best", opponentRating = opponentElo, effectiveElo = not full and elo or nil}
    elseif settings.engine == "Online Stockfish" then
        assert(forOpponent or settings.strength == "Maximum", "Online Stockfish does not expose Elo control. Select Stockfish for My rating.")
        return onlineAnalysis(core, generation)
    end
    assert(forOpponent or settings.strength == "Maximum", "The game engine has no rated Elo setting. Select Stockfish for My rating.")
    local move = gameEngine(core.position, true, function()
        return state.running and state.generation == generation and settings.engine == "Game engine"
    end, "Hard", false)
    return {move = move and (move.a .. move.b .. (move.promotion or "")), fen = core.fen, engine = "Game engine"}
end

local function replyPosition(core, move)
    if not legalMove(core.position, move) then return nil end
    local nextPosition = matchRules.advance(core.position, {}, move:sub(1, 2), move:sub(3, 4), #move == 5 and move:sub(5) or nil)
    if not nextPosition or nextPosition.result then return nil end
    local nextCore = table.clone(core)
    nextCore.position, nextCore.fen = nextPosition, toFen(nextPosition)
    return nextCore
end

local function playMove(core)
    if not settings.autoplay or not state.result or state.result.fen ~= core.fen then return end
    if core.match.color ~= core.position.side or core.menu.waiting or core.menu.ended then return end
    if type(core.menu.locked) == "function" and core.menu.locked() then return end
    if settings.humanTiming and state.playAt and os.clock() < state.playAt then return end
    local move = state.result.move
    if not legalMove(core.position, move) or state.attempt == core.fen then return end
    state.attempt = core.fen
    local ok, reason = pcall(core.menu.submit, core.position.ply, move:sub(1, 2), move:sub(3, 4), #move == 5 and move:sub(5) or nil)
    if not ok then state.lastError = tostring(reason); setText("status", "Move unavailable") end
end

window = library:CreateWindow({Title = "Phonk Chess", Config = {Autoload = true}, Size = Vector2.new(620, 450), AutoScale = true, ToggleKeybind = "RightShift"})
for _, previous in ipairs(window.Gui.Parent:GetChildren()) do
    if previous ~= window.Gui and previous:IsA("ScreenGui") and previous.Name == "PhonkChess" then previous:Destroy() end
end
window.Gui.Name = "PhonkChess"
local play = window:Tab("Play", "play")
play:SetColumns(2)
local modes, engineSection = play:Section("Play"), play:Section("Engine")
local moveSection = play:Section("Move")
timingSection = play:Section("Move timing")
timingSection:SetPopOutWidth(250)

local function toggle(section, key, label, callback)
    controls[key] = section:Toggle({Text = label, Flag = key, Value = settings[key], Callback = function(value)
        settings[key] = value
        if callback then callback(value) end
        save()
    end})
    return controls[key]
end

toggle(modes, "suggestions", "Suggestions", function() clearArrow() end)
toggle(modes, "autoplay", "Auto play", function() state.attempt = nil; clearArrow() end)
toggle(modes, "spokenMoves", "Spoken moves", function(value)
    stopSpeech()
    speech.fen = nil
    if not value then setText("speech", "") end
    for _, name in ipairs({"voiceDivider", "voiceVolume", "repeatMove"}) do
        if controls[name] then controls[name]:SetVisible(value) end
    end
end)
toggle(modes, "autoExecute", "Auto execute", function(value)
    save()
    if value and queueReload then queueReload() end
end):SetTooltip("Reload this script with saved settings after a teleport when the executor supports it.")
controls.engine = engineSection:Dropdown({Text = "Engine", Flag = "engine", Options = {"Stockfish", "Online Stockfish", "Game engine"}, Value = settings.engine, Callback = function(value)
    settings.engine = value
    if value ~= "Stockfish" then settings.strength = "Maximum"; if controls.strength then controls.strength:Set("Maximum") end end
    invalidate()
    refreshEngine()
    save()
end})
controls.strength = engineSection:Dropdown({Text = "Strength", Flag = "strength", Options = {"Maximum", "Custom", "My rating"}, Value = settings.strength, Callback = function(value)
    settings.strength = value
    invalidate()
    refreshEngine()
    save()
end})
controls.elo = engineSection:Slider({Text = "Engine Elo", Flag = "elo", Min = state.engineMin, Max = state.engineMax, Value = settings.elo, Step = 10, Callback = function(value)
    settings.elo = value; invalidate(); save()
end})
controls.depth = engineSection:Slider({Text = "Depth", Flag = "onlineDepth", Min = 6, Max = 18, Value = settings.onlineDepth, Step = 1, Callback = function(value)
    settings.onlineDepth = value; invalidate(); save()
end})
controls.engineName = engineSection:Paragraph("Stockfish")
controls.engineRating = engineSection:Paragraph("")
controls.engineRating:SetVisible(false)
controls.strengthInfo = engineSection:Paragraph("")
controls.strengthInfo:SetVisible(false)
controls.status = engineSection:Paragraph("Waiting for board")
controls.reconnect = engineSection:Button("Reconnect", function()
    state.token, state.retryAt = nil, 0
    invalidate()
end)
refreshEngine = function(core)
    local localEngine = settings.engine == "Stockfish"
    controls.strength:SetVisible(localEngine)
    controls.elo:SetVisible(localEngine and settings.strength == "Custom")
    controls.depth:SetVisible(settings.engine == "Online Stockfish")
    controls.reconnect:SetVisible(localEngine)
    controls.elo:SetRange(state.engineMin, state.engineMax)
    setText("engineName", localEngine and (state.engineName or "Stockfish helper") or settings.engine)
    local online = settings.engine == "Online Stockfish"
    setText("engineRating", online and "Approx. 2750 Elo at depth 18" or settings.engine == "Game engine" and "Elo unknown" or "")
    controls.engineRating:SetTooltip(online and "Provider estimate, not a measured rating. The depth-15 fallback has no verified Elo."
        or "The game engine has no verified Elo rating.")
    core = core or readBoard()
    local ownRating = rating(core)
    local info = ""
    if localEngine and settings.strength == "My rating" then
        info = ownRating and ("Your rating | " .. ownRating) or "Your rating is unavailable"
        if ownRating and ownRating < state.engineMin then info ..= " | Engine minimum " .. state.engineMin end
        if ownRating and ownRating > state.engineMax then info ..= " | Engine maximum " .. state.engineMax end
    end
    setText("strengthInfo", info)
    controls.strengthInfo:SetVisible(info ~= "")
end
refreshEngine()

controls.move = moveSection:Paragraph("Waiting for a position")
controls.evaluation = moveSection:Paragraph("")
controls.evaluation:SetVisible(false)
toggle(moveSection, "arrows", "Move arrow", function(value) if not value then clearArrow() end end)
toggle(moveSection, "yourTurn", "Your turn only", invalidate)
moveSection:Divider("Reply")
toggle(moveSection, "predictReply", "Predict reply", function(value)
    invalidate()
    if controls.replyColor then controls.replyColor:SetVisible(value) end
end):SetTooltip("Uses the opponent's rating when supported. Otherwise shows the best reply.")
controls.reply = moveSection:Paragraph("")
controls.reply:SetVisible(false)
local validColor, replyColor = pcall(Color3.fromHex, settings.replyColor)
if not validColor then settings.replyColor, replyColor = "#3b82f6", Color3.fromRGB(59, 130, 246) end
controls.replyColor = moveSection:ColorPicker({Text = "Reply color", Flag = "replyColor", Value = replyColor, Callback = function(hex)
    settings.replyColor = hex
    replyArrows.move = nil
    save()
end})
controls.replyColor:SetVisible(settings.predictReply)
controls.voiceDivider = moveSection:Divider("Voice")
controls.speech = moveSection:Paragraph("")
controls.speech:SetVisible(false)
controls.voiceVolume = moveSection:Slider({Text = "Voice volume", Flag = "speechVolume", Min = 0, Max = 100, Value = settings.speechVolume, Step = 5, Suffix = "%", Callback = function(value)
    settings.speechVolume = value
    if speech.source then speech.source.Volume = value / 100 end
    save()
end})
controls.repeatMove = moveSection:Button("Repeat move", function()
    local core = snapshot()
    if core and state.result and state.result.fen == core.fen then speak(core, state.result.move, true) end
end)
for _, name in ipairs({"voiceDivider", "voiceVolume", "repeatMove"}) do controls[name]:SetVisible(settings.spokenMoves) end

toggle(timingSection, "humanTiming", "Human timing", function()
    local core = snapshot()
    local delay = core and not core.opponent and thinkingDelay(core)
    state.playAt = delay and math.max(os.clock(), (state.turnStarted or os.clock()) + delay) or nil
    state.delay = delay
    if controls.countdown then controls.countdown:SetVisible(settings.humanTiming) end
end):SetTooltip("Simulated thinking time uses your match rating, the position and the clock.")
controls.rating = timingSection:Paragraph("Your rating | Waiting for match")
controls.timing = timingSection:Paragraph("Waiting for a position")
controls.countdown = timingSection:ProgressBar({Text = "Time remaining", Value = 0})
controls.countdown:SetVisible(settings.humanTiming)
controls.clock = timingSection:Paragraph("")
controls.clock:SetVisible(false)
controls.search = timingSection:Paragraph("")
controls.search:SetVisible(false)
controls.thinking = timingSection:Dropdown({Text = "Search time", Flag = "thinking", Options = {"Fixed", "Clock budget"}, Value = settings.thinking, Callback = function(value)
    settings.thinking = value
    controls.thinkTime:SetVisible(value == "Fixed")
    invalidate(); save()
end})
controls.thinkTime = timingSection:Slider({Text = "Think time", Flag = "thinkTime", Min = 100, Max = 3000, Value = settings.thinkTime, Step = 100, Suffix = " ms", Callback = function(value)
    settings.thinkTime = value; invalidate(); save()
end})
controls.thinkTime:SetVisible(settings.thinking == "Fixed")
controls.popOut = timingSection:Button("Pop out", function() timingSection:TogglePoppedOut() end)
timingSection.AfterPopOut = function(value) controls.popOut:Set(value and "Dock" or "Pop out") end

local help = window:Tab("Setup", "book-open")
help:SetColumns(2)
local setup, connectionHelp = help:Section("Stockfish"), help:Section("Connection")
setup:Paragraph("On Windows, run setup once in PowerShell. The helper starts Stockfish and reconnects on later runs.")
setup:Button("Copy setup command", function()
    local copy = setclipboard or toclipboard
    if copy then copy("& ([scriptblock]::Create((irm 'https://raw.githubusercontent.com/Toluwerr/Scripts-/main/phonk-chess-helper/Install.ps1'))) -AutoStart") end
end)
connectionHelp:Paragraph("Reconnect retries the installed helper. Online Stockfish and Game engine work without a Windows installation.")
connectionHelp:Button("Copy restart command", function()
    local copy = setclipboard or toclipboard
    if copy then copy([=[& "$env:LOCALAPPDATA\RoChessAdvisor\Watch.ps1"]=]) end
end)
local preferences = window:Tab("Settings", "settings")
preferences:SetColumns(2)
window:ConfigSection(preferences)
window:Appearance("PhonkChess")

unload = function()
    if not state.running then return end
    state.running = false
    if owner:GetAttribute("PhonkChessRun") == state.runId then
        owner:SetAttribute("PhonkChessRunning", false)
        owner:SetAttribute("PhonkChessRun", nil)
    end
    state.generation += 1
    stopSpeech()
    if state.cloudSocket then pcall(function() state.cloudSocket:Close() end) end
    if speech.folder then speech.folder:Destroy() end
    if arrows.host then arrows.host:Destroy() end
    if replyArrows.host then replyArrows.host:Destroy() end
    for _, connection in ipairs(connections) do connection:Disconnect() end
    save()
    library:Unload()
end
connectionHelp:Button("Unload", unload)
connect(window.Gui.Destroying, unload)
local lifecycle = getfenv().STATE
if lifecycle and type(lifecycle.onCleanup) == "function" then lifecycle.onCleanup(unload) end

local queueTeleport = queue_on_teleport or queueonteleport or queue_on_tp or queueontp
queueReload = function()
    if not state.running or not settings.autoExecute or state.teleportQueued then return end
    if type(queueTeleport) ~= "function" then state.teleportError = "Executor does not support teleport execution"; return end
    save()
    local loader = string.format([=[
if not game:IsLoaded() then game.Loaded:Wait() end
if game.GameId ~= 10786884968 then return end
local settings = game:GetService("HttpService"):JSONDecode(%q)
if type(readfile) == "function" then
    local ok, stored = pcall(function() return game:GetService("HttpService"):JSONDecode(readfile("phonk-chess.json")) end)
    if ok and type(stored) == "table" then settings = stored end
end
if settings.autoExecute ~= true then return end
local players = game:GetService("Players")
while not players.LocalPlayer do players:GetPropertyChangedSignal("LocalPlayer"):Wait() end
local owner = players.LocalPlayer:WaitForChild("PlayerGui")
if owner:GetAttribute("PhonkChessRunning") and owner:GetAttribute("PhonkChessJob") == game.JobId then return end
if owner:GetAttribute("PhonkChessLoading") and owner:GetAttribute("PhonkChessLoadingJob") == game.JobId then return end
owner:SetAttribute("PhonkChessLoading", true)
owner:SetAttribute("PhonkChessLoadingJob", game.JobId)
for attempt = 1, 3 do
    local ok = pcall(function()
        local source = game:HttpGet("https://raw.githubusercontent.com/Toluwerr/Scripts-/main/PhonkChess.lua?t=" .. DateTime.now().UnixTimestampMillis)
        local supplied = "local suppliedSettings = game:GetService(\"HttpService\"):JSONDecode(" .. string.format("%%q", game:GetService("HttpService"):JSONEncode(settings)) .. ")"
        source = source:gsub("^local suppliedSettings = nil", function() return supplied end, 1)
        local window = assert(loadstring(source))()
        assert(window and owner:GetAttribute("PhonkChessRunning") and owner:GetAttribute("PhonkChessJob") == game.JobId, "Phonk Chess did not finish loading")
    end)
    if ok then owner:SetAttribute("PhonkChessLoading", false); owner:SetAttribute("PhonkChessLoadingJob", nil); return end
    task.wait(1)
end
owner:SetAttribute("PhonkChessLoading", false)
owner:SetAttribute("PhonkChessLoadingJob", nil)
]=], httpService:JSONEncode(settings))
    local ok, reason = pcall(queueTeleport, loader)
    state.teleportQueued = ok
    if ok then state.teleportError = nil end
    if not ok then state.teleportError = tostring(reason) end
end
connect(player.OnTeleport, function(phase)
    if phase == Enum.TeleportState.Started or phase == Enum.TeleportState.InProgress then
        save()
        queueReload()
    end
end)
queueReload()

local nextUpdate = 0
connect(runService.Heartbeat, function()
    if not state.running or os.clock() < nextUpdate then return end
    nextUpdate = os.clock() + 0.1
    local ok, core, reason = pcall(snapshot)
    if not ok then state.lastError = tostring(core); core, reason = nil, "Waiting for board" end
    if core and state.matchId ~= core.matchId then
        state.matchId = core.matchId
        invalidate()
    end
    if not active() or not core then
        if state.result or state.key then invalidate() end
        setText("status", not active() and "Off" or reason)
        setText("timing", not active() and "Off" or reason)
        setText("clock", "")
        setText("search", "")
        setText("reply", "")
        controls.countdown:Set(0)
        return
    end
    local key = core.fen .. "|" .. core.matchId .. "|" .. settings.engine .. "|" .. settings.strength .. "|" .. settings.elo .. "|" .. settings.onlineDepth .. "|" .. settings.thinking .. "|" .. settings.thinkTime
    if state.key ~= key then
        invalidate()
        local clocks = core.match.clocks
        local elapsed = clocks and clocks.side == core.position.side and clocks.since and math.max(0, workspace:GetServerTimeNow() - clocks.since) or 0
        state.key, state.turnStarted = key, os.clock() - elapsed
        state.pending = {core = core, generation = state.generation, key = key}
        local delay = settings.humanTiming and not core.opponent and thinkingDelay(core)
        state.playAt = delay and state.turnStarted + delay or nil
        state.delay = delay
        if settings.strength == "My rating" then refreshEngine(core) end
        setText("move", "Calculating")
        setText("evaluation", "")
    end
    local ownRating = rating(core)
    setText("rating", ownRating and ("Your rating | " .. ownRating) or "Your rating | Unavailable")
    local remaining = clockSeconds(core, core.position.side)
    setText("clock", remaining and string.format("Clock | %d:%02d", math.floor(remaining / 60), math.floor(remaining % 60)) or "")
    if state.busy then setText("search", string.format("Search | %.1f s", os.clock() - state.searchStarted)) end
    local hold = settings.humanTiming and state.playAt and math.max(0, state.playAt - os.clock()) or 0
    controls.countdown:Set(state.delay and state.delay > 0 and math.clamp(hold / state.delay * 100, 0, 100) or 0)
    setText("timing", core.opponent and "Opponent's turn" or hold > 0 and string.format("%.1f s", hold) or state.result and "Ready" or "Waiting for engine")
    if state.result and state.result.fen == core.fen then
        if not core.opponent or not settings.predictReply then
            drawArrow(core, state.result.move)
            speak(core, state.result.move)
            playMove(core)
        else
            clearArrow()
        end
    end
    if settings.predictReply and state.prediction and state.prediction.fen == core.fen then
        drawArrow(core, state.prediction.move, true)
        local prediction = state.prediction
        local label = prediction.model == "rating" and "Likely reply" or "Best reply"
        local description = label .. " | " .. prediction.move:sub(1, 2) .. " to " .. prediction.move:sub(3, 4)
        local info = prediction.opponentRating and ("Opponent | " .. prediction.opponentRating) or ""
        if prediction.effectiveElo and prediction.opponentRating ~= prediction.effectiveElo then info ..= " | Engine " .. prediction.effectiveElo end
        setText("reply", description .. (info ~= "" and ("\n" .. info) or ""))
    else
        clearArrow(replyArrows)
        setText("reply", "")
    end
end)

task.spawn(function()
    while state.running do
        local pending = state.pending
        if active() and pending and not state.busy and os.clock() >= (state.retryAt or 0) then
            state.pending, state.busy, state.searchStarted = nil, true, os.clock()
            setText("status", "Analyzing")
            local predictionOnly = settings.predictReply and pending.core.opponent
            local ok, result = pcall(analyze, pending.core, pending.generation, predictionOnly)
            state.busy = false
            if state.running and pending.generation == state.generation then
                local current = snapshot()
                if current and current.fen == pending.core.fen and current.matchId == pending.core.matchId then
                    if ok and type(result) == "table" and result.fen == current.fen and legalMove(current.position, result.move) then
                        state.result, state.retryAt = result, nil
                        setText("move", result.move:sub(1, 2) .. " to " .. result.move:sub(3, 4) .. (#result.move == 5 and (" | " .. pieceNames[result.move:sub(5)]) or ""))
                        setText("evaluation", result.mate and ("Mate " .. result.mate) or result.evaluation and string.format("Evaluation | %+.2f", result.evaluation) or "")
                        setText("search", string.format("Search | %.2f s", os.clock() - state.searchStarted) .. (result.depth and (" | Depth " .. result.depth) or ""))
                        setText("status", "Ready")
                        if settings.predictReply then
                            if predictionOnly then
                                state.prediction = {fen = current.fen, move = result.move, model = result.model,
                                    opponentRating = result.opponentRating, effectiveElo = result.effectiveElo}
                            else
                                local nextCore = replyPosition(current, result.move)
                                if nextCore then
                                    local bestModel = settings.engine ~= "Stockfish" or opponentRating(nextCore) == nil
                                    local reply = bestModel and result.reply or nil
                                    local model
                                    local timeForReply = not settings.autoplay or state.playAt and state.playAt - os.clock() > searchBudget(current) / 1000 + 0.1
                                    if (not reply or not legalMove(nextCore.position, reply)) and timeForReply then
                                        local replyOk, replyResult = pcall(analyze, nextCore, pending.generation, true)
                                        reply = replyOk and type(replyResult) == "table" and replyResult.move or nil
                                        model = replyOk and type(replyResult) == "table" and replyResult or nil
                                    end
                                    if state.running and pending.generation == state.generation and settings.predictReply and legalMove(nextCore.position, reply) then
                                        state.prediction = {fen = current.fen, move = reply, model = model and model.model or "best",
                                            opponentRating = model and model.opponentRating, effectiveElo = model and model.effectiveElo}
                                    end
                                end
                            end
                        end
                    else
                        state.lastError, state.retryAt = tostring(result), os.clock() + 5
                        state.token = nil
                        state.pending = pending
                        setText("status", ok and "Engine returned no legal move" or tostring(result):gsub("^.-:%d+: ", ""))
                    end
                end
            end
        end
        task.wait(0.1)
    end
end)

owner:SetAttribute("PhonkChessRun", state.runId)
owner:SetAttribute("PhonkChessJob", game.JobId)
owner:SetAttribute("PhonkChessRunning", true)
return window
