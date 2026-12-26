-- Random evenings at the mailbox. Letters arrive in groups of equal ones; the player opens the
-- mailbox every few minutes, mostly lets an "open all" addon empty it, reloads now and then and
-- logs out once a day. Runs through `Game.do`, with the settings of the player as options.
local random = math.random
local DAY, HOUR = 86400, 3600

math.randomseed(options.seed)
for i = 1, 40 do game.item(5000 + i, "Item " .. i, 10 + i) end

-- The time between two letters of a group: always `row` seconds, if that is given; with `apart` 0
-- they are all of one moment.
local function wait(least, more) return options.row or options.apart * (least + more * random()) end

local function sendGroup(time)
  local item, kind, size = 5000 + random(40), random(), 1
  if kind < 0.36 then -- auctions that end within seconds of each other
    local units, what = random() < 0.5 and 1 or random(2, 20), random() < 0.8 and "expired" or "cancelled"
    size = random(options.group)
    for i = 1, size do
      time = time + wait(0.3, 0.7)
      if options.mixed then item = 5000 + random(40) end
      mail.send({ what = what, item = item, count = units, goods = { { item, units } } }, time)
    end
  elseif kind < 0.70 then
    local price = 1000 * random(3)
    size = random(math.max(2, math.floor(options.group / 2)))
    for i = 1, size do
      time = time + wait(1, 3)
      mail.send({ type = "seller", what = "sold", item = item, count = 1, bid = price, buyout = price, dep = 20,
        cut = price / 20, gold = price + 20 - price / 20, player = "Fremder Spieler" }, time)
    end
  elseif kind < 0.97 then
    local price = 200 * random(5)
    size = random(4)
    for i = 1, size do
      time = time + wait(2, 4)
      mail.send({ type = "buyer", what = "won", item = item, count = 20, bid = price, buyout = 20, dep = 0, cut = 0,
        player = "Fremder Spieler", goods = { { item, 20 } } }, time)
    end
  else -- from another player
    local subject = random() < 0.5 and "Hello" or "Auction won: Item 3"
    mail.send({ subject = subject, sender = "Fremder Spieler", canReply = true, goods = { { item, 1 } } }, time)
  end
  return size
end

local function sendLetters(from, to, count)
  while count > 0 do count = count - sendGroup(from + random() * (to - from)) end
end

local function visit(length)
  mail.open()
  if random() < options.collects then
    local stop = game.now + length
    game.after(3 * random(), function() mail.openAll(0.35, stop, options.leaves) end)
  end
  game.run(length)
  mail.close()
end

game.start()
for day = 1, options.days do
  local start = game.now
  sendLetters(start, start + 4 * HOUR, options.letters / 2)
  sendLetters(start + 4 * HOUR, start + 23 * HOUR, options.letters / 2)
  game.run(60)
  while game.now < start + 4 * HOUR do
    visit(20 + 160 * random())
    local next = random()
    if next < options.reloads then
      game.run(2 + options.soon * random())
      game.reload()
      game.run(8 + 60 * random())
    elseif next < options.reloads + 0.25 then
      game.run(2 + 40 * random())
    else
      game.run(300 + 1500 * random())
    end
  end
  game.logout()
  if day == options.germanAfter then game.locale = "deDE" end
  game.runTo(start + DAY)
  game.start()
end
