-- A small stand-in for the Forever client, for the tests of the addon: clock, events, hooks,
-- items, bags, windows, auction house and saved file. It has only functions and events that
-- exist in client 1.60.1, and it refuses what that client refuses (docs/plan/FACTS.md 4b).
-- The tests play the player and the server through the table `game` that this file returns.
local floor = math.floor
local game = {
  now = 1798300000.25, -- Unix seconds
  errors = {}, -- errors no handler caught, and calls an addon must not make
  refused = {}, -- events the addon asked for and this client does not know
}

-- Clock and timers ------------------------------------------------------------------------

local queue = {} -- the next action is the last entry

function game.at(time, action)
  local low, high = 1, #queue + 1
  while low < high do
    local middle = floor((low + high) / 2)
    if queue[middle].time > time then low = middle + 1 else high = middle end
  end
  table.insert(queue, low, { time = time, action = action })
end

function game.after(seconds, action) game.at(game.now + seconds, action) end

function game.runTo(time)
  while #queue > 0 and queue[#queue].time <= time do
    local entry = table.remove(queue)
    game.now = math.max(game.now, entry.time)
    entry.action()
  end
  game.now = math.max(game.now, time)
end

function game.run(seconds) game.runTo(game.now + seconds) end

local life = 0 -- a timer dies with the /reload
local function call(where, action, ...)
  local ok, text = pcall(action, ...)
  if not ok then table.insert(game.errors, where .. ": " .. tostring(text)) end
end

C_Timer = {}
function C_Timer.After(seconds, action)
  local mine = life
  game.after(seconds, function()
    if life == mine then call("timer", action) end
  end)
end

function GetServerTime() return floor(game.now) end
function GetTime() return game.now - 1798000000 end

-- Events and hooks --------------------------------------------------------------------------

local EVENTS = {}
for event in ([[
  ADDON_LOADED AUCTION_CANCELED AUCTION_HOUSE_AUCTION_CREATED AUCTION_HOUSE_CLOSED
  AUCTION_HOUSE_POST_ERROR AUCTION_HOUSE_POST_WARNING AUCTION_HOUSE_PURCHASE_COMPLETED
  AUCTION_HOUSE_SHOW AUCTION_HOUSE_SHOW_ERROR AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION
  AUCTION_HOUSE_THROTTLED_MESSAGE_SENT AUCTION_MULTISELL_FAILURE BANKFRAME_CLOSED
  BANKFRAME_OPENED COMMODITY_PRICE_UNAVAILABLE COMMODITY_PRICE_UPDATED COMMODITY_PURCHASE_FAILED
  COMMODITY_PURCHASE_SUCCEEDED MAIL_CLOSED MAIL_INBOX_UPDATE MAIL_SHOW MERCHANT_CLOSED
  MERCHANT_SHOW OWNED_AUCTIONS_UPDATED PLAYER_ENTERING_WORLD
  PLAYER_INTERACTION_MANAGER_FRAME_HIDE PLAYER_INTERACTION_MANAGER_FRAME_SHOW
  PLAYER_LEAVING_WORLD PLAYER_LOGIN PLAYER_LOGOUT PLAYER_MONEY
]]):gmatch("%S+") do
  EVENTS[event] = true
end

-- A client after a patch that dropped this event.
function game.dropEvent(event) EVENTS[event] = nil end

C_EventUtils = {}
function C_EventUtils.IsEventValid(event)
  if not EVENTS[event] then table.insert(game.refused, event) end
  return EVENTS[event] == true
end

local frames = {}
function CreateFrame()
  local frame = { events = {}, scripts = {} }
  function frame:RegisterEvent(event)
    if not EVENTS[event] then error("Attempt to register unknown event " .. event) end
    self.events[event] = true
  end
  function frame:SetScript(name, handler) self.scripts[name] = handler end
  table.insert(frames, frame)
  return frame
end

