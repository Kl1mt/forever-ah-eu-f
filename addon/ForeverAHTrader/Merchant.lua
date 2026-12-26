-- The merchant: one record for a visit, made of what changed in the bags
-- (docs/spec/12-addon.md section 7). Nothing is hooked and no single click followed, so goods
-- bought back, refused purchases and sales by other addons need no rule.
local _, ns = ...
local known = ns.known

-- The visit whose record is not written yet:
--   visit, npc      its table in `ns.visit`, and with whom it is
--   after           the number of the last record before it
--   before, now     the first and the last count of the bags
--   changed, noted  the goods whose number was not always the same: a list, and by key
--   sell, offer     by key: what the merchant paid for one, and { price, pack } he asks
--   gold            as last seen; `rise` and `fall` are the sums of what came and went
local shop

-- Looking -------------------------------------------------------------------------------------

local function unitsIn(goods, key) return goods.at[key] and goods.at[key][3] or 0 end

-- Every count is compared with the first one, so goods that are the same again at the end are
-- noted too.
local function countGoods()
  local now = ns.countBags(0, 5)
  if not now then return end
  shop.before, shop.now = shop.before or now, now
  for _, goods in ipairs({ shop.before, now }) do
    for _, row in ipairs(goods) do
      if not shop.noted[row.key] and unitsIn(shop.before, row.key) ~= unitsIn(now, row.key) then
        shop.noted[row.key] = true
        table.insert(shop.changed, row)
      end
    end
  end
end

local function readGold()
  local gold = ns.gold()
  if not gold then return end
  local more = gold - (shop.gold or gold)
  if more > 0 then shop.rise = shop.rise + more else shop.fall = shop.fall - more end
  shop.gold = gold
end

-- An entry without link or price has not loaded yet. A price stays when its entry has left the
-- list, because the goods may have been bought back.
local function readBuyback()
  for i = 1, known(GetNumBuybackItems()) or 0 do
    local _, _, price, units = ns.allKnown(GetBuybackItemInfo(i))
    local link = ns.splitLink(GetBuybackItemLink(i))
    if link and price and price > 0 and units and units > 0 then
      shop.sell[ns.keyOf(nil, link)] = math.floor(price / units + 0.5)
    end
  end
end

-- Only goods that cost gold and nothing else have a price the tool can use.
local function readOffers()
  for i = 1, known(GetMerchantNumItems()) or 0 do
    local info = C_MerchantFrame.GetItemInfo(i)
    if info and known(info.hasExtendedCost) == false then
      local price, pack = known(info.price), known(info.stackCount)
      local link = ns.splitLink(GetMerchantItemLink(i))
      local key = ns.keyOf(known(GetMerchantItemID(i)), link)
      if key and price and price > 0 and pack and pack > 0 then shop.offer[key] = { price, pack } end
    end
  end
end

-- The bags come first: another addon may sell in the very moment in which the window opens. After
-- the closing the goods can already be those of the next merchant.
local function look()
  countGoods()
  readGold()
  readBuyback()
  if ns.visit.merchant == shop.visit then readOffers() end
end

-- One visit -----------------------------------------------------------------------------------

local function write()
  local done, rows = shop, { n = 0 }
  shop = nil
  for _, row in ipairs(done.changed) do
    if not ns.grey[row[1]] then
      local units = unitsIn(done.now, row.key) - unitsIn(done.before, row.key)
      local offer = done.offer[row.key] or { 0, 0 }
      rows.n = rows.n + 1
      rows[rows.n] = { n = 6, row[1], row[2], units, done.sell[row.key] or 0, offer[1], offer[2] }
    end
  end
  if rows.n == 0 then return end
  ns.record(
    "shop",
    "from", done.visit.from,
    "after", done.after,
    "npc", done.npc,
    "rows", rows,
    "rise", done.rise,
    "fall", done.fall
  )
end

local function finish()
  if not shop then return end
  ns.guard("merchant", look) -- an error there must not cost the record
  write()
end

-- The last goods can arrive after the window has closed. So the visit goes on for a second, unless
-- another one begins: the window of a mailbox, for example, opens before the merchant's closes.
ns.onVisit("merchant", function(visit)
  finish()
  shop = {
    visit = visit,
    npc = ns.npc(),
    after = ForeverAHTraderDB.n,
    changed = {},
    noted = {},
    sell = {},
    offer = {},
    rise = 0,
    fall = 0,
  }
  look()
end, function()
  local closing = shop
  ns.after(1, "merchant", function()
    if shop == closing then finish() end
  end)
end)
for _, kind in ipairs({ "auction", "mail", "bank" }) do ns.onVisit(kind, finish) end
ns.onLeave("merchant", finish) -- by now the bags cannot be counted: the last count stands

for _, event in ipairs({ "BAG_UPDATE_DELAYED", "MERCHANT_UPDATE" }) do
  ns.on(event, function()
    if shop then look() end
  end)
end
ns.on("PLAYER_MONEY", function()
  if shop then readGold() end
end)
