-- Records, sessions and the saved file (docs/spec/12-addon.md sections 3 and 9).
--
-- ForeverAHTraderDB:
--   db              id of this file, eight letters and digits
--   session, n      number of the last session and of its last record
--   open, openFrom  records not in a finished part yet, each a JSON string; time of the first
--   heads           headers of the sessions those records belong to, as JSON
--   parts           finished parts, oldest first: { t = time of its first record, data }
--   last            the part written at the last logout: a copy of the open records, and what
--                   every character holds
--   today           what `/fah` tells: `day`, counts of that day and its last entries (Slash.lua)
--   chars           per character: `state` (JSON strings) and what the next look is compared with
local addonName, ns = ...
local known = ns.known

local FORMAT = 1
local PART_SIZE = 500 -- records
local PARTS_KEPT = 300
local OPEN_KEPT = 10000 -- only reached when the client cannot compress

local db

-- JSON ------------------------------------------------------------------------------------

local ESCAPES = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }

local function escape(char) return ESCAPES[char] or ("\\u%04x"):format(char:byte()) end

local function encodeNumber(value)
  if value ~= value or value >= 2 ^ 53 or value <= -2 ^ 53 then return "null" end
  -- %.0f and not %d: the Windows client formats %d with 32 bits
  if value == math.floor(value) then return ("%.0f"):format(value) end
  return (("%.5f"):format(value):gsub(",", "."))
end