function game.fire(event, ...)
  assert(EVENTS[event], event)
  for _, frame in ipairs(frames) do
    if frame.events[event] then call(event, frame.scripts.OnEvent, frame, event, ...) end
  end
end

local clicked = false -- whether the player's own click is being handled
local replaced = {}

local function results(...) return { n = select("#", ...), ... } end

function hooksecurefunc(owner, name, hook)
  local before = owner[name]
  assert(type(before) == "function", name)
  table.insert(replaced, { owner = owner, name = name, before = before })
  owner[name] = function(...)
    local out = results(before(...))
    local was = clicked
    clicked = false
    call("hook " .. name, hook, ...)
    clicked = was
    return unpack(out, 1, out.n)
  end
end

-- What the player does with a click. Some functions refuse everything else; `game.answer(name,
-- ...)` plays what the client does when one of them is called.
function game.click(action)
  clicked = true
  local ok, text = pcall(action)
  clicked = false
  if not ok then error(text, 0) end
end

local function onlyByClick(owner, name)
  owner[name] = function(...)
    if not clicked then
      table.insert(game.errors, "ADDON_ACTION_FORBIDDEN " .. name)
      error("ADDON_ACTION_FORBIDDEN " .. name)
    end
    if game.answer then game.answer(name, ...) end
  end
end

-- The world and the character -------------------------------------------------------------------

game.player = {
  guid = "Player-4711-0ABCDEF1",
  name = "Testalda",
  surname = "Beispiel",
  faction = "Alliance",
  gold = 1000000,
}
game.npc = { guid = "Creature-0-4711-0-1-8670-000012AB", faction = "Alliance" }
game.map, game.maps = 1453, { [1453] = 1415, [1434] = 1415, [1415] = 947, [947] = 946, [946] = 0 }
game.locale, game.rules = "enUS", {}

-- A value the client hides from addons: touching it is an error.
local function touched() error("attempt to use a secret value") end
game.secret = setmetatable({}, {
  __index = touched, __eq = touched, __lt = touched, __le = touched, __concat = touched, __tostring = touched,
})
function issecretvalue(value) return rawequal(value, game.secret) end

local function unit(who) return who == "player" and game.player or who == "npc" and game.npc or {} end
function UnitGUID(who) return unit(who).guid end
NameUtil = {
  GetUnmodifiedUnitFullName = function(who)
    return unit(who).surname and unit(who).name .. " " .. unit(who).surname or unit(who).name
  end,
}
function UnitFactionGroup(who) return unit(who).faction, "in the client's language" end
function GetMoney() return game.quitting and 0 or game.player.gold end
function GetLocale() return game.locale end
function GetBuildInfo() return "1.60.1", "71619", "Dec 10 2026", 16001 end
function GetCurrentRegionName() return "EU" end

Enum = {
  AuctionStatus = { Active = 0, Sold = 1 },
  CompressionMethod = { Deflate = 0, Zlib = 1, Gzip = 2 },
  GameRule = { PvPRuleset = 213, RPRuleset = 214, HardcoreRuleset = 10 },
}
C_GameRules = {}
function C_GameRules.IsGameRuleActive(rule) return game.rules[rule] == true end
function C_GameRules.GetCurrentGameModeRecordID() return 15 end

C_Map = {}
function C_Map.GetBestMapForUnit() return game.map end
function C_Map.GetMapInfo(map) return { mapID = map, parentMapID = game.maps[map] } end

function game.setGold(gold)
  game.player.gold = gold
  game.fire("PLAYER_MONEY")
end

-- Items and bags ------------------------------------------------------------------------------

game.items = {} -- id -> { name, price } (price: what the deposit is made of)
function game.item(id, name, price) game.items[id] = { name = name, price = price } end

-- In the client's language; nil while the client has not loaded the item.
function game.itemName(id)
  local item = game.items[id]
  if not item or item.loading then return end
  return (game.locale == "deDE" and "Deutsch: " or "") .. item.name
end

