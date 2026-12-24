-- The auction house: purchases, bids, postings, cancellations, notices and the own auctions
-- (docs/spec/12-addon.md sections 4 and 5). Everything here watches what the player, or an
-- addon they use, does. The only request of our own is the list of the own auctions.
local _, ns = ...
local known, record = ns.known, ns.record
local AH = C_AuctionHouse

-- The visit -------------------------------------------------------------------------------

local LINEN_CLOTH = 2589

-- Our own questions for a deposit run through the hooks further down too; they do not count.
local asking = false
local function askDeposit(calculate, ...)
  asking = true
  local ok, copper = pcall(calculate, ...)
  asking = false
  return ok and known(copper) or nil
end

-- What tells the server which auction house this is; `complete` when nothing is missing.
local function describeHouse()
  local guid = known(UnitGUID("npc"))
  local npc = guid and tonumber(guid:match("^%a+%-%d+%-%d+%-%d+%-%d+%-(%d+)%-"))
  local faction = known((UnitFactionGroup("npc")))
  local maps, map = { n = 0 }, known(C_Map.GetBestMapForUnit("player"))
  while map and map > 0 and maps.n < 4 do
    maps.n = maps.n + 1
    maps[maps.n] = map
    local info = C_Map.GetMapInfo(map)
    map = info and info.parentMapID
  end
  -- the deposit rates of this house, whatever the player posts
  local probe = { n = 3 }
  for duration = 1, 3 do
    probe[duration] = askDeposit(AH.CalculateCommodityDeposit, LINEN_CLOTH, duration, 1000)
  end
  local complete = npc and faction and maps.n > 0 and probe[1] and probe[2] and probe[3]
  return complete, npc, faction, maps, probe
end

local function recordOpen()
  local complete, npc, faction, maps, probe = describeHouse()
  record("open", "npc", npc, "fac", faction, "maps", maps, "gold", GetMoney(), "probe", probe)
  return complete
end

-- Purchases -------------------------------------------------------------------------------

local quoted -- unit price and total of the last quote for the order that waits
local waitingSince -- when the player asked for something the server has not answered yet

ns.hook(AH, "StartCommoditiesPurchase", function(item, quantity)
  quoted, waitingSince = nil, GetTime()
  record("buy", "item", item, "qty", quantity)
end)
ns.on("COMMODITY_PRICE_UPDATED", function(unit, total)
  waitingSince = nil
  unit, total = known(unit), known(total)
  local quote = tostring(unit) .. "/" .. tostring(total)
  if quote == quoted then return end
  quoted = quote
  record("quote", "unit", unit, "total", total)
end)
ns.on("COMMODITY_PRICE_UNAVAILABLE", function()
  waitingSince = nil
  record("quote_no")
end)
ns.hook(AH, "ConfirmCommoditiesPurchase", function(item, quantity)
  waitingSince = GetTime()
  record("buy_yes", "item", item, "qty", quantity)
end)
ns.on("COMMODITY_PURCHASE_SUCCEEDED", function()
  waitingSince = nil
  record("buy_ok")
end)
ns.on("COMMODITY_PURCHASE_FAILED", function()
  waitingSince = nil
  record("buy_no")
end)

-- What the client knows about an auction by its id.
local function auctionInfo(id)
  local info = id and AH.GetAuctionInfoByID(id)
  if not info then return end
  local item = info.itemKey and known(info.itemKey.itemID)
  local link, name = ns.describe(info.itemLink, item)
  return item, link, name, known(info.buyoutAmount)
end

ns.hook(AH, "PlaceBid", function(id, amount)
  waitingSince = GetTime()
  local item, link, name, buyout = auctionInfo(known(id))
  record("bid", "id", id, "amount", amount, "item", item, "link", link, "name", name, "buyout", buyout)
end)
ns.on("AUCTION_HOUSE_PURCHASE_COMPLETED", function(id)
  id = known(id)
  if not id or id == 0 then return end -- 0 comes with every commodity purchase
  waitingSince = nil
  record("bid_ok", "id", id)
end)

-- Postings --------------------------------------------------------------------------------

-- The hook on a post runs after the call, and by then the bag slot is not always readable.
-- So we remember what the sell window asked the deposit for last.
local lastPiece, lastCommodity

local function itemInSlot(place)
  if type(place) ~= "table" or not place.bagID or not place.slotIndex then return end
  local info = C_Container.GetContainerItemInfo(place.bagID, place.slotIndex)
  if not info then return end
  local item = known(info.itemID)
  local link, name = ns.describe(info.hyperlink, item)
  return { id = item, link = link, name = name }
end

ns.hook(AH, "CalculateItemDeposit", function(place, duration)
  if asking then return end
  local item = itemInSlot(place)
  if not item then return end
  lastPiece = {
    bag = place.bagID,
    slot = place.slotIndex,
    item = item,
    deposit = askDeposit(AH.CalculateItemDeposit, place, duration, 1),
  }
end)
ns.hook(AH, "CalculateCommodityDeposit", function(item, duration, quantity)
  if asking then return end
  lastCommodity = { id = known(item), duration = duration, quantity = quantity }
end)

-- `deposit` is that of the whole post for a commodity, for other goods that of one piece: they
-- become one auction each.
local function recordPost(kind, commodity, place, duration, quantity, unit, bid)
  local item, deposit = itemInSlot(place), nil
  if commodity then
    local last = lastCommodity
    if not item and last and last.id and last.duration == duration and last.quantity == quantity then
      item = { id = last.id, name = known(C_Item.GetItemNameByID(last.id)) }
    end
    if item then deposit = askDeposit(AH.CalculateCommodityDeposit, item.id, duration, quantity) end
  elseif item then
    deposit = askDeposit(AH.CalculateItemDeposit, place, duration, 1)
  elseif lastPiece and lastPiece.bag == place.bagID and lastPiece.slot == place.slotIndex then
    item, deposit = lastPiece.item, lastPiece.deposit
  end
  item = item or {}
  record(
    kind,
    "com", commodity and 1 or nil,
    "item", item.id,
    "link", item.link,
    "name", item.name,
    "qty", quantity,
    "unit", unit,
    "bid", bid,
    "dur", duration,
    "dep", deposit
  )