-- A table with a field `n` is a list of that length and may have holes, any other an object.
local function encode(value)
  local kind = type(value)
  if kind == "string" then return '"' .. value:gsub('[%z\1-\31\127"\\]', escape) .. '"' end
  if kind == "number" then return encodeNumber(value) end
  if kind ~= "table" then return "null" end
  local out = {}
  if value.n then
    for i = 1, value.n do out[i] = encode(value[i]) end
    return "[" .. table.concat(out, ",") .. "]"
  end
  for name in pairs(value) do out[#out + 1] = name end
  table.sort(out)
  for i, name in ipairs(out) do out[i] = '"' .. name .. '":' .. encode(value[name]) end
  return "{" .. table.concat(out, ",") .. "}"
end
ns.encode = encode

-- Parts -----------------------------------------------------------------------------------

local function pack(withStates)
  local heads, states = {}, {}
  for session, json in pairs(db.heads) do heads[#heads + 1] = ('"%.0f":%s'):format(session, json) end
  if withStates then
    for guid, char in pairs(db.chars) do
      local fields = {}
      for name, json in pairs(char.state) do fields[#fields + 1] = '"' .. name .. '":' .. json end
      states[#states + 1] = encode(guid) .. ":{" .. table.concat(fields, ",") .. "}"
    end
  end
  local text = ('{"f":%d,"a":%s,"db":"%s","s":{%s},"r":[%s],"st":{%s}}'):format(
    FORMAT,
    encode(ns.version),
    db.db,
    table.concat(heads, ","),
    table.concat(db.open, ","),
    table.concat(states, ",")
  )
  -- the default of CompressString is raw Deflate, which has no checksum
  local packed = C_EncodingUtil.CompressString(text, Enum.CompressionMethod.Zlib)
  return "FAHT1!" .. C_EncodingUtil.EncodeBase64(packed)
end

-- Makes a finished part of the open records. If the client fails, they stay open; the oldest
-- are dropped only to keep the file loadable.
local function finishPart()
  local ok, data = pcall(pack, false)
  if not ok then
    if #db.open < OPEN_KEPT then return end
    local newest = {}
    for i = PART_SIZE + 1, #db.open do newest[#newest + 1] = db.open[i] end
    db.open = newest
    return
  end
  table.insert(db.parts, { t = db.openFrom, data = data })
  while #db.parts > PARTS_KEPT do table.remove(db.parts, 1) end
  db.open = {}
  db.heads = { [db.session] = db.heads[db.session] }
end

-- The time of the oldest record in the file, nil while it has none.
function ns.oldest() return db.parts[1] and db.parts[1].t or db.openFrom end

-- Records ---------------------------------------------------------------------------------

local watchers = {}
-- `handler(fields)` sees every record of one kind once it is written.
function ns.onRecord(kind, handler) watchers[kind] = handler end

-- ns.record(kind, name, value, name, value, ...) writes one record. A value that is nil or
-- hidden is left out. Returns "session-n", by which a later record can name this one.
function ns.record(kind, ...)
  db.n = db.n + 1
  local now, fields = GetServerTime(), {}
  local out = { ('{"s":%.0f,"n":%.0f,"t":%.0f,"k":"%s"'):format(db.session, db.n, now, kind) }
  for i = 1, select("#", ...), 2 do
    local name, value = select(i, ...)
    value = known(value)
    if value ~= nil then
      fields[name] = value
      out[#out + 1] = '"' .. name .. '":' .. encode(value)
    end
  end
  if #db.open == 0 then db.openFrom = now end
  db.open[#db.open + 1] = table.concat(out, ",") .. "}"
  local id = ("%.0f-%.0f"):format(db.session, db.n)
  if #db.open % PART_SIZE == 0 then finishPart() end
  if watchers[kind] then ns.guard(kind, watchers[kind], fields) end
  return id
end

local held = {} -- what this character holds; written as JSON only once, because bags change often

-- One part of it, for example "gold". It replaces the one before.
function ns.setState(name, fields) held[name] = fields end

-- Sessions --------------------------------------------------------------------------------

local LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"

local function newFileId(guid)
  local seed = GetServerTime()
  for i = 1, #guid do seed = (seed * 31 + guid:byte(i)) % 2147483647 end
  local id = {}
  for i = 1, 8 do
    seed = (seed * 48271 + math.random(0, 1000000)) % 2147483647
    local at = seed % #LETTERS + 1
    id[i] = LETTERS:sub(at, at)
  end
  return table.concat(id)
end

-- 1 on, 0 off, nil when this client does not tell.
local function ruleset(name)
  local rule = Enum.GameRule and Enum.GameRule[name]
  if rule then return C_GameRules.IsGameRuleActive(rule) and 1 or 0 end
end

-- What describes a session. Each is asked on its own: a function that a patch has dropped costs
-- its field and leaves an `error` record, not the whole session.
local HEADER = {
  name = function() return NameUtil.GetUnmodifiedUnitFullName("player") end, -- with the surname
  faction = function() return UnitFactionGroup("player") end, -- the English word everywhere
  region = function() return GetCurrentRegionName() end,
  mode = function() return C_GameRules.GetCurrentGameModeRecordID() end,
  pvp = function() return ruleset("PvPRuleset") end,
  rp = function() return ruleset("RPRuleset") end,
  hc = function() return ruleset("HardcoreRuleset") end,
  locale = function() return GetLocale() end,
  build = function() return ("%s.%s"):format(GetBuildInfo()) end,
  addon = function() return C_AddOns.GetAddOnMetadata(addonName, "Version") end,
}

ns.on("PLAYER_LOGIN", function()
  local guid = known(UnitGUID("player"))
  if not guid then return end -- without its character a record is worth nothing
  if type(ForeverAHTraderDB) ~= "table" then ForeverAHTraderDB = {} end
  db = ForeverAHTraderDB
  db.db = db.db or newFileId(guid)
  db.open, db.heads = db.open or {}, db.heads or {}
  db.parts, db.chars = db.parts or {}, db.chars or {}
  db.chars[guid] = db.chars[guid] or { state = {} }
  ns.char = db.chars[guid]

  -- larger than the one before even within one second, or after an older file was put back
  local before, beforeN = db.session, db.n
  db.session, db.n = math.max(GetServerTime(), (before or 0) + 1), 0
  local header = { guid = guid, prev = before, prev_n = beforeN }
  for field, ask in pairs(HEADER) do
    ns.guard("header", function() header[field] = known(ask()) end)
  end
  ns.version = header.addon
  db.heads[db.session] = encode(header)
  ns.started = true
end)

ns.on("PLAYER_LOGOUT", function()
  ns.leaveWorld()
  for name, fields in pairs(held) do ns.char.state[name] = encode(fields) end
  ns.record("end")
  db.last = pack(true) -- if this fails, the part of the last logout stays
end)
