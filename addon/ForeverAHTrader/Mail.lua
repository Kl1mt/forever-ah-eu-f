-- The auction letters: sales, purchases, expired and cancelled auctions, refunds of bids
-- (docs/spec/12-addon.md section 6). They name the exact money. A letter has no number in the
-- game, so this file has to know a letter again when it sees it a second time.
--
-- Per character it remembers
--   letters  what it has written: `ends` (end of life, 30 days after the letter was sent), `list`
--            (the list that showed it last), `key` and `short` (its content, with and without
--            texts), `lang`, `rec` (the record's id)
--   box      the last look: `time` and number `list` of the list, `lefts` (its days left)
--   updated  the time of the last update, when the list could not be read then
local _, ns = ...
local allKnown, record = ns.allKnown, ns.record

local DAY = 86400
local SAME = 0.25 -- seconds: the same end of life; the client's numbers move in steps of 0.16
local NEAR = 10 -- seconds: how far two lists can be apart
local FULL = 50 -- letters: a shorter list hides nothing
local LOOKS = 10 -- how often to look again while a letter is still loading

-- Reading one letter ------------------------------------------------------------------------

-- One of the client's own texts ("Auction won: %s") as a pattern, so this works in every language.
local function patternOf(text)
  if type(text) ~= "string" then return end
  local pattern = text:gsub("%%%d?%$?([sd])", { s = "\1", d = "\2" })
  pattern = pattern:gsub("[%^%$%(%)%%%.%[%]%*%+%-%?]", "%%%0")
  return "^" .. pattern:gsub("\1", "(.+)"):gsub("\2", "(%%d+)") .. "$"
end
local STACK = patternOf(AUCTION_MAIL_ITEM_STACK or "%s (%d)") -- "Linen Cloth (20)"

-- Two of these texts are equal in one language, so the invoice is asked first.
local SUBJECTS = {}
for _, subject in ipairs({
  { "sold", "AUCTION_SOLD_MAIL_SUBJECT" },
  { "won", "AUCTION_WON_MAIL_SUBJECT" },
  { "expired", "AUCTION_EXPIRED_MAIL_SUBJECT" },
  { "cancelled", "AUCTION_REMOVED_MAIL_SUBJECT" },
  { "outbid", "AUCTION_OUTBID_MAIL_SUBJECT" },
}) do
  local pattern = patternOf(_G[subject[2]])
  if pattern then SUBJECTS[#SUBJECTS + 1] = { what = subject[1], pattern = pattern } end
end

-- What happened, the item's name and, when the subject names them, its units.
local function readSubject(text)
  for _, subject in ipairs(SUBJECTS) do
    local name = text:match(subject.pattern)
    if name then
      local item, units = name:match(STACK)
      return subject.what, item or name, tonumber(units)
    end
  end
end

local function readHeader(index)
  local _, _, sender, subject, money, payment, left, goods, _, returned, _, canReply =
    allKnown(GetInboxHeaderInfo(index))
  if subject == "" or subject == RETRIEVING_DATA then subject = nil end -- not loaded yet
  return {
    sender = sender,
    subject = subject,
    money = money,
    left = left or 0,
    goods = goods or 0, -- how many slots are filled
    -- only the game writes letters nobody can answer; a player's letter is never ours
    fromGame = not canReply and not returned and (payment or 0) == 0,
  }
end

local function readGoods(index, count)
  local goods, complete = { n = 0 }, true
  for slot = 1, count > 0 and ATTACHMENTS_MAX_RECEIVE or 0 do
    if HasInboxItem(index, slot) then
      local _, item, _, quantity = allKnown(GetInboxItem(index, slot))
      local link, name = ns.splitLink(GetInboxItemLink(index, slot))
      if not name then complete = false end
      goods.n = goods.n + 1
      goods[goods.n] = { n = 4, item, link, quantity, name }
    end
  end
  return goods, complete
end

-- nil for a letter that is none of the auction house's. `unsure` when that cannot be told yet.
local function readLetter(index, header)
  local kind, item, _, bid, buyout, deposit, cut, _, _, _, count = allKnown(GetInboxInvoiceInfo(index))
  if not kind and not header.fromGame then return end
  local what, name, units
  if header.subject then what, name, units = readSubject(header.subject) end
  if kind == "seller" then
    what = "sold"
  elseif kind == "buyer" then
    what = "won"
  elseif kind then
    what = nil -- "seller_temp_invoice": sold, not paid out yet
  elseif header.subject and not what then
    return
  else
    -- no invoice, or not yet: what the client gives instead are zeros
    bid, buyout, deposit, cut, count = nil, nil, nil, nil, units
  end
  if kind then name = item end
  local goods, complete = readGoods(index, header.goods)
  local waits = not kind and (what == "sold" or what == "won") -- these always have an invoice
  local letter = {
    kind = kind,
    what = what,
    sender = header.sender,
    name = name,
    count = count,
    bid = bid,
    buyout = buyout,
    deposit = deposit,
    cut = cut,
    money = header.money,
    left = header.left,
    goods = goods,
    unsure = not kind and not header.subject,
    complete = complete and header.subject ~= nil and not waits and (not kind or (item or "") ~= ""),
  }
  local numbers = { kind or "", what or "", count or 0, bid or 0, buyout or 0, deposit or 0, cut or 0 }
  letter.short = table.concat(numbers, "|")
  letter.key = letter.short .. "|" .. (kind and item or header.subject or "")
  return letter
end

local function write(letter, seen, part)
  return record(
    "letter",
    "type", letter.kind,
    "what", letter.what,
    "from", letter.sender,
    "name", letter.name,
    "count", letter.count,
    "bid", letter.bid,
    "buyout", letter.buyout,
    "dep", letter.deposit,
    "cut", letter.cut,
    "gold", letter.money,
    "seen", seen,
    "left", letter.left,
    "att", letter.goods.n > 0 and letter.goods or nil,
    "part", part
  )
end

-- Two looks at the mailbox ---------------------------------------------------------------------

local function byEnd(a, b) return a.ends < b.ends end

-- Gives each letter without a partner the next free one of `others` that ends at most `gap`
-- seconds before or after it, but none of the list `except`. Both are in the order of their end.
local function pairUp(letters, others, taken, gap, except)
  local at = 1
  for _, letter in ipairs(letters) do
    if not letter.known then
      local old = others[at]
      while old and (taken[old] or except and old.list == except or old.ends < letter.ends - gap) do
        at = at + 1
        old = others[at]
      end
      if old and old.ends <= letter.ends + gap then
        letter.known, taken[old] = old, true
        at = at + 1
      end
    end
  end
end

-- The letters of a look with their end of life, `shift` seconds later.
local function endsOf(look, shift)
  local out = {}
  for i, left in ipairs(look.lefts) do out[i] = { ends = look.time + left * DAY + (shift or 0) } end
  table.sort(out, byEnd)
  return out
end

-- Each list counts the days left from its own moment, so in a new list all letters seem to end
-- earlier or later than before, all by the same time: the gap most of them agree on.
local function shiftBetween(before, now)
  local votes, sums = {}, {}
  for _, old in ipairs(before) do
    for _, new in ipairs(now) do
      local gap = new.ends - old.ends
      if math.abs(gap) <= NEAR then
        local step = math.floor(gap / SAME + 0.5)
        votes[step], sums[step] = (votes[step] or 0) + 1, (sums[step] or 0) + gap
      end
    end
  end
  local most, shift, nearest = 0, 0, 0
  for step in pairs(votes) do
    local count, sum = 0, 0
    for near = step - 1, step + 1 do
      count, sum = count + (votes[near] or 0), sum + (sums[near] or 0)
    end
    if count > most or count == most and math.abs(step) < nearest then
      most, shift, nearest = count, sum / count, math.abs(step)
    end
  end
  return shift
end

-- How many letters show the same days left as before. The numbers come back from the saved file
-- with 16 digits, so they are compared with seven decimals (0.01 seconds).
local function countUnchanged(before, lefts)
  local have, unchanged = {}, 0
  for _, left in ipairs(before) do
    local key = ("%.7f"):format(left)
    have[key] = (have[key] or 0) + 1
  end
  for _, left in ipairs(lefts) do
    local key = ("%.7f"):format(left)
    if (have[key] or 0) > 0 then
      have[key] = have[key] - 1
      unchanged = unchanged + 1
    end
  end
  return unchanged
end

-- The shift from the look `before`, and how many of the letters it showed too.
local function compare(before, look)
  local new, found = endsOf(look), 0
  local shift = shiftBetween(endsOf(before), new)
  pairUp(new, endsOf(before, shift), {}, SAME)
  for _, letter in ipairs(new) do found = found + (letter.known and 1 or 0) end
  return shift, found
end

local loading = {} -- the letters the last look could not read completely

-- The client may keep its list for minutes. We do not know whether the days left stand still
-- then or go on, so what explains more letters counts: standing still means that the time of the
-- list stays that of the first look at it. Returns the look, and whether it shows no letter that
-- the last one did not show; then what is missing was taken.
local function lookAtList(lefts)
  local before, now = ns.char.box, GetServerTime()
  local look = { time = now, list = before and before.list + 1 or 1, lefts = lefts }
  ns.char.box = look
  if not before then return look, false end

  local unchanged = countUnchanged(before.lefts, lefts)
  if unchanged == #lefts then
    look.time, look.list = before.time, before.list
    return look, true
  end
  local shift, found = compare(before, look)
  if ns.char.updated and found * 2 <= #lefts then
    -- the list may have come while the mailbox was closed and read empty
    look.time = ns.char.updated
    local otherShift, otherFound = compare(before, look)
    if otherFound > found then
      shift, found = otherShift, otherFound
    else
      look.time = now
    end
  end
  if unchanged >= found and unchanged * 2 > #lefts then
    look.time = before.time
    return look, false
  end
  for _, letter in ipairs(ns.char.letters) do letter.ends = letter.ends + shift end
  for _, letter in ipairs(loading) do letter.ends = letter.ends + shift end
  if found == #lefts then look.list = before.list end
  return look, found == #lefts
end

-- Knowing a letter again ------------------------------------------------------------------------

local function addTo(groups, content, letter)
  groups[content] = groups[content] or {}
  table.insert(groups[content], letter)
  return #groups[content] == 1
end

local function writeNew(letters, box, shown)
  local language, known = GetLocale(), {}
  for _, old in ipairs(ns.char.letters) do
    -- in another language the same letter has other texts
    addTo(known, old.lang == language and old.key or old.short, old)
  end
  local groups, order = {}, {}
  for _, letter in ipairs(letters) do
    if addTo(groups, letter.key, letter) then order[#order + 1] = letter end
  end
  for _, first in ipairs(order) do
    local group, remembered = groups[first.key], known[first.key] or {}
    for _, old in ipairs(known[first.short] or {}) do remembered[#remembered + 1] = old end
    table.sort(group, byEnd)
    table.sort(remembered, byEnd)
    pairUp(group, remembered, shown, SAME)
    -- the shift can be wrong when two lists have few letters in common
    pairUp(group, remembered, shown, NEAR, box.list)
    for _, letter in ipairs(group) do
      local entry = letter.known
      if not entry then
        entry = { rec = write(letter, box.time) }
        shown[entry] = true
        table.insert(ns.char.letters, entry)
      end
      entry.ends, entry.list = letter.ends, box.list
      entry.key, entry.short, entry.lang = letter.key, letter.short, language
    end
  end
end

-- A letter this same list has shown and shows no more was taken or deleted, and so was one that
-- is missing from a list too short to hide any. It is forgotten, so it can never stand for a
-- later equal letter.
local function forgetTaken(box, shown, hidden)
  local now, kept = GetServerTime(), {}
  local short = hidden == 0 and #box.lefts < FULL
  for _, old in ipairs(ns.char.letters) do
    local gone = not shown[old] and (short or old.list == box.list)
    if gone then
      -- it may be a letter whose texts the client is loading again
      for _, letter in ipairs(loading) do
        if math.abs(letter.ends - old.ends) <= SAME then gone = false end
      end
    end
    if gone then
      record("taken", "of", old.rec)
    elseif old.ends + 2 * DAY > now then
      kept[#kept + 1] = old
    end
  end
  ns.char.letters = kept
end

-- Looking ---------------------------------------------------------------------------------------

local looksLeft, timer = 0, false

-- After a /reload the client may load the texts of a letter again that we have written before.
local function isRemembered(letter)
  for _, old in ipairs(ns.char.letters) do
    if math.abs(old.ends - letter.ends) <= SAME then return true end
  end
end

-- A letter that was taken before it had loaded is written as far as it was read.
local function writeLost(box)
  table.sort(loading, byEnd)
  pairUp(loading, endsOf(box), {}, SAME)
  for _, letter in ipairs(loading) do
    if not letter.known and not letter.unsure and not isRemembered(letter) then
      write(letter, box.time, 1)
    end
  end
end

local look

local function lookLater()
  if timer then return end
  timer = true
  ns.after(1, "letters", function()
    timer = false
    look()
  end)
end

function look()
  ns.char.letters = ns.char.letters or {}
  local visit = ns.visit.mail
  local count, total = allKnown(GetInboxNumItems())
  count, total = count or 0, total or 0
  if count > 0 then
    if visit then visit.shown = true end
  elseif not (visit and visit.shown) then
    return -- the list has not come yet, or a closed mailbox reads empty
  end

  local headers, lefts = {}, {}
  for i = 1, count do
    headers[i] = readHeader(i)
    lefts[i] = headers[i].left
  end
  local box, nothingNew = lookAtList(lefts)
  ns.char.updated = nil
  local whole, open = {}, {}
  for i, header in ipairs(headers) do
    local letter = readLetter(i, header)
    if letter then
      letter.ends = box.time + letter.left * DAY
      table.insert(letter.complete and whole or open, letter)
    end
  end

  if nothingNew then writeLost(box) end
  loading = open
  local shown = {}
  writeNew(whole, box, shown)
  forgetTaken(box, shown, total - count)

  if #open > 0 and looksLeft > 0 then
    looksLeft = looksLeft - 1
    lookLater()
  end
end

-- The calls that take a letter are not hooked: other addons replace them, and this is enough.
local function begin()
  looksLeft = LOOKS
  look()
  lookLater()
end
ns.on("MAIL_INBOX_UPDATE", function()
  ns.char.updated = GetServerTime()
  begin()
end)
ns.onVisit("mail", begin) -- the client may still have the list of the visit before
