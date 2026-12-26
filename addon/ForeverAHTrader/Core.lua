-- Forever AH Trader writes down the player's own trades for the web tool (docs/spec/12-addon.md).
-- It only reads. It never buys, bids, posts, cancels, searches or takes a letter, and it never
-- stores the name or the words of another player.
local _, ns = ...

-- Values ----------------------------------------------------------------------------------

-- The client can hide a value from addons ("secret"). Comparing one is an error, so it counts
-- as missing.
local function known(value)
  if issecretvalue and issecretvalue(value) then return nil end
  return value
end
ns.known = known

local function allKnown(count, first, ...)
  if count == 0 then return end
  return known(first), allKnown(count - 1, ...)
end
-- The same for everything a function returns.
function ns.allKnown(...) return allKnown(select("#", ...), ...) end

-- A link's item string ("item:2589:...", without colour and name) and the text in its brackets.
-- The link of crafted goods can also hold the id of the character who made them: it is taken out.
local links = {} -- those read before: the bags show the same ones again and again
function ns.splitLink(link)
  link = known(link)
  if type(link) ~= "string" then return end
  local parts = links[link]
  if not parts then
    local item, name = link:match("|H(item:[^|]*)|h%[(.-)%]|h")
    parts = { item = item and item:gsub("Player%-%d+%-%x+", ""), name = name ~= "" and name or nil }
    links[link] = parts
  end
  return parts.item, parts.name
end

-- Item string and name of a link; without a link the name the client knows for the item id.
function ns.describe(link, itemID)
  local item, name = ns.splitLink(link)
  return item, name or (itemID and known(C_Item.GetItemNameByID(itemID))) or nil
end

-- The number of the auctioneer or merchant the player talks to.
function ns.npc()
  local guid = known(UnitGUID("npc"))
  return guid and tonumber(guid:match("^%a+%-%d+%-%d+%-%d+%-%d+%-(%d+)%-"))
end

-- Handlers --------------------------------------------------------------------------------

-- Every handler runs on its own: an error in one becomes a record and never stops another.
local MAX_ERRORS = 20
local errors = 0

function ns.guard(where, handler, ...)
  local ok, text = pcall(handler, ...)
  if ok or errors >= MAX_ERRORS then return end
  errors = errors + 1
  text = tostring(text):sub(1, 200):gsub("[^ -~]", "?") -- else the cut can leave half a letter
  pcall(ns.record, "error", "where", where, "text", text)
end

local function runAll(list, ...)
  for _, entry in ipairs(list) do ns.guard(entry.where, entry.handler, ...) end
end

local frame, handlers = CreateFrame("Frame"), {}

-- An event this client does not know is left out, so a patch can switch off one recorder but
-- not the addon.
function ns.on(event, handler)
  if not handlers[event] then
    if not C_EventUtils.IsEventValid(event) then return end
    handlers[event] = {}
    frame:RegisterEvent(event)
  end
  table.insert(handlers[event], { where = event, handler = handler })
end

-- Nothing is recorded before the session has begun (Store.lua, PLAYER_LOGIN).
frame:SetScript("OnEvent", function(_, event, ...)
  if ns.started or event == "PLAYER_LOGIN" then runAll(handlers[event], ...) end
end)

-- `hooksecurefunc` only: the hook runs after the game's own function and cannot change it.
function ns.hook(owner, name, handler)
  if type(owner) ~= "table" or type(owner[name]) ~= "function" then return end
  hooksecurefunc(owner, name, function(...)
    if ns.started then ns.guard(name, handler, ...) end
  end)
end

function ns.after(seconds, where, handler)
  C_Timer.After(seconds, function() ns.guard(where, handler) end)
end

-- Visits ----------------------------------------------------------------------------------

-- A visit begins with the interaction event or with the window's own event, whichever comes
-- first, and ends with the first of their counterparts: one addon waited for MAIL_SHOW alone
-- and never saw it.
local INTERACTION = {
  [5] = "merchant",
  [8] = "bank",
  [17] = "mail",
  [21] = "auction",
  [67] = "bank",
  [68] = "bank",
}
local OPENED = {
  AUCTION_HOUSE_SHOW = "auction",
  BANKFRAME_OPENED = "bank",
  MAIL_SHOW = "mail",
  MERCHANT_SHOW = "merchant",
}
local CLOSED = {
  AUCTION_HOUSE_CLOSED = "auction",
  BANKFRAME_CLOSED = "bank",
  MAIL_CLOSED = "mail",
  MERCHANT_CLOSED = "merchant",
}

local begins, ends = {}, {}
ns.visit = {} -- kind -> a table of its own for as long as the window is open

-- `begin(visit)` and, if given, `finish(visit)` of one kind of window.
function ns.onVisit(kind, begin, finish)
  begins[kind] = begins[kind] or {}
  ends[kind] = ends[kind] or {}
  table.insert(begins[kind], { where = kind .. " begins", handler = begin })
  if finish then table.insert(ends[kind], { where = kind .. " ends", handler = finish }) end
end

local function beginVisit(kind)
  if not kind or ns.visit[kind] then return end
  local visit = { from = GetServerTime() }
  ns.visit[kind] = visit
  runAll(begins[kind] or {}, visit)
end

local function endVisit(kind)
  local visit = kind and ns.visit[kind]
  if not visit then return end
  ns.visit[kind] = nil
  runAll(ends[kind] or {}, visit)
end

ns.on("PLAYER_INTERACTION_MANAGER_FRAME_SHOW", function(kind) beginVisit(INTERACTION[kind]) end)
ns.on("PLAYER_INTERACTION_MANAGER_FRAME_HIDE", function(kind) endVisit(INTERACTION[kind]) end)
for event, kind in pairs(OPENED) do
  ns.on(event, function() beginVisit(kind) end)
end
for event, kind in pairs(CLOSED) do
  ns.on(event, function() endVisit(kind) end)
end

-- In and out of the world -------------------------------------------------------------------

-- When the player quits, bags and gold can read empty, so they are read only while this is true.
ns.inWorld = false
ns.on("PLAYER_ENTERING_WORLD", function() ns.inWorld = true end)

local leaves = {}
-- `handler()` writes down what cannot wait any longer when the character leaves the world.
function ns.onLeave(where, handler) table.insert(leaves, { where = where, handler = handler }) end

function ns.leaveWorld()
  ns.inWorld = false
  for _, kind in ipairs({ "auction", "merchant", "mail", "bank" }) do endVisit(kind) end
  runAll(leaves)
end
ns.on("PLAYER_LEAVING_WORLD", ns.leaveWorld)
