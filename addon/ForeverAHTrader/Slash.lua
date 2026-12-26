-- `/fah` tells the player what has been recorded (docs/spec/12-addon.md section 10). The addon
-- says nothing else, ever. The counts and the last entries of a day are kept in the saved file,
-- so that a /reload does not lose them. They come from the records themselves: what the player
-- sees here was recorded, whichever addon made the trade.
local _, ns = ...
local known = ns.known

local ENTRIES = 5

-- Words -----------------------------------------------------------------------------------------

-- 19200 -> "1g 92s"
local function money(copper)
  local parts = {}
  for _, coin in ipairs({ { "g", 10000 }, { "s", 100 }, { "c", 1 } }) do
    local count = math.floor(copper / coin[2])
    copper = copper - count * coin[2]
    if count > 0 then parts[#parts + 1] = ("%.0f%s"):format(count, coin[1]) end
  end
  return #parts > 0 and table.concat(parts, " ") or "0c"
end

-- "bought", 20, "Silk Cloth", 19200 -> "bought 20 Silk Cloth for 1g 92s"
local function describe(what, units, name, copper)
  local text = what .. " "
  if units and units > 1 then text = text .. ("%.0f "):format(units) end
  text = text .. (name or "something") -- a call the hooks did not see leaves the item unknown
  return copper and text .. " for " .. money(copper) or text
end

local function many(count, word) return ("%.0f %s%s"):format(count, word, count == 1 and "" or "s") end

-- Today -----------------------------------------------------------------------------------------

-- The table of the player's local day. A new day begins with an empty one.
local function today()
  local now, day = ForeverAHTraderDB.today, date("%Y-%m-%d", GetServerTime())
  if not now or now.day ~= day then
    now = { day = day, purchases = 0, sales = 0, posts = 0, crafts = 0, errors = 0, last = {} }
    ForeverAHTraderDB.today = now
  end
  return now
end

local function count(what, entry)
  local now = today()
  now[what] = now[what] + 1
  table.insert(now.last, date("%H:%M", GetServerTime()) .. " " .. entry)
  if #now.last > ENTRIES then table.remove(now.last, 1) end
end

-- The next purchase can begin before the answer to the last one has come.
local total, order -- the last quote, and what the player agreed to
ns.onRecord("quote", function(quote) total = quote.total end)
ns.onRecord("buy_yes", function(buy) order = { item = buy.item, units = buy.qty, total = total } end)
ns.onRecord("buy_no", function() order = nil end)
ns.onRecord("buy_ok", function()
  local bought = order or { total = total }
  local name = bought.item and known(C_Item.GetItemNameByID(bought.item))
  count("purchases", describe("bought", bought.units, name, bought.total))
  order = nil
end)

local bids = {} -- by auction
ns.onRecord("bid", function(bid) bids[bid.id or 0] = bid end)
ns.onRecord("bid_ok", function(won)
  local bid = bids[won.id] or {}
  count("purchases", describe("bought", 1, bid.name, bid.amount))
end)

ns.onRecord("letter", function(letter)
  if letter.what == "sold" then count("sales", describe("sold", letter.count, letter.name, letter.bid)) end
end)

-- A post of several pieces makes several auctions, so only the first `post_ok` after it counts.
local post
ns.onRecord("post", function(fields) post = fields end)
ns.onRecord("post_no", function() post = nil end)
ns.onRecord("post_ok", function()
  if not post then return end
  local entry = describe("posted", post.qty, post.name, post.unit)
  count("posts", post.unit and (post.qty or 1) > 1 and entry .. " each" or entry)
  post = nil
end)

ns.onRecord("cast", function(cast)
  count("crafts", describe("crafted", 1, known(C_Spell.GetSpellName(cast.spell))))
end)

local function countError()
  local now = today()
  now.errors = now.errors + 1
end
-- An error in there must not become a record: that one would be counted too, and fail again.
ns.onRecord("error", function() pcall(countError) end)

-- The command -----------------------------------------------------------------------------------

local function tell()
  if not ns.started then
    print("Forever AH Trader records nothing: the game does not say which character this is. Try /reload.")
    return
  end
  local now, oldest = today(), ns.oldest()
  print("Forever AH Trader " .. (ns.version or ""))
  print(("Today: %s, %s, %s, %s"):format(
    many(now.purchases, "purchase"), many(now.sales, "sale letter"), many(now.posts, "post"), many(now.crafts, "craft")
  ))
  for _, entry in ipairs(now.last) do print(entry) end
  if oldest then print("Oldest record in the file: " .. date("%Y-%m-%d %H:%M", oldest)) end
  if now.errors > 0 then
    print(("Warning: %s today. Some trades may be missing."):format(many(now.errors, "error")))
  end
  print("Type /reload or log out, then upload the file in the tool.")
end

SLASH_FOREVERAHTRADER1 = "/fah"
SlashCmdList.FOREVERAHTRADER = function() ns.guard("/fah", tell) end
