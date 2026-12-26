-- The goods, gold and letters of the characters that `trader.py` plays. Runs through `Game.do`
-- before the addon starts. How long the server needs for a change is up to the caller.
local game, mail = ...
local SUFFIX = { [12728] = " of Agility", [12735] = " of Healing" }
local BAG, HAND = 1, 2 -- where all goods lie, and the bag for a stack that was parted from them

trader = {}
local people = {} -- GUID -> what belongs to a character
local letters = {}

-- Makes this character the one who plays. Somebody new has empty bags and an empty mailbox.
function trader.enter(guid, name, surname, faction, gold)
  local who = people[guid]
  if not who then
    who = { player = { guid = guid, name = name, surname = surname, faction = faction, gold = gold }, bags = {}, box = {} }
    for bag = 0, 14 do who.bags[bag] = {} end
    people[guid] = who
  end
  game.player, game.bags, mail.box, game.merchant.buyback = who.player, who.bags, who.box, {}
end

-- Goods -----------------------------------------------------------------------------------------

local function freeSlot(bag)
  local slot = 1
  while game.bags[bag][slot] do slot = slot + 1 end
  return slot
end

-- Puts goods into a bag or, with a negative number, takes them out of it.
function trader.carry(bag, item, units, bonus)
  local slot = freeSlot(bag)
  for i, stack in pairs(game.bags[bag]) do
    if stack[1] == item and stack[3] == bonus then
      slot, units = i, units + stack[2]
    end
  end
  assert(units >= 0, "goods that nobody has")
  game.put(bag, slot, units > 0 and { item, units, bonus, SUFFIX[bonus] } or nil)
end

-- Parts a stack from the others, as a player does who sells some of them. Returns its slot.
function trader.part(item, units, bonus)
  local slot = freeSlot(HAND)
  game.bags[HAND][slot] = { item, units, bonus, SUFFIX[bonus] }
  trader.carry(BAG, item, -units, bonus)
  return slot
end

-- Units of such a stack are up for sale.
function trader.spend(slot, units)
  local stack = game.bags[HAND][slot]
  stack[2] = stack[2] - units
  game.put(HAND, slot, stack[2] > 0 and stack or nil)
end

-- What was not sold goes back to the other goods.
function trader.join()
  for slot, stack in pairs(game.bags[HAND]) do
    game.bags[HAND][slot] = nil
    trader.carry(BAG, stack[1], stack[2], stack[3])
  end
end

-- Letters ----------------------------------------------------------------------------------------

-- Sends a letter to one of the characters, whoever plays when it arrives. `gone`: when the game
-- takes it back. Returns its number.
function trader.send(guid, letter, time, gone)
  local own = people[guid].box
  letter.suffix = SUFFIX[letter.bonus]
  for _, stack in ipairs(letter.goods) do stack[4] = SUFFIX[stack[3]] end
  letters[#letters + 1] = letter
  game.at(time, function()
    local box = mail.box
    mail.box = own
    mail.send(letter)
    mail.box = box
  end)
  -- An open mailbox still shows it.
  local function takeBack()
    if game.window.mail then return game.after(1, takeBack) end
    for i, other in ipairs(own) do
      if other == letter then table.remove(own, i) break end
    end
  end
  if gone then game.at(gone, takeBack) end
  return #letters
end

-- A click that takes the money of a letter or the last of its goods. Letters that came after the
-- client's list stand in front of it.
function trader.take(number)
  local letter, newer = letters[number], #mail.box - GetInboxNumItems()
  for i, other in ipairs(mail.box) do
    if other == letter and letter.gold > 0 then
      TakeInboxMoney(i - newer)
    elseif other == letter then
      TakeInboxItem(i - newer, #letter.goods)
    end
  end
end

-- The money and the number of stacks that are still in it, and whether a list has shown it.
function trader.inside(number)
  local letter = letters[number]
  return letter.gold, #letter.goods, letter.listed == true
end