C_Item = { GetItemNameByID = game.itemName }

-- `bonus` and `suffix` for goods with one ("of the Bear").
function game.link(id, bonus, suffix)
  local name = game.itemName(id)
  return ("|cffffffff|Hitem:%d::::::::29:1485::%s:::::|h[%s]|h|r"):format(
    id,
    bonus and "1:1:" .. bonus or "",
    name and name .. (suffix or "") or ""
  )
end

game.bags = { [0] = {}, {}, {}, {}, {}, {} } -- bag -> slot -> { id, quantity, bonus, suffix }
C_Container = {}
function C_Container.GetContainerItemInfo(bag, slot)
  local stack = not game.quitting and game.bags[bag] and game.bags[bag][slot]
  if not stack then return end
  local id, quantity, bonus, suffix = unpack(stack, 1, 4)
  return { itemID = id, stackCount = quantity, hyperlink = game.link(id, bonus, suffix) }
end

-- Windows -------------------------------------------------------------------------------------

local WINDOWS = {
  auction = { type = 21, show = "AUCTION_HOUSE_SHOW", hide = "AUCTION_HOUSE_CLOSED" },
  merchant = { type = 5, show = "MERCHANT_SHOW", hide = "MERCHANT_CLOSED" },
  bank = { type = 8, show = "BANKFRAME_OPENED", hide = "BANKFRAME_CLOSED" },
  mail = { type = 17, show = "MAIL_SHOW", hide = "MAIL_CLOSED" },
}
game.window = {} -- kind -> true while it is open
game.tells = "both" -- which events a window sends: "interaction", "own" or "both"

function game.open(kind)
  game.window[kind] = true
  if game.tells ~= "own" then game.fire("PLAYER_INTERACTION_MANAGER_FRAME_SHOW", WINDOWS[kind].type) end
  if game.tells ~= "interaction" then game.fire(WINDOWS[kind].show) end
end

function game.close(kind)
  game.window[kind] = nil
  if game.tells ~= "own" then game.fire("PLAYER_INTERACTION_MANAGER_FRAME_HIDE", WINDOWS[kind].type) end
  if game.tells ~= "interaction" then game.fire(WINDOWS[kind].hide) end
end

-- Auction house ---------------------------------------------------------------------------------

game.auction = {
  info = {}, -- auction id -> what GetAuctionInfoByID gives
  own = {}, -- the rows of the own auctions
  ready = true, -- the server takes another message
  answers = true, -- the server answers the question for the own auctions
  questions = 0,
}
C_AuctionHouse = {}
for _, name in ipairs({
  "StartCommoditiesPurchase", "PlaceBid", "PostItem", "PostCommodity", "ConfirmPostItem",
  "ConfirmPostCommodity", "CancelAuction",
}) do
  onlyByClick(C_AuctionHouse, name)
end
function C_AuctionHouse.ConfirmCommoditiesPurchase() end
function C_AuctionHouse.CancelCommoditiesPurchase() end
function C_AuctionHouse.GetAuctionInfoByID(id) return game.auction.info[id] end
function C_AuctionHouse.GetNumOwnedAuctions() return game.window.auction and #game.auction.own or 0 end
function C_AuctionHouse.GetOwnedAuctionInfo(i) return game.window.auction and game.auction.own[i] or nil end
function C_AuctionHouse.IsThrottledMessageSystemReady() return game.auction.ready end
function C_AuctionHouse.QueryOwnedAuctions(sorts)
  assert(type(sorts) == "table")
  game.auction.questions = game.auction.questions + 1
  game.fire("AUCTION_HOUSE_THROTTLED_MESSAGE_SENT")
  if game.auction.answers then
    game.after(0.2, function() game.fire("OWNED_AUCTIONS_UPDATED") end)
  end
end

local function deposit(id, duration, quantity)
  local item = game.items[id]
  return item and math.max(1, floor(item.price * quantity * ({ 5, 20, 60 })[duration] / 100))
