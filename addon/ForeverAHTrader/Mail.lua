-- The auction letters: sales, purchases, expired and cancelled auctions, refunds of bids
-- (docs/spec/12-addon.md section 6). They name the exact money. A letter has no number in the
-- game, so this file has to know a letter again when it sees it a second time.
--
-- Per character it remembers
--   letters  what it has written: `ends` (end of life, 30 days after the letter was sent), `list`
--            (the list that showed it last), `key` and `short` (its content, with and without
--            texts), `lang`, `rec` (the record's id)
--   box      the last look: `time` and number `list` of the list, `lefts` (its days left)
local _, ns = ...
local allKnown, record = ns.allKnown, ns.record

local DAY = 86400
local SAME = 0.05 -- seconds: one list shows the same number again
local NEAR = 10 -- seconds: the same letter in a newer list
local LOOKS = 10 -- how often to look again while a letter is still loading

-- Reading one letter ------------------------------------------------------------------------

-- The client's own auction texts ("Auction won: %s") as patterns, so this works in every
-- language. Two of them are equal in one language, so the invoice is asked first.
local SUBJECTS = {}
for _, subject in ipairs({
  { "sold", "AUCTION_SOLD_MAIL_SUBJECT" },
  { "won", "AUCTION_WON_MAIL_SUBJECT" },
  { "expired", "AUCTION_EXPIRED_MAIL_SUBJECT" },
  { "cancelled", "AUCTION_REMOVED_MAIL_SUBJECT" },
  { "outbid", "AUCTION_OUTBID_MAIL_SUBJECT" },
}) do
  local what, text = subject[1], _G[subject[2]]
  if type(text) == "string" then
    local pattern, places = text:gsub("%%%d?%$?s", "\1")
    pattern = pattern:gsub("[%^%$%(%)%%%.%[%]%*%+%-%?]", "%%%0"):gsub("\1", "(.+)")
    if places == 1 then SUBJECTS[#SUBJECTS + 1] = { what = what, pattern = "^" .. pattern .. "$" } end
  end
end

local function readSubject(text)
  for _, subject in ipairs(SUBJECTS) do
    local name = text:match(subject.pattern)
    if name then return subject.what, name end
  end
end

local function readHeader(index)
  local _, _, sender, subject, money, payment, left, _, _, returned, _, canReply =
    allKnown(GetInboxHeaderInfo(index))
  if subject == "" or subject == RETRIEVING_DATA then subject = nil end -- not loaded yet
  return {
    sender = sender,
    subject = subject,
    money = money,
    left = left or 0,
    -- only the game writes letters nobody can answer; a player's letter is never ours
    fromGame = not canReply and not returned and (payment or 0) == 0,
  }
end

local function readAttachments(index)
  local goods, complete = { n = 0 }, true
  for slot = 1, ATTACHMENTS_MAX_RECEIVE do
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
  local what, name
  if header.subject then what, name = readSubject(header.subject) end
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
    bid, buyout, deposit, cut, count = nil, nil, nil, nil, nil
  end
  if kind then name = item end
  local goods, complete = readAttachments(index)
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

-- The list ------------------------------------------------------------------------------------

-- How many of `lefts` were there before. The numbers come back from the saved file with 16
-- digits, so they are compared with seven decimals (0.01 seconds).
local function countKept(before, lefts)
  local have, kept = {}, 0
  for _, left in ipairs(before) do
    local key = ("%.7f"):format(left)
    have[key] = (have[key] or 0) + 1
  end
  for _, left in ipairs(lefts) do
    local key = ("%.7f"):format(left)
    if (have[key] or 0) > 0 then
      have[key] = have[key] - 1
      kept = kept + 1
    end
  end
  return kept
end

-- The client may keep its list for minutes, and the days left then stand still. So the time of
-- a list is that of the first look at it. Returns the look and whether the list is the last one.
local function lookAtList(lefts)
  local before = ns.char.box
  local same = before ~= nil and (#lefts == 0 or countKept(before.lefts, lefts) * 2 > #lefts)
  if same then
    before.lefts = lefts
  else
    ns.char.box = { time = GetServerTime(), list = (before and before.list or 0) + 1, lefts = lefts }
  end
  return ns.char.box, same
end

-- Knowing a letter again ----------------------------------------------------------------------

local function byEnd(a, b) return a.ends < b.ends end

-- Gives each of these letters of one content its remembered partner (`letter.known`), or none.
local function pairUp(letters, remembered, list, shown)
  -- first what this same list has shown before
  for _, letter in ipairs(letters) do
    for _, old in ipairs(remembered) do
      if not shown[old] and old.list == list and math.abs(old.ends - letter.ends) < SAME then
        letter.known, shown[old] = old, true
        break
      end
    end
  end
  -- then the others with those of earlier lists, both in the order of their end of life
  table.sort(letters, byEnd)
  table.sort(remembered, byEnd)
  local at = 1
  for _, letter in ipairs(letters) do
    if not letter.known then
      local old = remembered[at]
      while old and (shown[old] or old.list == list or old.ends < letter.ends - NEAR) do
        at = at + 1
        old = remembered[at]
      end
      if old and old.ends <= letter.ends + NEAR then
        letter.known, shown[old] = old, true
        at = at + 1
      end
    end
  end
end

local function writeNew(letters, box, shown)
  local groups, order, language = {}, {}, GetLocale()
  for _, letter in ipairs(letters) do
    if not groups[letter.key] then
      groups[letter.key] = {}
      order[#order + 1] = letter.key
    end
    table.insert(groups[letter.key], letter)
  end
  for _, key in ipairs(order) do
    local group, remembered = groups[key], {}
    for _, old in ipairs(ns.char.letters) do
      -- in another language the same letter has other texts
      if old.lang == language and old.key == key or old.lang ~= language and old.short == group[1].short then
        remembered[#remembered + 1] = old
      end
    end
    pairUp(group, remembered, box.list, shown)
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

-- A letter this same list has shown and shows no more was taken or deleted. It is forgotten, so
-- it can never stand for a later equal letter. One missing from a new list may only be hidden
-- behind newer letters.
local function forgetTaken(box, shown, loading)
  local now, kept = GetServerTime(), {}
  for _, old in ipairs(ns.char.letters) do
    local gone = old.list == box.list and not shown[old]
    if gone then
      -- it may be a letter whose texts the client is loading again
      for _, letter in ipairs(loading) do
        if math.abs(letter.ends - old.ends) <= NEAR then gone = false end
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

local loading = {} -- the letters the last look could not read completely
local looksLeft, timer = 0, false

-- A letter that was taken before it had loaded is written as far as it was read.
local function writeLost(lefts, seen)
  local here = {}
  for _, left in ipairs(lefts) do here[left] = (here[left] or 0) + 1 end
  for _, letter in ipairs(loading) do
    if (here[letter.left] or 0) > 0 then
      here[letter.left] = here[letter.left] - 1
    elseif not letter.unsure then
      write(letter, seen, 1)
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
  local visit, count = ns.visit.mail, allKnown(GetInboxNumItems()) or 0
  if count > 0 then
    if visit then visit.shown = true end
  elseif not (visit and visit.shown) then
    return -- the list has not come yet
  end

  local headers, lefts = {}, {}
  for i = 1, count do
    headers[i] = readHeader(i)
    lefts[i] = headers[i].left
  end
  local box, same = lookAtList(lefts)
  local whole, open = {}, {}
  for i, header in ipairs(headers) do
    local letter = readLetter(i, header)
    if letter then
      letter.ends = box.time + letter.left * DAY
      table.insert(letter.complete and whole or open, letter)
    end
  end

  if same then writeLost(lefts, box.time) end
  loading = open
  local shown = {}
  writeNew(whole, box, shown)
  forgetTaken(box, shown, open)

  if #open > 0 and looksLeft > 0 then
    looksLeft = looksLeft - 1
    lookLater()
  end
end

-- The calls that take a letter are not hooked: other addons replace them, and this is enough.
ns.on("MAIL_INBOX_UPDATE", function()
  looksLeft = LOOKS
  look()
  lookLater()
end)
