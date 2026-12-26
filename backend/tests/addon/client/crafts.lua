-- The professions of the fake client.
local game = ...

-- spell -> { name, ability, item, makes, slots }. `item` is the product, nil for an enchantment.
-- A slot is { type, quantity, reagents }, a reagent an item id or { currency = id }.
game.recipes = {}

C_Spell = {}
function C_Spell.GetSpellName(spell) return game.recipes[spell] and game.recipes[spell].name end

C_TradeSkillUI = {}
function C_TradeSkillUI.GetRecipeInfo(spell)
  local recipe = game.recipes[spell]
  if not recipe then return nil end
  return {
    categoryID = 1, name = recipe.name, maxTrivialLevel = 0, itemLevel = 0, numSkillUps = 0, canSkillUp = false,
    firstCraft = false, learned = true, disabled = false, favorite = false, supportsQualities = false,
    craftable = true, recipeID = spell, skillLineAbilityID = recipe.ability, icon = 134400,
  }
end
function C_TradeSkillUI.GetRecipeSchematic(spell, isRecraft)
  assert(type(isRecraft) == "boolean", "bad argument #2 to 'GetRecipeSchematic'")
  local recipe = assert(game.recipes[spell], "unknown recipe")
  local slots = {}
  for i, slot in ipairs(recipe.slots) do
    local reagents = {}
    for j, reagent in ipairs(slot[3]) do
      reagents[j] = type(reagent) == "table" and { currencyID = reagent.currency } or { itemID = reagent }
    end
    slots[i] = {
      reagents = reagents, reagentType = slot[1], variableQuantities = {}, quantityRequired = slot[2],
      dataSlotType = 1, dataSlotIndex = i, slotIndex = i, required = slot[1] == 1, hiddenInCraftingForm = false,
    }
  end
  return {
    recipeID = spell, icon = 134400, quantityMin = recipe.makes, quantityMax = recipe.makes, name = recipe.name,
    recipeType = 1, outputItemID = recipe.item, reagentSlotSchematics = slots, isRecraft = false,
    hasCraftingOperationInfo = false,
  }
end

-- What the game reports of a finished craft. `back`: { item, quantity } for each reagent saved. In
-- these tests it comes after the end of the cast; which comes first in the game is not known.
function game.made(item, quantity, back, more)
  local returned
  for _, entry in ipairs(back or {}) do
    returned = returned or {}
    table.insert(returned, { reagent = { itemID = entry[1] }, quantity = entry[2] })
  end
  local result = {
    resourcesReturned = returned, qualityProgress = 0, itemID = item, itemGUID = "Item-4711-0-0000000000000001",
    quantity = quantity, hyperlink = game.link(item), isCrit = false, critBonusSkill = 0, recraftable = false,
    bonusCraft = false, multicraft = 0, operationID = 9, firstCraftReward = false, isEnchant = false,
    hasIngenuityProc = false, concentrationCurrencyID = 0, concentrationSpent = 0, ingenuityRefund = 0,
  }
  for name, value in pairs(more or {}) do result[name] = value end
  game.fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", result)
end

-- One craft of the player, three seconds long. The bags are left to the caller.
function game.craft(spell, broken)
  game.fire("TRADE_SKILL_CRAFT_BEGIN", spell)
  game.run(3)
  if not broken then game.fire("UNIT_SPELLCAST_SUCCEEDED", "player", "Cast-3-4711-0-1-" .. spell, spell, 1) end
end
