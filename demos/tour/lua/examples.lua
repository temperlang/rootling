-- The site's section examples, from Lua.
--
-- Each `snippet:` block is shown on the site under its section, beside the
-- same example in every other language; demos/run.py runs this program in
-- each language and checks it prints demos/tour/examples.txt.

local rootling = require("rootling")
local JsonPath, JsonPathError = rootling.JsonPath, rootling.JsonPathError
local NameElement, IndexElement = rootling.NameElement, rootling.IndexElement
local json = require("std/json")
local JsonTextProducer, parseJson = json.JsonTextProducer, json.parseJson
local temper = require("temper-core")

-- A std/json tree as JSON text.
local function toJson(value)
  local out = JsonTextProducer()
  value:produce(out)
  return out:toJsonString()
end

-- Runs a query on a document, printing each node's path and value.
local function show(query, document)
  print(query)
  for _, node in ipairs(JsonPath.compile(query):nodes(document)) do
    print("  " .. tostring(node.path) .. " = " .. toJson(node.value))
  end
end

-- snippet: check
-- Check queries people type, say in a settings form, before saving them.
-- Compiling is the check: a query that compiles is ready to run. Temper's
-- errors are thrown as values, which pcall gives back.
for _, query in ipairs({
  "$.store.book[0].title",
  "$.store.book[01]",
  "$['store'",
  "$..book[?length(@.*) > 1]",
  "$..book[?match(@.title, 'M.*') == true]",
}) do
  local ok, result = pcall(JsonPath.compile, query)
  print(query)
  if ok then
    print("  ok")
  elseif temper.instance_of(result, JsonPathError) then
    print(("  error at %d: %s"):format(result.offset, result.message))
  else
    error(result, 0)
  end
end
-- end snippet
print()

-- snippet: paths
-- Each node knows its normalized path, as text or as names and indexes,
-- here made into a JSON Pointer (RFC 6901).
local notes = parseJson([[{"it's": {"a/b": [10, 20]}, "~ok": true}]])
for _, node in ipairs(JsonPath.compile("$..*"):nodes(notes)) do
  local pointer = ""
  for _, element in ipairs(node.path.elements) do
    if temper.instance_of(element, NameElement) then
      pointer = pointer .. "/" .. element.name:gsub("~", "~0"):gsub("/", "~1")
    elseif temper.instance_of(element, IndexElement) then
      pointer = pointer .. "/" .. element.index
    end
  end
  print(tostring(node.path) .. " " .. pointer)
end
-- end snippet
print()

-- snippet: regex
-- match() matches a whole string and search() any part, with I-Regexps
-- (RFC 9485), the same everywhere: `.` is any character but a line
-- break. A pattern that isn't an I-Regexp matches nothing.
local titles = parseJson([=[["Moby-Dick", "moby dick", "Dick Tracy", "Moby\nDick"]]=])
show("$[?match(@, '[Mm]oby.Dick')]", titles)
show("$[?search(@, 'Dick')]", titles)
show("$[?match(@, 'Dick')]", titles)
show("$[?search(@, 'Dick(')]", titles)
-- end snippet
print()

-- snippet: numbers
-- Numbers compare by value, exactly, with no rounding through doubles.
local numbers = parseJson("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]")
show("$[?@ == 1]", numbers)
show("$[?@ == 100]", numbers)
show("$[?@ == 9007199254740993]", numbers)
-- end snippet