end

for call, kind in pairs({ PostCommodity = "post", ConfirmPostCommodity = "post_yes" }) do
  ns.hook(AH, call, function(place, duration, quantity, unit)
    recordPost(kind, true, place, duration, quantity, unit)
  end)
end
for call, kind in pairs({ PostItem = "post", ConfirmPostItem = "post_yes" }) do
  ns.hook(AH, call, function(place, duration, quantity, bid, buyout)
    recordPost(kind, false, place, duration, quantity, buyout, bid)
  end)
end
ns.on("AUCTION_HOUSE_POST_WARNING", function() record("post_ask") end)
ns.on("AUCTION_HOUSE_AUCTION_CREATED", function(id)
  local item, link, name, unit = auctionInfo(known(id))
  record("post_ok", "id", id, "item", item, "link", link, "name", name, "unit", unit)
end)
for _, event in ipairs({ "AUCTION_HOUSE_POST_ERROR", "AUCTION_MULTISELL_FAILURE" }) do
  ns.on(event, function() record("post_no") end)
end

-- Cancellations, notices, gold ------------------------------------------------------------

ns.hook(AH, "CancelAuction", function(id) record("cancel", "id", id) end)
ns.on("AUCTION_CANCELED", function(id)
  id = known(id)
  if id and id ~= 0 then record("gone", "id", id) end
end)
ns.on("AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", function(what, _, id)
  record("notice", "what", what, "id", id)
end)
ns.on("PLAYER_MONEY", function()
  if ns.visit.auction then record("gold", "gold", GetMoney()) end
end)

-- Own auctions ----------------------------------------------------------------------------

local DAY = 86400
local ANSWER_TIME = 10 -- seconds after which we no longer wait for an answer to a purchase
local LOOKS_FOR_NAMES = 10

local listed, asked -- in this visit: the list has come, we have asked for it
local sentAt -- when anybody last sent a message to the auction house
local looks = 0

ns.on("AUCTION_HOUSE_THROTTLED_MESSAGE_SENT", function() sentAt = GetTime() end)

local function sameRow(a, b)
  if a.id ~= b.id or a.sold ~= b.sold or a.qty ~= b.qty or a.price ~= b.price then return false end
  -- two sales of one auction differ only in the time of their letter
  if a.sold == 0 or a.letter == b.letter then return true end
  return a.letter ~= nil and b.letter ~= nil and math.abs(a.letter - b.letter) <= 60
end

-- Each row is written once: the ones already written are remembered for two days, and each
-- remembered row stands for one row of the list.
local function readOwnAuctions()
  if not ns.visit.auction then return end
  local now, remembered, free = GetServerTime(), {}, {}
  for _, row in ipairs(ns.char.own or {}) do
    if now - row.t < 2 * DAY then
      remembered[#remembered + 1] = row
      free[row] = true
    end
  end
  ns.char.own = remembered
  local nameless = false
  for i = 1, AH.GetNumOwnedAuctions() do
    local info = AH.GetOwnedAuctionInfo(i)
    if info then
      local left = known(info.timeLeftSeconds)
      local row = {
        t = now,
        id = known(info.auctionID),
        sold = known(info.status) == Enum.AuctionStatus.Sold and 1 or 0,
        qty = known(info.quantity),
        price = known(info.buyoutAmount) or known(info.bidAmount),
        letter = left and now + left,
      }
      local old
      for _, candidate in ipairs(remembered) do
        if free[candidate] and sameRow(candidate, row) then
          old = candidate
          break
        end
      end
      if old then
        free[old] = nil
      else
        local item = info.itemKey and known(info.itemKey.itemID)
        local link, name = ns.describe(info.itemLink, item)
        if name or looks >= LOOKS_FOR_NAMES then
          remembered[#remembered + 1] = row
          record(
            "own",
            "id", row.id,
            "sold", row.sold,
            "item", item,
            "link", link,
            "name", name,
            "qty", row.qty,
            "price", row.price,
            "left", left
          )
        else
          nameless = true -- the client has not loaded the item yet
        end
      end
    end
  end
  if nameless then
    looks = looks + 1
    ns.after(0.5, "own auctions", readOwnAuctions)
  end
end

ns.on("OWNED_AUCTIONS_UPDATED", function()
  listed, looks = true, 0
  readOwnAuctions()
end)

-- Asks for the list once in a visit, when nobody has asked yet and nobody is in the way.
local function askForList(visit)
  if ns.visit.auction ~= visit or listed or asked then return end
  local now = GetTime()
  local quiet = not sentAt or now - sentAt >= 2
  local answered = not waitingSince or now - waitingSince >= ANSWER_TIME
  if quiet and answered and AH.IsThrottledMessageSystemReady() then
    asked = true
    AH.QueryOwnedAuctions({})
  else
    ns.after(0.5, "own auctions", function() askForList(visit) end)
  end
end

ns.onVisit("auction", function(visit)
  listed, asked, waitingSince = false, false, nil
  if not recordOpen() then
    ns.after(0.5, "auction house", function()
      if ns.visit.auction == visit then recordOpen() end
    end)
  end
  ns.after(2, "own auctions", function() askForList(visit) end)
end, function()
  record("close")
end)
