-- The mailbox of the fake client, with a server behind it. What is known about the real one is
-- in docs/plan/FACTS.md section 4b (A11 to A15, A25); what is not known is a setting.
local game = ...
local floor, random = math.floor, math.random
local DAY = 86400

local mail = {
  box = {}, -- the letters on the server, newest first
  letters = {}, -- every letter ever sent
  settings = {
    fastest = 0.05, -- seconds a message needs in one direction
    slowest = 0.35,
    listed = 100, -- letters in a list
    pause = 60, -- seconds between two lists
    lateInvoice = 0.02, -- share of the letters whose invoice, subject or goods load later
    lateSubject = 0.01,
    lateGoods = 0.02,
    latest = 1.2, -- seconds this takes at most
    readsEmpty = false, -- a closed mailbox reads empty
    keepsList = true, -- the client keeps its list over a /reload
    loadsAgain = false, -- and loads the texts again then
    countsDown = false, -- the days left go on while the client keeps a list
  },
}
game.mail = mail
ATTACHMENTS_MAX_RECEIVE = 16

-- Texts ---------------------------------------------------------------------------------------

local TEXTS = {
  enUS = {
    sold = "Auction successful: %s",
    won = "Auction won: %s",
    expired = "Auction expired: %s",
    cancelled = "Auction cancelled: %s",
    outbid = "Outbid on %s",
    pending = "Sale Pending: %s",
    loading = "Retrieving data",
  },
  deDE = {
    sold = "Auktion erfolgreich: %s",
    won = "Auktion gewonnen: %s",
    expired = "Auktion abgelaufen: %s",
    cancelled = "Auktion abgebrochen: %s",
    outbid = "Höheres Gebot für %s",
    pending = "Ausstehender Verkauf: %s",
    loading = "Rufe Daten ab",
  },
}

local function setTexts()
  local texts = TEXTS[game.locale]
  AUCTION_SOLD_MAIL_SUBJECT, AUCTION_WON_MAIL_SUBJECT = texts.sold, texts.won
  AUCTION_EXPIRED_MAIL_SUBJECT, AUCTION_REMOVED_MAIL_SUBJECT = texts.expired, texts.cancelled
  AUCTION_OUTBID_MAIL_SUBJECT, AUCTION_INVOICE_MAIL_SUBJECT = texts.outbid, texts.pending
  RETRIEVING_DATA = texts.loading
end

-- "Silk Cloth (20)" for several units, as the server writes it into letters without an invoice.
local function subjectOf(letter)
  if letter.subject then return letter.subject end
  local name = game.itemName(letter.item) .. (letter.suffix or "")
  if not letter.type and (letter.count or 1) > 1 then name = name .. " (" .. letter.count .. ")" end
  local text = TEXTS[game.locale][letter.type == "seller_temp_invoice" and "pending" or letter.what]
  return (text:gsub("%%s", function() return name end))
end

-- The server ------------------------------------------------------------------------------------

-- Puts a letter into the box, at `time` or now. Its fields: `type` (of the invoice), `what`,
-- `item`, `suffix`, `count`, `bid`, `buyout`, `dep`, `cut`, `gold`, `goods` ({ item, quantity,
-- bonus, suffix } each), `sender`; `subject`, `canReply`, `returned` and `payment` for letters
-- of players.
function mail.send(letter, time)
  local function arrive()
    letter.ends = game.now + 30 * DAY
    letter.goods, letter.gold = letter.goods or {}, letter.gold or 0
    table.insert(mail.letters, letter)
    table.insert(mail.box, 1, letter)
  end
  if time and time > game.now then game.at(time, arrive) else arrive() end
  return letter
end

local client -- what this run of the client knows: list, total, askedAt, loaded
local arrival = { server = 0, client = 0 } -- messages keep their order in both directions

local function travel(to, action)
  local wait = mail.settings.fastest + random() * (mail.settings.slowest - mail.settings.fastest)
  arrival[to] = math.max(arrival[to], game.now + wait)
  game.at(arrival[to], action)
end
local function toServer(action) travel("server", action) end
local function toClient(action)
  local process = client.process
  travel("client", function()
    if client.process == process then action() end
  end)
end

-- The client hands numbers with a fraction to addons with 32 bits.
local function short(value)
  local mantissa, exponent = math.frexp(value)
  return math.ldexp(floor(mantissa * 2 ^ 24 + 0.5) / 2 ^ 24, exponent)
end

-- The client --------------------------------------------------------------------------------------

local function loadTexts(letter)
  local settings = mail.settings
  local function wait(share) return random() < share and 0.05 + random() * settings.latest or 0 end
  client.loaded[letter] = {
    invoice = game.now + wait(settings.lateInvoice),
    subject = game.now + wait(settings.lateSubject),
    goods = game.now + wait(settings.lateGoods),
  }
end
local function hasLoaded(letter, part) return game.now >= client.loaded[letter][part] end

local askForList
local function update()
  game.fire("MAIL_INBOX_UPDATE")
  -- Blizzard's own window asks for a new list while letters are hidden
  if game.window.mail and #client.list < client.total and #client.list < 100 then askForList() end
end

function CheckInbox()
  client.askedAt, client.waits = game.now, true
  toServer(function()
    local list, total = {}, #mail.box
    for i = 1, math.min(mail.settings.listed, total) do
      list[i] = { letter = mail.box[i], left = short((mail.box[i].ends - game.now) / DAY) }
    end
    toClient(function()
      client.list, client.total, client.waits = list, total, false
      for _, entry in ipairs(list) do
        if not client.loaded[entry.letter] then loadTexts(entry.letter) end
        entry.letter.listed = entry.letter.listed or game.window.mail
      end
      update()
    end)
  end)
