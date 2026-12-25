-- Crafts: every recipe once in a session with its reagents, every finished cast, and what came
-- out (docs/spec/12-addon.md section 4). The saved file keeps per character `crafts`, the spells
-- of all recipes it has made: a craft that has begun can end after a /reload.
local _, ns = ...
local known, record = ns.known, ns.record

local recipes = {} -- the spells that have a record in this session

-- Adds [item, qty] to a list. A currency is no item, and "0 of it" says nothing.
local function addReagent(list, reagent, quantity)
  quantity = known(quantity)
  if not reagent or known(reagent.currencyID) or quantity == 0 then return end
  list.n = list.n + 1
  list[list.n] = { n = 2, known(reagent.itemID), quantity }
end

-- What one craft needs. Optional reagents have another type; a slot that takes several qualities
-- of one reagent lists them, the first one is the item the recipe names.
local function reagentsOf(schematic)
  local need = { n = 0 }
  for _, slot in ipairs(schematic.reagentSlotSchematics) do
    if known(slot.reagentType) == Enum.CraftingReagentType.Basic then
      addReagent(need, slot.reagents[1], slot.quantityRequired)
    end
  end
  return need
end

ns.on("TRADE_SKILL_CRAFT_BEGIN", function(spell)
  spell = known(spell)
  if not spell or recipes[spell] then return end
  recipes[spell] = true
  ns.char.crafts = ns.char.crafts or {}
  ns.char.crafts[spell] = true
  -- each is asked on its own, so a question without an answer costs only its own fields
  local ability, item, makes, need
  ns.guard("recipe", function()
    local info = C_TradeSkillUI.GetRecipeInfo(spell)
    ability = info and info.skillLineAbilityID
  end)
  ns.guard("recipe", function()
    local schematic = C_TradeSkillUI.GetRecipeSchematic(spell, false)
    if not schematic then return end
    item, makes = schematic.outputItemID, known(schematic.quantityMin)
    if makes == 0 then makes = nil end
    need = reagentsOf(schematic)
  end)
  record("recipe", "spell", spell, "ability", ability, "item", item, "makes", makes, "need", need)
end)

ns.on("UNIT_SPELLCAST_SUCCEEDED", function(unit, _, spell)
  spell = known(spell)
  local crafts = ns.char.crafts
  if crafts and crafts[spell] and known(unit) == "player" then record("cast", "spell", spell) end
end)

ns.on("TRADE_SKILL_ITEM_CRAFTED_RESULT", function(result)
  local item, units = known(result.itemID), known(result.quantity)
  if not item or item == 0 or not units or units < 1 then return end -- no goods
  local link, back = ns.splitLink(result.hyperlink), { n = 0 }
  for _, entry in ipairs(result.resourcesReturned or {}) do addReagent(back, entry.reagent, entry.quantity) end
  if back.n == 0 then back = nil end
  record(
    "made",
    "item", item,
    "link", link,
    "qty", units,
    "op", result.operationID,
    "back", back,
    "ench", known(result.isEnchant) and 1 or nil, -- the item is what was enchanted, not a new one
    "extra", known(result.firstCraftReward) and 1 or nil -- comes beside the product
  )
end)
