-- The auction letters: sales, purchases, expired and cancelled auctions, refunds of bids
-- (docs/spec/12-addon.md section 6). They name the exact money. A letter has no number in the
-- game, so this file has to know a letter again when it sees it a second time. What lies in all
-- the letters is part of what the character holds (section 8).
--
-- Per character it remembers
--   letters  what it has written: `ends` (end of life, 30 days after the letter was sent), `list`
--            (the list that showed it last), `key` and `short` (its content, with and without
--            texts), `lang`, `rec` (the record's id); once a newer list has moved `ends`, also
--            `at`, the end by the list that showed it last
--   box      the last look: `time` and number `list` of the list, `lefts` (its days left)
--   still    that the days left stand still while the client keeps a list, once this was seen
--   updated  the time of the last update, when the list could not be read then
local _, ns = ...
local allKnown, record = ns.allKnown, ns.record

local DAY = 86400
local SAME = 0.25 -- seconds: the same end of life; the client's numbers move in steps of 0.16
local NEAR = 10 -- seconds: how far two lists can be apart
local DRIFT = 4 -- seconds: how far newer lists can move the end of a hidden letter
local LOOKS = 10 -- how often to look again while a letter is still loading

-- Reading one letter ------------------------------------------------------------------------

-- What the client can show in place of a text that it is still loading.
local LOADING = { [""] = true, [RETRIEVING_DATA or ""] = true, [RETRIEVING_ITEM_INFO or ""] = true }

-- One of the client's own texts ("Auction won: %s") as a pattern, so this works in every language.
local function patternOf(text)
  if type(text) ~= "string" then return end
  local pattern = text:gsub("%%%d?%$?([sd])", { s = "\1", d = "\2" })
  pattern = pattern:gsub("[%^%$%(%)%%%.%[%]%*%+%-%?]", "%%%0")
  return "^" .. pattern:gsub("\1", "(.*)"):gsub("\2", "(%%d+)") .. "$"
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
  if LOADING[subject] then subject = nil end
  payment = payment or 0
  return {
    sender = sender,
    subject = subject,
    money = money,
    left = left,
    -- how many slots are filled; goods that wait for a payment are not the character's yet
    goods = payment == 0 and goods or 0,
    -- only the game writes letters nobody can answer; a player's letter is never ours
    fromGame = not canReply and not returned and payment == 0,
  }
end

local function readGoods(index, count)
  local goods, complete = { n = 0 }, true
  for slot = 1, count > 0 and ATTACHMENTS_MAX_RECEIVE or 0 do
    if HasInboxItem(index, slot) then
      local _, item, _, quantity, _, _, isCurrency = allKnown(GetInboxItem(index, slot))
      local link, name = ns.splitLink(GetInboxItemLink(index, slot))
      if isCurrency then item = nil end -- the number of a currency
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
  if LOADING[name] then name = nil end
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
    complete = complete and header.subject ~= nil and name ~= nil and not waits,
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
-- earlier or later than before, all by the same time. This is the shift with which most of them
-- find a letter of the last look, each one of its own; the smallest if several are as good.
-- Returns the mean of their differences and how many they are.
local function shiftBetween(before, now)
  local most, shift = 0, 0
  for step = 0, 2 * NEAR * 12 do -- 0, 1/12 of a second, -1/12, 2/12, -2/12 and so on
    local guess = (step % 2 == 0 and -step or step + 1) / 24
    local at, count, sum = 1, 0, 0
    for _, letter in ipairs(now) do
      while before[at] and before[at].ends + guess < letter.ends - SAME do at = at + 1 end
      local old = before[at]
      if old and old.ends + guess <= letter.ends + SAME then
        at, count, sum = at + 1, count + 1, sum + letter.ends - old.ends
      end
    end
    if count > most then most, shift = count, sum / count end
  end
  return shift, most
end

-- How many letters show the days left that one of the last look showed. The numbers come back
-- from the saved file with 16 digits, so they are compared with seven decimals (0.01 s).
local function countSame(before, lefts)
  local have, same = {}, 0
  for _, left in ipairs(before) do
    local key = ("%.7f"):format(left)
    have[key] = (have[key] or 0) + 1
  end
  for _, left in ipairs(lefts) do
    local key = ("%.7f"):format(left)
    if (have[key] or 0) > 0 then have[key], same = have[key] - 1, same + 1 end
  end
  return same
end

local loading = {} -- the letters of this list that the last look could not read completely

-- The time and the number of the list. A list that shows no letter the last one did not show
-- keeps its number; then what is missing was taken. The client may keep a list for minutes, and
-- nobody could tell us whether the days left stand still then or go on. `lefts` are the days left
-- of all letters, `ours` those of the auction letters.
local function lookAtList(lefts, ours)
  local before, now = ns.char.box, GetServerTime()
  local look = { time = now, list = before and before.list + 1 or 1, lefts = lefts }
  ns.char.box = look
  if not before then return look end
  -- the list may have come while the mailbox was closed and read empty
  if ns.char.still and ns.char.updated then look.time = ns.char.updated end

  -- The auction letters decide whether it is still the last list, because the days left of a
  -- letter may change when it is read. For the same reason half of them are enough, unless as
  -- many agree on a shift.
  if #ours == 0 then ours = lefts end
  local same, new, shift, agree = countSame(before.lefts, ours), endsOf(look), 0, 0
  if same < #ours then shift, agree = shiftBetween(endsOf(before), new) end
  if same > agree and same * 2 >= #ours then
    -- no update since the last look, and a whole second later at least: they stand still
    if not ns.char.updated and now > before.time + 1 then ns.char.still = true end
    look.time, look.list = before.time, before.list
    return look
  end

  local found = 0
  pairUp(new, endsOf(before, shift), {}, SAME)
  for _, letter in ipairs(new) do found = found + (letter.entry and 1 or 0) end
  for _, entry in ipairs(ns.char.letters) do
    entry.at = entry.at or entry.ends
    entry.ends = math.max(entry.at - DRIFT, math.min(entry.at + DRIFT, entry.ends + shift))
  end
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
  pairUp(letters, entries, shown, SAME, function(entry, letter) return not letter.complete and inList(entry) end)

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
    end
    if entry then entry.ends, entry.list, entry.at = letter.ends, box.list, nil end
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
    look(true)
  end)
