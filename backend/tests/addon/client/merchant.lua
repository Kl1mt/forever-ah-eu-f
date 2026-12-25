-- The merchant of the fake client. What is known about the real one is in docs/plan/FACTS.md
-- section 4b (A19, A26). Goods and gold change when the server answers, 0.2 seconds after a click.
local game = ...
local ANSWER = 0.2

local merchant = {
  -- { id, price, pack }, with `tokens` when they also cost another currency; a currency that he
  -- sells has `currency` instead of an id
  goods = {},
  -- { id, quantity, price, bonus, suffix }, the newest last; stays between two visits. `hides` is
  -- "price" or "link" while the client shows an entry without it.
  buyback = {},
}
game.merchant = merchant

-- What the client has not loaded yet has `loading`: goods lack name and link, the last sales also
-- show the price 0.
local function shown(entry) return entry and not entry.loading and game.itemName(entry[1]) ~= nil end

local function offered(i) return game.window.merchant and merchant.goods[i] or nil end

function GetMerchantNumItems() return game.window.merchant and #merchant.goods or 0 end
C_MerchantFrame = {}
function C_MerchantFrame.GetItemInfo(i)
  local good = offered(i)
  if not good then return end
  return {
    name = good.currency and "Token" or shown(good) and game.itemName(good[1]) or nil, texture = 134400,
    price = good[2], stackCount = good[3], numAvailable = -1, isPurchasable = true, isUsable = true,
    hasExtendedCost = good.tokens ~= nil, currencyID = good.currency, isQuestStartItem = false,
  }
end
function GetMerchantItemID(i) return offered(i) and offered(i)[1] or nil end
function GetMerchantItemLink(i)
  local good = offered(i)
  if good and good.currency then return ("|cffffffff|Hcurrency:%d:0|h[Token]|h|r"):format(good.currency) end
  return shown(good) and game.link(good[1]) or nil
end

function GetNumBuybackItems() return #merchant.buyback end
function GetBuybackItemInfo(i)
  local entry = merchant.buyback[i]
  if not entry then return end
  if not shown(entry) then return nil, nil, 0, 0, 0, false, false end
  local price = entry.hides == "price" and 0 or entry[3]
  return game.itemName(entry[1]) .. (entry[5] or ""), 134400, price, entry[2], 0, true, false
end
function GetBuybackItemLink(i)
  local entry = merchant.buyback[i]
  return shown(entry) and entry.hides ~= "link" and game.link(entry[1], entry[4], entry[5]) or nil
end

-- What the player does ---------------------------------------------------------------------------

local function pay(copper)
  game.player.gold = game.player.gold + copper
  game.fire("MERCHANT_UPDATE")
  game.fire("PLAYER_MONEY")
end

-- A right click on a stack.
function game.sell(bag, slot)
  game.after(ANSWER, function()
    local id, quantity, bonus, suffix = unpack(game.bags[bag][slot], 1, 4)
    local price = quantity * game.items[id].price
    table.insert(merchant.buyback, { id, quantity, price, bonus, suffix })
    if #merchant.buyback > 12 then table.remove(merchant.buyback, 1) end
    pay(price)
    game.put(bag, slot, nil)
  end)
end

-- Takes back a sale; the newest without `i`.
function game.buyBack(bag, slot, i)
  game.after(ANSWER, function()
    local id, quantity, price, bonus, suffix = unpack(table.remove(merchant.buyback, i), 1, 5)
    pay(-price)
    game.put(bag, slot, { id, quantity, bonus, suffix })
  end)
end

-- Buys `packs` of the merchant's goods number `i` into an empty slot.
function game.restock(bag, slot, i, packs)
  game.after(ANSWER, function()
    local id, price, pack = unpack(merchant.goods[i], 1, 3)
    pay(-price * packs)
    game.put(bag, slot, { id, pack * packs })
  end)
end