end

local function visible()
  if mail.settings.readsEmpty and not game.window.mail then return {}, 0 end
  return client.list, client.total
end
function GetInboxNumItems()
  local list, total = visible()
  return #list, total
end
function GetInboxHeaderInfo(i)
  local entry = visible()[i]
  if not entry then return end
  local letter, left = entry.letter, entry.left
  if mail.settings.countsDown then left = short((letter.ends - game.now) / DAY) end
  local subject = hasLoaded(letter, "subject") and subjectOf(letter) or RETRIEVING_DATA
  return nil, nil, letter.sender or "Alliance Auction House", subject, letter.gold, letter.payment or 0, left,
    #letter.goods, false, letter.returned == true, false, letter.canReply == true
end
function GetInboxInvoiceInfo(i)
  local entry = visible()[i]
  if not entry then return end
  local letter = entry.letter
  if not letter.type or not hasLoaded(letter, "invoice") then
    return nil, nil, nil, 0, 0, 0, 0, 0, 0, 0, 0, false
  end
  return letter.type, game.itemName(letter.item) .. (letter.suffix or ""), letter.player, letter.bid, letter.buyout,
    letter.dep, letter.cut, 0, 0, 0, letter.count, false
end
local function goodsAt(i, slot)
  local entry = visible()[i]
  if entry then return entry.letter.goods[slot], hasLoaded(entry.letter, "goods") end
end
function HasInboxItem(i, slot) return goodsAt(i, slot) ~= nil end
function GetInboxItem(i, slot)
  local goods, loaded = goodsAt(i, slot)
  if goods then return loaded and game.itemName(goods[1]) or nil, goods[1], 134400, goods[2], 1, true, false end
end
function GetInboxItemLink(i, slot)
  local goods, loaded = goodsAt(i, slot)
  if goods and loaded then return game.link(goods[1], goods[3], goods[4]) end
end

-- The addon must not touch a letter.
function GetInboxText() table.insert(game.errors, "GetInboxText marks a letter as read") end

local function take(i, action)
  local entry = client.list[i]
  if not entry then return end
  local letter = entry.letter
  client.taking = true
  toServer(function()
    if letter.gone then return end
    action(letter)
    if letter.gold == 0 and #letter.goods == 0 then
      letter.gone = true
      for at, other in ipairs(mail.box) do
        if other == letter then table.remove(mail.box, at) break end
      end
    end
    toClient(function()
      client.taking = false
      for at, other in ipairs(client.list) do
        if other.letter.gone then
          table.remove(client.list, at)
          client.total = client.total - 1
          break
        end
      end
      update()
      if random() < 0.5 then game.after(0.03, function() game.fire("MAIL_INBOX_UPDATE") end) end
    end)
  end)
end
function TakeInboxMoney(i)
  take(i, function(letter) letter.gold = 0 end)
end
function TakeInboxItem(i, slot)
  take(i, function(letter) table.remove(letter.goods, slot) end)
end
function DeleteInboxItem(i)
  take(i, function(letter) letter.gold, letter.goods = 0, {} end)
end

function askForList()
  if client.asks or client.waits then return end
  local mine, wait = client, client.askedAt + mail.settings.pause - game.now
  if wait <= 0 then return CheckInbox() end
  mine.asks = true
  game.after(wait, function()
    mine.asks = false
    if client == mine and game.window.mail then askForList() end
  end)
end

-- What the player does ------------------------------------------------------------------------------

function mail.open()
  for _, entry in ipairs(client.list) do
    entry.letter.listed = true
    if client.loadsAgain then loadTexts(entry.letter) end
  end
  client.loadsAgain = false
  game.open("mail")
  askForList()
end
function mail.close() game.close("mail") end

-- An "open all" addon: takes letter after letter until `stop`, but leaves some of them lying.
function mail.openAll(pause, stop, leaves)
  local left = {}
  local function step()
    if not game.window.mail or game.now > stop then return end
    game.after(pause * (0.8 + 0.6 * random()), step)
    if client.taking then return end
    for i, entry in ipairs(client.list) do
      local letter = entry.letter
      if not left[letter] and not letter.gone and not letter.canReply then
        if random() < leaves then
          left[letter] = true
        elseif letter.gold > 0 then
          return TakeInboxMoney(i)
        elseif #letter.goods > 0 then
          return TakeInboxItem(i, #letter.goods)
        else
          return DeleteInboxItem(i)
        end
      end
    end
  end
  step()
end

local process = 0
-- A new run of the client: after a /reload (`reloaded`) or after login.
function game.newMailClient(reloaded)
  local before = client
  if not reloaded then process = process + 1 end
  client = { process = process, list = {}, total = 0, askedAt = -math.huge, loaded = {} }
  if reloaded and mail.settings.keepsList then
    client.list, client.total, client.askedAt = before.list, before.total, before.askedAt
    client.loaded = before.loaded
    if mail.settings.loadsAgain then
      client.loadsAgain, client.loaded = true, {}
      for _, entry in ipairs(client.list) do
        client.loaded[entry.letter] = { invoice = math.huge, subject = math.huge, goods = math.huge }
      end
    end
  end
  setTexts()
end
game.newMailClient(false)

-- For tests of single looks: the client now has this list, { letter, end of its life } each.
function mail.show(list)
  client.list, client.total = {}, #list
  for i, entry in ipairs(list) do
    client.list[i] = { letter = entry[1], left = short((entry[2] - game.now) / DAY) }
    if not client.loaded[entry[1]] then loadTexts(entry[1]) end
  end
  game.fire("MAIL_INBOX_UPDATE")
end

return mail
