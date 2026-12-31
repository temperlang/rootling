local _connected = {}

do
  -- Rootling's connected code for Lua, inlined in its module, so it reads
  -- `temper` and the module's own locals (`treeOf`, `jsonTreeNavigator`).

  ---A Temper panic, saying why.
  ---@param message string
  function _connected.panicWith(message)
    error(message, 0)
  end

  local mathType = math.type
  local floor = math.floor
  local getmetatable, rawget, type, next, pairs, sort = getmetatable, rawget, type, next, pairs, table.sort
  local loaded = package.loaded

  -- Kinds, whose values are stable (navigator.temper.md).
  local OBJECT, ARRAY, STRING, INTEGER, FLOAT, TRUE, FALSE, NULL = 0, 1, 2, 3, 4, 6, 7, 8
  local SAFE = 9007199254740991 -- 2^53 - 1

  ---@param what string
  local function notJson(what)
    error("JsonValueNavigator: not a JSON value as lua-cjson or dkjson gives (" .. what .. ")", 0)
  end

  -- cjson's null and its empty array, if lua-cjson is loaded, whose
  -- `null` is a light userdata, so Rootling needn't load it.
  ---@param field string
  local function cjsonValue(field)
    local cjson = loaded["cjson"] or loaded["cjson.safe"]
    return type(cjson) == "table" and rawget(cjson, field) or nil
  end

  -- A table's kind: OBJECT, ARRAY, or NULL (a table that's a null
  -- sentinel), by its metatable's mark, else by whether it has element 1.
  ---@param t table
  ---@return integer
  local function tableKind(t)
    local mt = getmetatable(t)
    if mt == nil then
      return t[1] ~= nil and ARRAY or OBJECT
    end
    if type(mt) == "table" then
      local mark = rawget(mt, "__jsontype")
      if mark == "array" then
        return ARRAY
      elseif mark == "object" then
        return OBJECT
      end
      if mt == cjsonValue("array_mt") or mt == cjsonValue("empty_array_mt") then
        return ARRAY
      end
    end
    local dkjson = loaded["dkjson"]
    if t == temper.null or (type(dkjson) == "table" and t == rawget(dkjson, "null")) then
      return NULL
    end
    if temper.instance_of(t, JsonSyntaxTree) then
      notJson("a std/json tree? use JsonTreeNavigator")
    end
    return notJson("a table with a metatable not from a JSON library")
  end

  -- An object's names, sorted, since tables keep no order.
  ---@param t table
  ---@return string[]
  local function sortedNames(t)
    local names, n = {}, 0
    for name in pairs(t) do
      if type(name) ~= "string" then
        notJson("an object with a " .. type(name) .. " key")
      end
      n = n + 1
      names[n] = name
    end
    sort(names)
    return names
  end

  ---JSON text as Lua's own values, for tests: tables as lua-cjson and
  ---dkjson give them, with no JSON library, so from `parseJson`'s tree.
  ---Empty arrays are marked as dkjson marks them, other arrays and
  ---objects plain, and null `temper.null`.
  ---@param text string
  ---@return any
  function _connected.jsonValueOf(text)
    local tree = jsonTreeNavigator
    local arrayMark = { __jsontype = "array" }
    local function convert(node)
      local kind = tree:kind(node)
      if kind == OBJECT or kind == ARRAY then
        local out = {}
        tree:forEachChild(node, function(name, index, child)
          if kind == OBJECT then
            out[name] = convert(child)
          else
            out[index + 1] = convert(child)
          end
        end)
        if kind == ARRAY and next(out) == nil then
          setmetatable(out, arrayMark)
        end
        return out
      elseif kind == STRING then
        return tree:stringOf(node)
      elseif kind == INTEGER then
        -- Lua 5.1's Int64s are Temper's own; cjson gives doubles there.
        local n = tree:integerOf(node)
        return mathType == nil and temper.int64_tofloat64unsafe(n) or n
      elseif kind == FLOAT then
        return tree:floatOf(node)
      elseif kind == TRUE then
        return true
      elseif kind == FALSE then
        return false
      elseif kind == NULL then
        return temper.null
      end
      return tonumber(tree:numberTextOf(node))
    end
    return convert(parseJson(text))
  end

  local cjsonNoted = false

  -- lua-cjson, for tests. Temper libraries can't declare test-only
  -- dependencies yet, so it's looked for here: missing, it fails the
  -- tests, saying how to install it, unless `LUA_CJSON_OPTIONAL` is set,
  -- when the tests read no cjson values, saying so once on stderr.
  local function testCjson()
    local ok, cjson = pcall(require, "cjson")
    if ok then
      return cjson
    elseif os.getenv("LUA_CJSON_OPTIONAL") == nil then
      error("lua-cjson isn't installed, which the Lua tests need: see docs/host-values.md, or set LUA_CJSON_OPTIONAL=1 to test without it", 0)
    elseif not cjsonNoted then
      cjsonNoted = true
      io.stderr:write("note: lua-cjson isn't installed, so the Lua tests read no cjson values\n")
    end
    return nil
  end

  -- A copy of a cjson value (from `decode_array_with_array_mt(true)`)
  -- with plain arrays, and empty ones as `emptyArray()` gives them.
  local function remarked(value, cjson, emptyArray)
    if type(value) ~= "table" then
      return value
    end
    local out = {}
    for key, child in pairs(value) do
      out[key] = remarked(child, cjson, emptyArray)
    end
    if getmetatable(value) == cjson.array_mt and next(value) == nil then
      return emptyArray()
    end
    return out
  end

  -- Whether a cjson value (as above) has an empty array in it.
  local function hasEmptyArray(value, cjson)
    if type(value) ~= "table" then
      return false
    elseif getmetatable(value) == cjson.array_mt and next(value) == nil then
      return true
    end
    for _, child in pairs(value) do
      if hasEmptyArray(child, cjson) then
        return true
      end
    end
    return false
  end

  ---JSON text as lua-cjson gives it, for tests, each way it can: arrays
  ---marked with `array_mt` (`decode_array_with_array_mt(true)`); plain,
  ---with empty arrays as `cjson.empty_array`, and as tables marked with
  ---`empty_array_mt`; and cjson's default, all plain, only where there's
  ---no empty array, which it reads as `{}`. Nulls are `cjson.null`.
  ---None without lua-cjson.
  ---@param text string
  ---@return any[]
  function _connected.cjsonValuesOf(text)
    local cjson = testCjson()
    if cjson == nil then
      return {}
    end
    local marking = cjson.new()
    marking.decode_array_with_array_mt(true)
    local marked = marking.decode(text)
    local values = {
      marked,
      remarked(marked, cjson, function() return cjson.empty_array end),
      remarked(marked, cjson, function() return setmetatable({}, cjson.empty_array_mt) end),
    }
    if not hasEmptyArray(marked, cjson) then
      values[4] = cjson.decode(text)
    end
    return values
  end

  ---Rootling's JsonValueNavigator for Lua: walks tables, strings, numbers,
  ---and booleans as lua-cjson and dkjson give them (see
  ---navigator.temper.md). Not a JsonNavigator subtype: connected code
  ---comes before it.
  local JsonValueNavigator = {}
  JsonValueNavigator.__index = JsonValueNavigator
  setmetatable(JsonValueNavigator, {
    __call = function(cls)
      return setmetatable({}, cls)
    end,
  })
  _connected.JsonValueNavigator = JsonValueNavigator

  ---@param node any
  ---@return integer
  function JsonValueNavigator:kind(node)
    local t = type(node)
    if t == "string" then
      return STRING
    elseif t == "number" then
      if mathType ~= nil and mathType(node) == "integer" then
        return INTEGER
      end
      -- Floats, as Lua 5.1 and LuaJIT keep every number, and lua-cjson
      -- 2.1.0.10 even on Lua 5.4: integers when whole and exact, as in
      -- JavaScript.
      return (node == floor(node) and node >= -SAFE and node <= SAFE) and INTEGER or FLOAT
    elseif t == "boolean" then
      return node and TRUE or FALSE
    elseif t == "table" then
      return tableKind(node)
    elseif node == nil then
      return NULL
    elseif t == "userdata" then
      if node == cjsonValue("null") then
        return NULL
      elseif node == cjsonValue("empty_array") then
        return ARRAY
      end
    end
    return notJson("a " .. t)
  end

  ---@param node any
  ---@param name string
  ---@param missing any
  ---@return any
  function JsonValueNavigator:memberOr(node, name, missing)
    if type(node) == "table" and (getmetatable(node) == nil or tableKind(node) == OBJECT) then
      local value = rawget(node, name)
      if value ~= nil then
        return value
      end
    end
    return missing
  end

  ---@param node any
  ---@param name string
  ---@param visit fun(name: string|nil, index: integer, child: any)
  function JsonValueNavigator:forMember(node, name, visit)
    if type(node) == "table" and (getmetatable(node) == nil or tableKind(node) == OBJECT) then
      local value = rawget(node, name)
      if value ~= nil then
        visit(name, 0, value)
      end
    end
  end

  ---@param node any
  ---@param visit fun(name: string|nil, index: integer, child: any)
  function JsonValueNavigator:forEachChild(node, visit)
    if type(node) ~= "table" then
      return
    end
    local kind = tableKind(node)
    if kind == ARRAY then
      for i = 1, #node do
        visit(temper.null, i - 1, node[i])
      end
    elseif kind == OBJECT then
      local names = sortedNames(node)
      for i = 1, #names do
        local name = names[i]
        visit(name, 0, node[name])
      end
    end
  end

  ---@param node any
  ---@return integer
  function JsonValueNavigator:arrayLength(node)
    local t = type(node)
    if t == "table" then
      return tableKind(node) == ARRAY and #node or -1
    elseif t == "userdata" and node == cjsonValue("empty_array") then
      return 0
    end
    return -1
  end

  ---@param node any
  ---@param index integer
  ---@return any
  function JsonValueNavigator:element(node, index)
    return node[index + 1]
  end

  ---@param node any
  ---@return integer
  function JsonValueNavigator:memberCount(node)
    local count = 0
    for _ in pairs(node) do
      count = count + 1
    end
    return count
  end

  ---@param node any
  ---@return string
  function JsonValueNavigator:stringOf(node)
    return node
  end

  ---@param node any
  ---@return any
  function JsonValueNavigator:integerOf(node)
    if mathType ~= nil and mathType(node) == "integer" then
      return node
    end
    return temper.float64_toint64(node)
  end

  ---@param node any
  ---@return number
  function JsonValueNavigator:floatOf(node)
    return node
  end

  ---@param node any
  ---@return string
  function JsonValueNavigator:numberTextOf(node)
    return tostring(node)
  end

  ---@param node any
  ---@return any
  function JsonValueNavigator:toTree(node)
    return treeOf(self, node)
  end
end
