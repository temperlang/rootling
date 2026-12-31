-- Times Rootling in Lua, for scripts/bench.py. Lua has no usual JSONPath
-- library here to compare with, so this gives Rootling's own times, on
-- trees and, as rootling-values, on plain tables through
-- JsonValueNavigator. Run from this directory:
--
--     lua bench.lua check PLAN
--     lua bench.lua time PLAN
--     lua bench.lua cts LIBRARY FILE SKIP
--     lua bench.lua mem LIBRARY TASK FILE QUERY
--
-- See ../README.md for the plans and what each task does. Times are the
-- process's CPU time (os.clock), since plain Lua has no finer wall clock;
-- the bench is single-threaded, so they match closely.

package.path = "../../temper.out/lua/?/init.lua;../../temper.out/lua/?.lua;" .. package.path

local rootling = require("rootling")
local JsonPath, JsonTreeNavigator, JsonValueNavigator = rootling.JsonPath, rootling.JsonTreeNavigator, rootling.JsonValueNavigator
local json = require("std/json")
local JsonTextProducer, parseJson = json.JsonTextProducer, json.parseJson
local temper = require("temper-core")

local function toJson(value)
  local out = JsonTextProducer()
  value:produce(out)
  return out:toJsonString()
end

-- A tree as plain tables, as lua-cjson gives them, with empty arrays
-- marked as dkjson marks them, and null temper.null: Lua has no JSON
-- parser of its own, and none is a dependency here, so rootling-values
-- loads with parseJson, then converts (so its load time isn't a parser's).
local trees = JsonTreeNavigator()
local arrayMark = { __jsontype = "array" }
local function tablesOf(node)
  local kind = trees:kind(node)
  if kind == 0 or kind == 1 then
    local out = {}
    trees:forEachChild(node, function(name, index, child)
      if kind == 0 then out[name] = tablesOf(child) else out[index + 1] = tablesOf(child) end
    end)
    if kind == 1 and next(out) == nil then setmetatable(out, arrayMark) end
    return out
  elseif kind == 2 then
    return trees:stringOf(node)
  elseif kind == 3 then
    local n = trees:integerOf(node)
    return math.type == nil and temper.int64_tofloat64unsafe(n) or n
  elseif kind == 4 then
    return trees:floatOf(node)
  elseif kind == 5 then
    return tonumber(trees:numberTextOf(node))
  elseif kind == 6 or kind == 7 then
    return kind == 6
  end
  return temper.null
end
local values = JsonValueNavigator()

local libraries = {
  ["rootling-values"] = {
    load = function(text) return tablesOf(parseJson(text)) end,
    compile = JsonPath.compile,
    run = function(query, doc) return query:valuesIn(doc, values) end,
    dump = function(found)
      local parts = {}
      for i, value in ipairs(found) do parts[i] = toJson(values:toTree(value)) end
      return "[" .. table.concat(parts, ",") .. "]"
    end,
  },
  rootling = {
    load = parseJson,
    compile = JsonPath.compile,
    run = function(query, doc) return query:values(doc) end,
    dump = function(values)
      local parts = {}
      for i, value in ipairs(values) do parts[i] = toJson(value) end
      return "[" .. table.concat(parts, ",") .. "]"
    end,
  },
}

local function read(path)
  local file = assert(io.open(path, "rb"))
  local text = file:read("a")
  file:close()
  return text
end

local function split(line, sep)
  local out = {}
  for field in string.gmatch(line, "([^" .. sep .. "]*)") do out[#out + 1] = field end
  return out
end

local function oneLine(error)
  local text = type(error) == "table" and (error.message or tostring(error)) or tostring(error)
  return (string.gsub(text, "[\n\t]", " ")):sub(1, 300)
end

local function once(lib, text, doc)
  local ok, result = pcall(function() return lib.dump(lib.run(lib.compile(text), doc)) end)
  if ok then return "ok\t" .. result end
  return "error\t" .. oneLine(result)
end

local mode = arg[1]
if mode == "mem" then
  local text = read(arg[4])
  if arg[2] == "none" then
    print(#text)
  else
    local lib = libraries[arg[2]]
    local doc = lib.load(text)
    if arg[3] == "query" then print(#lib.run(lib.compile(arg[5]), doc)) end
  end
  return
end
if mode == "cts" then
  local lib, skip = libraries[arg[2]], tonumber(arg[4])
  local lines = split(read(arg[3]), "\n")
  for i = skip, math.floor(#lines / 2) - 1 do
    local ok, line = pcall(function()
      local selector = parseJson(lines[2 * i + 1]).content
      return once(lib, selector, lib.load(lines[2 * i + 2]))
    end)
    print(ok and line or ("error\t" .. oneLine(line)))
    io.stdout:flush()
  end
  return
end

local lines = {}
for line in io.lines(arg[2]) do
  if #line > 0 then lines[#lines + 1] = line end
end
local docs = {}
local function doc(library, path)
  local key = library .. "\t" .. path
  if docs[key] == nil then docs[key] = libraries[library].load(read(path)) end
  return docs[key]
end
if mode == "check" then
  for _, line in ipairs(lines) do
    local job = split(line, "\t")
    print(once(libraries[job[1]], job[3], doc(job[1], job[4])))
    io.stdout:flush()
  end
  return
end
local head = split(lines[1], " ")
local warmup_ms, sample_ms, max_samples, budget_ms = tonumber(head[1]), tonumber(head[2]), tonumber(head[3]), tonumber(head[4])
for i = 2, #lines do
  local job = split(lines[i], "\t")
  local lib, task, text, path = libraries[job[1]], job[2], job[4], job[5]
  local op
  if task == "load" then
    local source = read(path)
    op = function() lib.load(source); return 1 end
  elseif task == "compile" then
    op = function() lib.compile(text); return 1 end
  else
    local query, document = lib.compile(text), doc(job[1], path)
    op = function() return #lib.run(query, document) end
  end
  local count, check, elapsed = 0, nil, 0
  local start = os.clock()
  repeat
    check = op()
    count = count + 1
    elapsed = os.clock() - start
  until elapsed * 1000 >= warmup_ms and count >= 2
  local per_op = elapsed / count
  local inner = math.max(1, math.floor(sample_ms / 1000 / per_op + 0.5))
  local samples = math.max(3, math.min(max_samples, math.floor(budget_ms / 1000 / (per_op * inner))))
  local times = {}
  for s = 1, samples do
    collectgarbage("collect")
    local begin = os.clock()
    for _ = 1, inner do op() end
    times[s] = string.format("%.9e", (os.clock() - begin) / inner)
  end
  print(table.concat({ tostring(inner), tostring(check), table.concat(times, " ") }, "\t"))
  io.stdout:flush()
end
