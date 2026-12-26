-- Goods and gold of the character, counted in one way for the merchant, the stock and the letters
-- (docs/spec/12-addon.md sections 7 and 8).
local _, ns = ...
local known = ns.known

-- Goods are the same when item id and bonus ids are. Nothing else in a link counts: it holds the
-- level of the player, for example. Field 13 is the number of the bonus ids, which follow it.
local keys = {} -- those of the links seen before
function ns.keyOf(item, link)
  if not link then return item and tostring(item) end
  if not keys[link] then
    local fields = {}
    for field in link:gmatch(":([^:]*)") do fields[#fields + 1] = field end
    local key = { fields[1] }
    for i = 14, 13 + (tonumber(fields[13]) or 0) do key[#key + 1] = fields[i] end
    keys[link] = table.concat(key, ":")
  end
  return keys[link]
end

-- A list of rows { item, link, units }, one for all goods that are the same. `at` finds the row
-- of a `key`.
function ns.newGoods() return { n = 0, at = {} } end

function ns.addGoods(goods, item, link, units)
  local key = ns.keyOf(item, link)
  if not key or not units or units < 1 then return end
  local row = goods.at[key]
  if row then
    row[3] = row[3] + units
  else
    row = { n = 3, key = key, item, link, units }
    goods.n = goods.n + 1
    goods[goods.n], goods.at[key] = row, row
  end
end

-- Item ids of goods known to be grey. The quality is missing until the client has loaded an item,
-- so grey goods can be in one count and gone from the next.
ns.grey = {}

-- What lies in the bags `first` to `last` and is neither bound nor grey. nil when nobody can tell:
-- outside of the world, or while none of these bags has a slot.
function ns.countBags(first, last)
  if not ns.inWorld then return end
  local goods, slots, poor = ns.newGoods(), 0, Enum.ItemQuality.Poor
  for bag = first, last do
    local size = known(C_Container.GetContainerNumSlots(bag)) or 0
    slots = slots + size
    for slot = 1, size do
      local info = C_Container.GetContainerItemInfo(bag, slot)
      if info then
        local item = known(info.itemID)
        if item and known(info.quality) == poor then ns.grey[item] = true end
        if not ns.grey[item] and not known(info.isBound) then
          ns.addGoods(goods, item, ns.splitLink(info.hyperlink), known(info.stackCount))
        end
      end
    end
  end
  return slots > 0 and goods or nil
end

-- nil or false when nobody can tell.
function ns.gold() return ns.inWorld and known(GetMoney()) end
