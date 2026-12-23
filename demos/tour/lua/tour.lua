-- A tour of Rootling, from Lua: `jpath`, a small `jq`-like command that
-- queries JSON with JSONPath.
--
-- The same program exists for each language Rootling supports, and they
-- all print the same text for the same arguments. See demos/README.md for
-- how to run them.

local rootling = require("rootling")
local JsonPath, JsonPathError = rootling.JsonPath, rootling.JsonPathError
local json = require("std/json")
local JsonSyntaxError, JsonTextProducer, parseJson = json.JsonSyntaxError, json.JsonTextProducer, json.parseJson
local temper = require("temper-core")

local usage = "usage: jpath [--values | --first] [-f FILE] QUERY...\n"

-- Prints a mistake in how jpath was run, and exits.
local function fail(message, status)
  io.stderr:write("jpath: ", message, "\n")
  os.exit(status)
end

-- A std/json tree as JSON text.
local function toJson(value)
  local out = JsonTextProducer()
  value:produce(out)
  return out:toJsonString()
end

-- Options first or anywhere: a query always starts with `$`.
local mode = "nodes"
local file = nil
local texts = {}
local args = { ... }
local i = 1
while i <= #args do
  local arg = args[i]
  if arg == "--values" or arg == "--first" then
    mode = arg:sub(3)
  elseif arg == "-f" and i < #args then
    i = i + 1
    file = args[i]
  elseif arg:sub(1, 1) == "-" then
    io.stderr:write("jpath: unknown option ", arg, "\n", usage)
    os.exit(2)
  else
    texts[#texts + 1] = arg
  end
  i = i + 1
end
if #texts == 0 then
  io.stderr:write(usage)
  os.exit(2)
end

-- snippet: compile
-- Compile every query first, so a mistake costs no output. Each error
-- says why and where, in code points from the query's start. Temper's
-- errors are thrown as values, which pcall gives back.
local queries = {}
local invalid = false
for _, text in ipairs(texts) do
  local ok, result = pcall(JsonPath.compile, text)
  if ok then
    queries[#queries + 1] = result
  elseif temper.instance_of(result, JsonPathError) then
    io.stderr:write("jpath: ", result.message, "\n  ", text, "\n  ", (" "):rep(result.offset), "^\n")
    invalid = true
  else
    error(result, 0)
  end
end
if invalid then
  os.exit(2)
end
-- end snippet

local source
if file == nil then
  source = io.read("*a")
else
  local f = io.open(file, "rb")
  if f == nil then
    fail("can't read " .. file, 1)
  end
  source = f:read("*a")
  f:close()
end
local ok, document = pcall(parseJson, source)
if not ok then
  if not temper.instance_of(document, JsonSyntaxError) then
    error(document, 0)
  end
  fail("not JSON: " .. document.problem, 1)
end

-- snippet: run
-- Run each query on the document: every node with its normalized path,
-- only the values, or only the first node. A missing node is temper.null,
-- which is truthy, so null_to_nil makes it nil.
for _, query in ipairs(queries) do
  print("# " .. query.text)
  if mode == "values" then
    for _, value in ipairs(query:values(document)) do
      print(toJson(value))
    end
  elseif mode == "first" then
    local node = temper.null_to_nil(query:first(document))
    if node ~= nil then
      print(tostring(node.path) .. " = " .. toJson(node.value))
    end
  else
    for _, node in ipairs(query:nodes(document)) do
      print(tostring(node.path) .. " = " .. toJson(node.value))
    end
  end
end
-- end snippet