end

function look(later)
  ns.char.letters = ns.char.letters or {}
  local visit, count, total = ns.visit.mail, allKnown(GetInboxNumItems())
  count = count or 0

  local letters, lefts, ours = {}, {}, {}
  local goods, gold = ns.newGoods(), 0
  for i = 1, count do
    local header = readHeader(i)
    local letter = readLetter(i, header)
    lefts[#lefts + 1] = header.left
    for _, row in ipairs(letter and letter.goods or (readGoods(i, header.goods))) do
      ns.addGoods(goods, row[1], row[2], row[3])
    end
    if letter then
      if not letter.unsure then gold = gold + (letter.money or 0) end
      letters[#letters + 1] = letter
      ours[#ours + 1] = letter.left or error("a letter without days left", 0)
    end
  end
  -- An empty list may not have come yet, and a mailbox that closes or is closed reads empty. Each
  -- letter that is taken brings an update of its own, so only the last one can leave it empty.
  local emptied = count == 0 and visit and visit.shown and #ns.char.box.lefts <= 1
  -- That there was no letter at all is only sure when the client has told so in this visit and the
  -- mailbox is still open a second later.
  if count > 0 or emptied or later and visit and visit.told then
    local more = math.max((total or count) - count, 0) -- letters behind those of the list
    ns.setState("mail", { t = GetServerTime(), rows = goods, gold = gold, more = more })
  end
  if count == 0 and not emptied then return end

  local box = lookAtList(lefts, ours)
  ns.char.updated = nil
  if visit then visit.shown = true end
  for _, letter in ipairs(letters) do
    letter.ends, letter.seen = box.time + letter.left * DAY, box.time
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
  lookLater() -- first, because an error in `look` ends this function
  look()
end
ns.on("MAIL_INBOX_UPDATE", function()
  ns.char.updated = GetServerTime()
  if ns.visit.mail then ns.visit.mail.told = true end
  begin()
end)
ns.onVisit("mail", begin) -- the client may still have the list of the visit before
