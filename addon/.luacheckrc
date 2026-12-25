-- What the addon may use of the game; `luacheck .` in this folder reports every other name. Each
-- one was looked up in Blizzard's own files of client 1.60.1.71619 (mirror named in
-- docs/plan/FACTS.md section 4b): in the API documentation, or, for the old functions that are
-- missing there, in the windows that call them (only files that a .toc loads for game type
-- `camelot` or its family `mainline`). Look a new name up there before you add it.
max_line_length = 120
-- The saved file, and the two names by which the client finds a slash command.
globals = { "ForeverAHTraderDB", "SLASH_FOREVERAHTRADER1", SlashCmdList = { fields = { "FOREVERAHTRADER" } } }

local function fields(names)
  local out = {}
  for name in names:gmatch("%w+") do out[name] = {} end
  return { fields = out }
end

-- The game's Lua is 5.1 without io, os, require, dofile and loadfile.
local any = { other_fields = true }
stds.game = {
  read_globals = {
    "_G", "error", "ipairs", "next", "pairs", "pcall", "select", "tonumber", "tostring", "type", "unpack",
    math = any, string = any, table = any,
  },
}
std = "game"

read_globals = {
  C_AddOns = fields("GetAddOnMetadata"),
  C_AuctionHouse = fields([[
    CalculateCommodityDeposit CalculateItemDeposit GetAuctionInfoByID GetCancelCost
    GetNumOwnedAuctions GetOwnedAuctionInfo IsThrottledMessageSystemReady QueryOwnedAuctions
  ]]),
  C_Bank = fields("CanViewBank"),
  C_Container = fields("GetContainerItemInfo GetContainerNumSlots"),
  C_EncodingUtil = fields("CompressString EncodeBase64"),
  C_EventUtils = fields("IsEventValid"),
  C_GameRules = fields("GetCurrentGameModeRecordID IsGameRuleActive"),
  C_Item = fields("GetItemNameByID"),
  C_Map = fields("GetBestMapForUnit GetMapInfo"),
  C_MerchantFrame = fields("GetItemInfo"),
  C_Spell = fields("GetSpellName"),
  C_Timer = fields("After"),
  C_TradeSkillUI = fields("GetRecipeInfo GetRecipeSchematic"),
  NameUtil = fields("GetUnmodifiedUnitFullName"),
  Enum = {
    fields = {
      AuctionStatus = fields("Sold"), BankType = fields("Character"), CompressionMethod = fields("Zlib"),
      CraftingReagentType = fields("Basic"), GameRule = any, ItemQuality = fields("Poor"),
    },
  },
  "ATTACHMENTS_MAX_RECEIVE", "AUCTION_MAIL_ITEM_STACK", "CreateFrame", "GetBuildInfo", "GetBuybackItemInfo",
  "GetBuybackItemLink", "GetCurrentRegionName", "GetInboxHeaderInfo", "GetInboxInvoiceInfo", "GetInboxItem",
  "GetInboxItemLink", "GetInboxNumItems", "GetLocale", "GetMerchantItemID", "GetMerchantItemLink",
  "GetMerchantNumItems", "GetMoney", "GetNumBuybackItems", "GetServerTime", "GetTime", "HasInboxItem",
  "RETRIEVING_DATA", "RETRIEVING_ITEM_INFO", "UnitFactionGroup", "UnitGUID", "date", "hooksecurefunc",
  "issecretvalue", "print",
}
