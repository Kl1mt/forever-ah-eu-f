-- What the character holds: gold, bags and bank, each as it was seen last (docs/spec/12-addon.md
-- section 8). Mail.lua adds the letters.
local _, ns = ...

local function keepGold()
  local gold = ns.gold()
  if gold then ns.setState("gold", { t = GetServerTime(), gold = gold }) end
end

local function keepGoods(name, first, last)
  local goods = ns.countBags(first, last)
  if goods then ns.setState(name, { t = GetServerTime(), rows = goods }) end
end

local function keepBags() keepGoods("bags", 0, 5) end

-- The tabs of the bank can read empty from elsewhere, and where the account's bank opens alone.
local function keepBank()
  if ns.visit.bank and C_Bank.CanViewBank(Enum.BankType.Character) then keepGoods("bank", 6, 14) end
end

ns.on("PLAYER_MONEY", keepGold)
ns.on("BAG_UPDATE_DELAYED", keepBags)
ns.on("BAG_UPDATE_DELAYED", keepBank)

-- The client may still be loading when the world or the bank opens: its bags can read empty then,
-- and no event says when the quality of the goods is there.
ns.on("PLAYER_ENTERING_WORLD", function()
  ns.after(2, "gold", keepGold)
  ns.after(2, "bags", keepBags)
end)
ns.onVisit("bank", function() ns.after(1, "bank", keepBank) end)
