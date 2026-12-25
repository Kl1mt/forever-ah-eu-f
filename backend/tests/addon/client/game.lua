-- A small stand-in for the Forever client, for the tests of the addon: clock, events, hooks,
-- items, bags, windows, auction house and saved file. It has only functions and events that
-- exist in client 1.60.1, and it refuses what that client refuses (docs/plan/FACTS.md 4b).
-- The tests play the player and the server through the table `game` that this file returns.
local floor = math.floor
local game = {
  now = 1798300000.25, -- Unix seconds: 2026-12-26 15:46:40 UTC
  zone = 3600, -- seconds by which the player's clock is ahead of UTC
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

local osDate = os.date
function date(format, time) return osDate("!" .. format, floor(time or game.now) + game.zone) end

-- Events and hooks --------------------------------------------------------------------------

local EVENTS = {}
for event in ([[
  ADDON_LOADED AUCTION_CANCELED AUCTION_HOUSE_AUCTION_CREATED AUCTION_HOUSE_CLOSED
  AUCTION_HOUSE_POST_ERROR AUCTION_HOUSE_POST_WARNING AUCTION_HOUSE_PURCHASE_COMPLETED
  AUCTION_HOUSE_SHOW AUCTION_HOUSE_SHOW_ERROR AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION
  AUCTION_HOUSE_THROTTLED_MESSAGE_SENT AUCTION_MULTISELL_FAILURE BAG_UPDATE_DELAYED
  BANKFRAME_CLOSED BANKFRAME_OPENED COMMODITY_PRICE_UNAVAILABLE COMMODITY_PRICE_UPDATED
  COMMODITY_PURCHASE_FAILED COMMODITY_PURCHASE_SUCCEEDED MAIL_CLOSED MAIL_INBOX_UPDATE MAIL_SHOW
  MERCHANT_CLOSED MERCHANT_SHOW MERCHANT_UPDATE OWNED_AUCTIONS_UPDATED PLAYER_ENTERING_WORLD
  PLAYER_INTERACTION_MANAGER_FRAME_HIDE PLAYER_INTERACTION_MANAGER_FRAME_SHOW
  PLAYER_LEAVING_WORLD PLAYER_LOGIN PLAYER_LOGOUT PLAYER_MONEY TRADE_SKILL_CRAFT_BEGIN
  TRADE_SKILL_ITEM_CRAFTED_RESULT UNIT_SPELLCAST_SUCCEEDED
]]):gmatch("%S+") do
  EVENTS[event] = true
end

-- A client after a patch that dropped this event.
function game.dropEvent(event) EVENTS[event] = false end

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
  assert(EVENTS[event] ~= nil, event)
  if not EVENTS[event] then return end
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

-- A value the client hides from addons: touching it is an error. Lua 5.1 does not notice when it is
-- compared with a value of another type, tested, or used as a key. For these there is
-- `game.hide(value)`: the addon gets the value itself, and the client only says that it is hidden.
local function touched() error("attempt to use a secret value") end
game.secret = setmetatable({}, {
  __index = touched, __eq = touched, __lt = touched, __le = touched, __concat = touched, __tostring = touched,
})
local hidden = {}
function game.hide(value) hidden[value] = true end
function issecretvalue(value) return rawequal(value, game.secret) or hidden[value] == true end

local function unit(who) return who == "player" and game.player or who == "npc" and game.npc or {} end
function UnitGUID(who) return unit(who).guid end
NameUtil = {
  GetUnmodifiedUnitFullName = function(who)
    return unit(who).surname and unit(who).name .. " " .. unit(who).surname or unit(who).name
  end,
}
function UnitFactionGroup(who) return unit(who).faction, "in the client's language" end
-- `game.away`: the character is not in the world, and bags and gold read empty.
function GetMoney() return game.away and 0 or game.player.gold end
function GetLocale() return game.locale end
function GetBuildInfo() return "1.60.1", "71619", "Dec 10 2026", 16001 end
function GetCurrentRegionName() return "EU" end

Enum = {
  AuctionStatus = { Active = 0, Sold = 1 },
  BankType = { Character = 0, Guild = 1, Account = 2 },
  CompressionMethod = { Deflate = 0, Zlib = 1, Gzip = 2 },
  CraftingReagentType = { Modifying = 0, Basic = 1, Finishing = 2, Automatic = 3 },
  GameRule = { PvPRuleset = 213, RPRuleset = 214, HardcoreRuleset = 10 },
  ItemQuality = { Poor = 0, Common = 1, Uncommon = 2, Rare = 3, Epic = 4 },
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

-- id -> { name, price, quality }; `price` is what a merchant pays, and what deposits are made of
game.items = {}
function game.item(id, name, price, quality)
  game.items[id] = { name = name, price = price, quality = quality or Enum.ItemQuality.Common }
end

-- In the client's language; nil while the client has not loaded the item.
function game.itemName(id)
  local item = game.items[id]
  if not item or item.loading then return end
  return (game.locale == "deDE" and "Deutsch: " or "") .. item.name
end

C_Item = {}
function C_Item.GetItemNameByID(id) return game.itemName(assert(id, "bad argument #1 to 'GetItemNameByID'")) end

-- `bonus` and `suffix` for goods with one ("of the Bear"). `bonus` is an id or, as a text, all fields
-- from the number of the ids on.
function game.link(id, bonus, suffix)
  local name = game.itemName(id)
  if type(bonus) == "number" then bonus = "1:" .. bonus end
  return ("|cffffffff|Hitem:%d::::::::29:1485::%s:::::|h[%s]|h|r"):format(
    id,
    bonus and "1:" .. bonus or "",
    name and name .. (suffix or "") or ""
  )
end

-- bag -> slot -> { id, quantity, bonus, suffix }, with `bound`, and with `hidden`, the name of a
-- field the client does not tell. Bags 6 to 14 are the tabs of the bank.
game.bags = {}
for bag = 0, 14 do game.bags[bag] = {} end
game.slots = { [0] = 16, 16, 16, 16, 16, 28, 28, 0, 0, 0, 0, 0, 0, 0, 0 } -- bag -> its size
C_Container = {}
function C_Container.GetContainerNumSlots(bag) return game.slots[bag] end
function C_Container.GetContainerItemInfo(bag, slot)
  local elsewhere = bag > 5 and not (game.window.bank and game.bankType == Enum.BankType.Character)
  local stack = game.bags[bag][slot]
  if game.away or elsewhere or not stack or not stack[1] then return end
  local id, quantity, bonus, suffix = unpack(stack, 1, 4)
  local item = game.items[id] or {}
  local info = {
    iconFileID = 134400, stackCount = quantity, isLocked = false, isReadable = false, hasLoot = false,
    isFiltered = false, hasNoValue = false, isBound = stack.bound == true,
    itemID = id, hyperlink = game.link(id, bonus, suffix), itemName = game.itemName(id) or "",
  }
  if not item.loading then info.quality = item.quality end
  if stack.hidden then info[stack.hidden] = game.secret end
  return info
end

-- The account's bank can be opened alone; then nothing can be read of the character's. What the
-- function says while no bank is open is not documented.
game.bankType = Enum.BankType.Character
C_Bank = {}
function C_Bank.CanViewBank(kind) return game.bankType == kind end

-- What another addon, a quest or the player's own hands do to a bag; nil empties the slot.
function game.put(bag, slot, stack)
  game.bags[bag][slot] = stack
  game.fire("BAG_UPDATE_DELAYED")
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
  cancelCost = {}, -- auction id -> the copper that cancelling it costs, 0 without an entry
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
function C_AuctionHouse.GetCancelCost(id) return game.auction.cancelCost[id] or 0 end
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

-- Chat -------------------------------------------------------------------------------------------

game.chat = {} -- every line the player has seen
function print(...)
  local words = {}
  for i = 1, select("#", ...) do words[i] = tostring((select(i, ...))) end
  table.insert(game.chat, table.concat(words, " "))
end

-- What the client does with a line that begins with a slash.
function game.type(line)
  local command, rest = line:match("^(/%S+)%s*(.-)%s*$")
  for name, handler in pairs(SlashCmdList) do
    local i = 1
    while _G["SLASH_" .. name .. i] do
      if _G["SLASH_" .. name .. i]:upper() == command:upper() then return call(command, handler, rest, {}) end
      i = i + 1
    end
  end
  print("Type '/help' for a listing of a few commands.")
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
  ForeverAHTraderDB, SlashCmdList, game.away = nil, {}, true
  game.setTexts() -- mailbox.lua
  game.addon = {} -- the table the addon's files share
  for _, file in ipairs(game.files) do
    assert(loadstring(file.code, "@" .. file.name))("ForeverAHTrader", game.addon)
  end
  -- the saved file is read after the addon's own files
  if game.saved ~= "" then assert(loadstring(game.saved))() end
  game.fire("ADDON_LOADED", "ForeverAHTrader")
  game.fire("PLAYER_LOGIN")
  game.fire("BAG_UPDATE_DELAYED")
  game.away = false
  game.fire("PLAYER_ENTERING_WORLD", true, false)
end

-- Ends the addon's run; everything it did to the client goes with it.
local function stop()
  for i = #replaced, 1, -1 do replaced[i].owner[replaced[i].name] = replaced[i].before end
  replaced, frames, life = {}, {}, life + 1
  game.window = {}
end

-- Bags and gold may read empty from here on, and the client may still say that they changed.
local function leaveWorld(empty)
  game.away = empty
  game.fire("PLAYER_LEAVING_WORLD")
  game.fire("BAG_UPDATE_DELAYED")
  game.fire("PLAYER_MONEY")
end

-- Through a portal, `seconds` long.
function game.travel(seconds)
  leaveWorld(true)
  game.run(seconds)
  game.away = false
  game.fire("PLAYER_ENTERING_WORLD", false, false)
end

local function leave(quitting)
  leaveWorld(quitting)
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
