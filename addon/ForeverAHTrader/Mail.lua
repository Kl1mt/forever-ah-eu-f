-- The auction letters: sales, purchases, expired and cancelled auctions, refunds of bids
-- (docs/spec/12-addon.md section 6). They name the exact money. A letter has no number in the
-- game, so this file has to know a letter again when it sees it a second time.
--
-- Per character it remembers
--   letters  what it has written: `ends` (end of life, 30 days after the letter was sent), `list`
--            (the list that showed it last), `key` and `short` (its content, with and without
--            texts), `lang`, `rec` (the record's id)
--   box      the last look: `time` and number `list` of the list, `lefts` (its days left)
--   still    that the days left stand still while the client keeps a list, once this was seen
--   updated  the time of the last update, when the list could not be read then
local _, ns = ...
local known, allKnown, record = ns.known, ns.allKnown, ns.record

local DAY = 86400
local SAME = 0.25 -- seconds: the same end of life; the client's numbers move in steps of 0.16
local NEAR = 10 -- seconds: how far two lists can be apart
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

local function write(letter, part)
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
    "seen", letter.seen,
    "left", letter.left,
    "att", letter.goods.n > 0 and letter.goods or nil,
    "part", part
  )
end

-- Two looks at the mailbox ---------------------------------------------------------------------

local function byEnd(a, b) return a.ends < b.ends end

-- Gives each letter without an entry the next free one that ends at most `gap` seconds before or
-- after it, and that `fits`. Both lists are in the order of their end.
local function pairUp(letters, entries, shown, gap, fits)
  local from = 1
  for _, letter in ipairs(letters) do
    while entries[from] and entries[from].ends < letter.ends - gap do from = from + 1 end
    local at = from
    while not letter.entry and entries[at] and entries[at].ends <= letter.ends + gap do
      local entry = entries[at]
      if not shown[entry] and (not fits or fits(entry, letter)) then
        letter.entry, shown[entry] = entry, true
      end
      at = at + 1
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
-- earlier or later than before, all by the same time: the gap most of them agree on, and of two
-- equally good ones the smaller.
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

-- Whether every letter shows the days left that one of the last look showed. The numbers come
-- back from the saved file with 16 digits, so they are compared with seven decimals (0.01 s).
local function isUnchanged(before, lefts)
  local have = {}
  for _, left in ipairs(before) do
    local key = ("%.7f"):format(left)
    have[key] = (have[key] or 0) + 1
  end
  for _, left in ipairs(lefts) do
    local key = ("%.7f"):format(left)
    if (have[key] or 0) == 0 then return false end
    have[key] = have[key] - 1
  end
  return true
end

local loading = {} -- the letters of this list that the last look could not read completely

-- The time and the number of the list. A list that shows no letter the last one did not show
-- keeps its number; then what is missing was taken. The client may keep a list for minutes, and
-- nobody could tell us whether the days left stand still then or go on.
local function lookAtList(lefts)
  local before, now = ns.char.box, GetServerTime()
  local look = { time = now, list = before and before.list + 1 or 1, lefts = lefts }
  ns.char.box = look
  if before and isUnchanged(before.lefts, lefts) then
    -- no update since the last look, and a whole second later at least: they stand still
    if #lefts > 0 and not ns.char.updated and now > before.time + 1 then ns.char.still = true end
    look.time, look.list = before.time, before.list
    return look
  end
  -- the list may have come while the mailbox was closed and read empty
  if ns.char.still and ns.char.updated then look.time = ns.char.updated end
  if not before then return look end

  local new, found = endsOf(look), 0
  local shift = shiftBetween(endsOf(before), new)
  pairUp(new, endsOf(before, shift), {}, SAME)
  for _, letter in ipairs(new) do found = found + (letter.entry and 1 or 0) end
  for _, entry in ipairs(ns.char.letters) do entry.ends = entry.ends + shift end
  for _, letter in ipairs(loading) do letter.ends = letter.ends + shift end
  if found == #new then look.list = before.list else loading = {} end
  return look
end

-- Knowing a letter again ------------------------------------------------------------------------

-- Finds each letter among those we know, writes the others and notes which ones were taken.
local function remember(letters, box)
  local entries, language, shown = ns.char.letters, GetLocale(), {}
  local function inList(entry) return entry.list == box.list end
  local function isEqual(entry, letter)
    if not letter.complete then return false end
    if entry.lang == language then return entry.key == letter.key end
    return entry.short == letter.short -- in another language the same letter has other texts
  end
  table.sort(letters, byEnd)
  table.sort(entries, byEnd)

  -- A list that is still the same shows only letters of the last look. These come first, because
  -- an equal letter of the same moment may be hidden.
  pairUp(letters, entries, shown, SAME, function(entry, letter) return inList(entry) and isEqual(entry, letter) end)
  pairUp(letters, loading, shown, SAME)
  -- after a /reload the client may load the texts of known letters again
  pairUp(letters, entries, shown, SAME, function(_, letter) return not letter.complete end)

  -- A letter read completely for the first time may be known from an earlier list.
  for _, letter in ipairs(letters) do
    if letter.complete and letter.entry and not letter.entry.rec then
      letter.entry, letter.wasLoading = nil, true
    end
  end
  local function fits(entry, letter) return isEqual(entry, letter) and not (letter.wasLoading and inList(entry)) end
  pairUp(letters, entries, shown, SAME, fits)
  pairUp(letters, entries, shown, NEAR, fits) -- the shift can be wrong when the lists have little in common

  local open = {}
  for _, letter in ipairs(letters) do
    local entry = letter.entry
    if letter.complete then
      if not entry then
        entry = { rec = write(letter) }
        entries[#entries + 1], shown[entry] = entry, true
      end
      entry.key, entry.short, entry.lang = letter.key, letter.short, language
    elseif not (entry and entry.rec) then
      open[#open + 1] = letter
      entry = nil
    end
    if entry then entry.ends, entry.list = letter.ends, box.list end
  end

  -- What this very list has shown and shows no more was taken or deleted. It is forgotten, so it
  -- can never stand for a later equal letter. Others may only be hidden behind newer letters.
  for _, letter in ipairs(loading) do
    if not shown[letter] and not letter.unsure then write(letter, 1) end -- as far as read
  end
  loading = open
  local now, kept = GetServerTime(), {}
  for _, entry in ipairs(entries) do
    if inList(entry) and not shown[entry] then
      record("taken", "of", entry.rec)
    elseif entry.ends + 2 * DAY > now then
      kept[#kept + 1] = entry
    end
  end
  ns.char.letters = kept
end

-- Looking ---------------------------------------------------------------------------------------

local looksLeft, timer = 0, false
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
  local visit, count = ns.visit.mail, known((GetInboxNumItems())) or 0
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
  local box = lookAtList(lefts)
  ns.char.updated = nil
  local letters = {}
  for i, header in ipairs(headers) do
    local letter = readLetter(i, header)
    if letter then
      letter.ends, letter.seen = box.time + letter.left * DAY, box.time
      letters[#letters + 1] = letter
    end
  end
  remember(letters, box)

  if #loading > 0 and looksLeft > 0 then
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