end
function C_AuctionHouse.CalculateCommodityDeposit(id, duration, quantity) return deposit(id, duration, quantity) end
function C_AuctionHouse.CalculateItemDeposit(place, duration, quantity)
  local info = C_Container.GetContainerItemInfo(place.bagID, place.slotIndex)
  return info and quantity * deposit(info.itemID, duration, 1) or nil
end

-- Saved file --------------------------------------------------------------------------------------

local function write(value, out)
  if type(value) == "string" then
    value = value:gsub('[\\"\n\r]', { ["\\"] = "\\\\", ['"'] = '\\"', ["\n"] = "\\n", ["\r"] = "\\r" })
    out[#out + 1] = '"' .. value .. '"'
  elseif type(value) == "table" then
    out[#out + 1] = "{\r\n"
    for _, content in ipairs(value) do
      write(content, out)
      out[#out + 1] = ",\r\n"
    end
    for name, content in pairs(value) do
      if type(name) ~= "number" or not value[1] or name > #value then
        out[#out + 1] = "["
        write(name, out)
        out[#out + 1] = "] = "
        write(content, out)
        out[#out + 1] = ",\r\n"
      end
    end
    out[#out + 1] = "}"
  else
    -- the client writes numbers with 16 digits, one less than they need
    out[#out + 1] = type(value) == "number" and ("%.16g"):format(value) or tostring(value)
  end
end

local function savedFile()
  local out = { "\r\nForeverAHTraderDB = " }
  write(ForeverAHTraderDB, out)
  out[#out + 1] = "\r\n"
  return table.concat(out)
end

-- From login to logout ----------------------------------------------------------------------------

game.files = {} -- the addon: { name, code } in the order of its .toc
game.version = ""
game.saved = "" -- the saved file as it lies on the disk

C_AddOns = {}
function C_AddOns.GetAddOnMetadata(addon, field)
  return addon == "ForeverAHTrader" and field == "Version" and game.version or nil
end

function game.start()
  ForeverAHTraderDB, game.quitting = nil, false
  game.setTexts() -- mailbox.lua
  game.addon = {} -- the table the addon's files share
  for _, file in ipairs(game.files) do
    assert(loadstring(file.code, "@" .. file.name))("ForeverAHTrader", game.addon)
  end
  -- the saved file is read after the addon's own files
  if game.saved ~= "" then assert(loadstring(game.saved))() end
  game.fire("ADDON_LOADED", "ForeverAHTrader")
  game.fire("PLAYER_LOGIN")
  game.fire("PLAYER_ENTERING_WORLD", true, false)
end

-- Ends the addon's run; everything it did to the client goes with it.
local function stop()
  for i = #replaced, 1, -1 do replaced[i].owner[replaced[i].name] = replaced[i].before end
  replaced, frames, life = {}, {}, life + 1
  game.window = {}
end

local function leave(quitting)
  game.fire("PLAYER_LEAVING_WORLD")
  game.quitting = quitting -- bags and gold read empty from here on
  game.fire("PLAYER_LOGOUT")
  game.saved = savedFile()
  stop()
end

function game.reload()
  leave(false)
  game.newMailClient(true)
  game.start()
end
function game.logout()
  leave(true)
  game.newMailClient(false)
end
-- The client dies: nothing is written.
function game.crash()
  stop()
  game.newMailClient(false)
end

-- What the game does not have or refuses, the addon must not use -----------------------------------

io, os, require, module, package, dofile, loadfile, debug, newproxy = nil

local format = string.format
string.format = function(pattern, ...) -- the Windows client formats %d with 32 bits
  local i = 0
  for conversion in pattern:gsub("%%%%", ""):gmatch("%%[^%a]*(%a)") do
    i = i + 1
    local value = select(i, ...)
    if conversion == "d" and (value >= 2 ^ 31 or value < -2 ^ 31) then error("integer overflow", 2) end
  end
  return format(pattern, ...)
end

return game
