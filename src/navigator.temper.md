# Navigating documents

Queries walk documents through a `JsonNavigator`, so the same engine
runs on `std/json` trees and, through a navigator of the host's own,
on values a program already has, such as Python's dicts and lists,
without writing them out and parsing them again (see
[docs/host-values.md](../docs/host-values.md)).

    let {
      JsonSyntaxTree, JsonObject, JsonArray, JsonString, JsonBoolean, JsonNull,
      JsonNumeric, JsonInt32, JsonInt64, JsonFloat64, JsonNumericToken, parseJson,
    } = import("std/json");

A navigator reads a document's nodes. Nodes are whatever the
navigator walks, so `null` can't mean "missing": Python's `None` is
JSON null. `memberOr` gives `missing` instead when there's no member
of that name. Members come in the host's order, each name once (the
last, where a host keeps repeats).

Walking asks only what each step needs: `memberOr` gives `missing`,
and `forMember` and `forEachChild` do nothing, for nodes they don't
apply to, and `arrayLength` is -1 for anything but an array, so a step
on a tree costs a type test or two, as it would without a navigator.
Only comparisons and copies ask a node's `kind`, one of these.

Kinds are plain `Int`s, so navigators return them, and functions test
them, without allocating. Their names and values are stable: they
won't change, and navigators written in a host language may return the
numbers themselves.

    export let kindObject = 0;
    export let kindArray = 1;
    export let kindString = 2;
    /** A number that is an integer in 64 bits: `integerOf`. */
    export let kindInteger = 3;
    /** A double: `floatOf`. */
    export let kindFloat = 4;
    /** A number as text, too big for the others: `numberTextOf`. */
    export let kindNumberText = 5;
    export let kindTrue = 6;
    export let kindFalse = 7;
    export let kindNull = 8;

Numbers are 64-bit, since JSON's integers routinely pass 32 bits (ids,
timestamps, and I-JSON's range, up to 2^53 − 1).

A navigator mustn't throw or panic on a node it gave: running a query
never fails only because navigators, and functions, don't.

    export interface JsonNavigator {
      public kind(node: AnyValue): Int;
      /** An object's member named `name`, or `missing` if none or not an object. */
      public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue;
      /** Visits an object's member named `name`, if any: `memberOr`, without a sentinel to test. */
      public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void;
      /** Each member of an object, or element of an array, in order; none for others. */
      public forEachChild(node: AnyValue, visit: ChildVisitor): Void;
      /** An array's elements, or -1 for anything else. */
      public arrayLength(node: AnyValue): Int;
      /** An array's element at `index`, which is in range. */
      public element(node: AnyValue, index: Int): AnyValue;
      /** An object's members. */
      public memberCount(node: AnyValue): Int;
      public stringOf(node: AnyValue): String;
      public integerOf(node: AnyValue): Int64;
      public floatOf(node: AnyValue): Float64;
      public numberTextOf(node: AnyValue): String;
      /** The node as a `std/json` tree, for functions and `LocatedNode.value`: by default, a deep copy. */
      public toTree(node: AnyValue): JsonSyntaxTree { treeOf(this, node) }
    }

A child's visit gets a member's name and 0, or null and an element's
index.

    @fun export interface ChildVisitor(name: String?, index: Int, child: AnyValue): Void;

## Trees

`std/json`'s trees, as `parseJson` gives them. Its `kind` panics,
saying why, on anything else, as a query's document too.

    export class JsonTreeNavigator extends JsonNavigator {
      public kind(node: AnyValue): Int {
        // Classes only, as interface tests cost more; commonest leaves
        // first, since walking never asks.
        if (node is JsonString) {
          kindString
        } else if (node is JsonInt32) {
          kindInteger
        } else if (node is JsonFloat64) {
          kindFloat
        } else if (node is JsonBoolean) {
          if (node.content) { kindTrue } else { kindFalse }
        } else if (node is JsonNull) {
          kindNull
        } else if (node is JsonObject) {
          kindObject
        } else if (node is JsonArray) {
          kindArray
        } else if (node is JsonInt64) {
          kindInteger
        } else if (node is JsonNumericToken) {
          kindNumberText
        } else {
          panicWith("JsonTreeNavigator: not a std/json tree (a host's own JSON value? use JsonValueNavigator)");
          kindNull
        }
      }

      public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue {
        if (node is JsonObject) {
          let values = node.properties.getOr(name, []);
          if (!values.isEmpty) { return values[values.length - 1]; }
        }
        missing
      }

      public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void {
        if (node is JsonObject) {
          let values = node.properties.getOr(name, []);
          if (!values.isEmpty) { visit(name, 0, values[values.length - 1]); }
        }
      }

      public forEachChild(node: AnyValue, visit: ChildVisitor): Void {
        if (node is JsonObject) {
          node.properties.forEach { name: String, values: List<JsonSyntaxTree> =>
            if (!values.isEmpty) { visit(name, 0, values[values.length - 1]); }
          }
        } else if (node is JsonArray) {
          var i = 0;
          for (let element of node.elements) {
            visit(null, i, element);
            i += 1;
          }
        }
      }

      public arrayLength(node: AnyValue): Int {
        if (node is JsonArray) { node.elements.length } else { -1 }
      }

      public memberCount(node: AnyValue): Int { countMembers(node as JsonObject orelse panic()) }

      public element(node: AnyValue, index: Int): AnyValue {
        (node as JsonArray orelse panic()).elements[index]
      }

      public stringOf(node: AnyValue): String { (node as JsonString orelse panic()).content }

      public integerOf(node: AnyValue): Int64 {
        if (node is JsonInt32) { node.content.toInt64() } else { (node as JsonInt64 orelse panic()).content }
      }

      public floatOf(node: AnyValue): Float64 { (node as JsonFloat64 orelse panic()).content }

      public numberTextOf(node: AnyValue): String { (node as JsonNumeric orelse panic()).asJsonNumericToken() }

      public toTree(node: AnyValue): JsonSyntaxTree { node as JsonSyntaxTree orelse panic() }
    }

It's stateless, so Rootling keeps one.

    let jsonTreeNavigator: JsonNavigator = new JsonTreeNavigator();

Any navigator's node as a tree, copied deeply.

    @keep
    let treeOf(navigator: JsonNavigator, node: AnyValue): JsonSyntaxTree {
      let kind = navigator.kind(node);
      when (kind) {
        kindObject -> do {
          let properties = new MapBuilder<String, List<JsonSyntaxTree>>();
          navigator.forEachChild(node) { name: String?, i: Int, member: AnyValue =>
            properties[name ?? ""] = [treeOf(navigator, member)];
          }
          new JsonObject(properties.toMap())
        }
        kindArray -> do {
          let elements = new ListBuilder<JsonSyntaxTree>();
          let n = navigator.arrayLength(node);
          for (var i = 0; i < n; i += 1) { elements.add(treeOf(navigator, navigator.element(node, i))); }
          new JsonArray(elements.toList())
        }
        kindString -> new JsonString(navigator.stringOf(node));
        kindInteger -> new JsonInt64(navigator.integerOf(node));
        kindFloat -> new JsonFloat64(navigator.floatOf(node));
        kindNumberText -> new JsonNumericToken(navigator.numberTextOf(node));
        kindTrue -> new JsonBoolean(true);
        kindFalse -> new JsonBoolean(false);
        else -> new JsonNull();
      }
    }

## JSON values

`JsonValueNavigator` walks the host language's own JSON values, where
it has a usual model for them. **Experimental**, and for C#,
JavaScript, Lua, and Python only so far:

- C#: System.Text.Json's `JsonElement`s, as `JsonDocument` gives them
  (`nodesIn(document.RootElement, navigator)`), with numbers of the
  kinds `parseJson` gives, from their text, and a repeated name's last
  value at its first place, as trees have it. The document must stay
  undisposed while its results are read.
- JavaScript: plain objects, arrays, strings, numbers, booleans, and
  `null`, as `JSON.parse` gives them; whole numbers up to 2^53 - 1 are
  integers, other numbers doubles, and `bigint`s integers too, as
  number text past 64 bits.
- Lua: plain tables, strings, numbers, and booleans, as lua-cjson or
  dkjson gives them. Null is `cjson.null`, dkjson's `json.null`,
  Temper's `temper.null`, or a document of `nil`. A table is an array
  if its metatable says so (dkjson's `__jsontype`, cjson's `array_mt`,
  or `cjson.empty_array` itself), or if it has an element 1; otherwise
  it's an object, so an empty table without a mark is `{}`, as cjson
  writes it. Objects' members come sorted by name, since tables keep no
  order. Integers are Lua's, and floats that are whole up to 2^53 - 1,
  as in JavaScript (all numbers on Lua 5.1 and LuaJIT, and lua-cjson
  2.1.0.10's even on Lua 5.4).
- Python: dicts, lists, `str`, `int`, `float`, `bool`, and `None`, as
  `json.loads` gives them, with `int`s past 64 bits as number text.

In C++, Java, and Rust, making one panics, saying it isn't supported
there yet: use `nodes`, on `std/json` trees. In the interpreter it
walks trees, as `JsonTreeNavigator` does. See [host
values](../docs/host-values.md) for how each host's values differ from
trees.

Like the tree navigator, its `kind` panics, saying why, on a node that
isn't one of these, as a query's document, which a query checks
first. Walks pass over nodes they can't read, but anything reading one
asks its kind.

The language without a value navigator, if this is one, by name.

    @connected(["cpp", "java", "rust"])
    @keep
    let valueNavigatorMissingIn(): String { "" }

A panic, saying why, for wrong input.

    @connected
    @keep
    let panicWith(message: String): Void { panic() }

    @connected(["csharp", "js", "lua", "py"])
    export class JsonValueNavigator extends JsonNavigator {
      public constructor() {
        let missingIn = valueNavigatorMissingIn();
        if (!missingIn.isEmpty) {
          panicWith("JsonValueNavigator isn't supported yet in ${missingIn}: query std/json trees, with nodes or JsonTreeNavigator");
        }
      }
      public kind(node: AnyValue): Int { jsonTreeNavigator.kind(node) }
      public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue {
        jsonTreeNavigator.memberOr(node, name, missing)
      }
      public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void {
        jsonTreeNavigator.forMember(node, name, visit);
      }
      public forEachChild(node: AnyValue, visit: ChildVisitor): Void {
        jsonTreeNavigator.forEachChild(node, visit);
      }
      public arrayLength(node: AnyValue): Int { jsonTreeNavigator.arrayLength(node) }
      public element(node: AnyValue, index: Int): AnyValue { jsonTreeNavigator.element(node, index) }
      public memberCount(node: AnyValue): Int { jsonTreeNavigator.memberCount(node) }
      public stringOf(node: AnyValue): String { jsonTreeNavigator.stringOf(node) }
      public integerOf(node: AnyValue): Int64 { jsonTreeNavigator.integerOf(node) }
      public floatOf(node: AnyValue): Float64 { jsonTreeNavigator.floatOf(node) }
      public numberTextOf(node: AnyValue): String { jsonTreeNavigator.numberTextOf(node) }
      public toTree(node: AnyValue): JsonSyntaxTree { jsonTreeNavigator.toTree(node) }
    }

## Tests

A navigator of a program's own, over a small tree of `Fake` nodes,
runs the same engine: selectors, filters comparing with literals,
functions, and paths. Each value comes back as the navigator's own
node, and `value` copies it into a `std/json` tree, with `toTree`'s
default.

    class Fake(public kind: Int, public text: String, public names: List<String>, public items: List<Fake>) extends HeldValue {}

    let fake(kind: Int, text: String): Fake { new Fake(kind, text, [], []) }

    class FakeNavigator extends JsonNavigator {
      public kind(node: AnyValue): Int { (node as Fake orelse panic()).kind }
      public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue {
        let f = node as Fake orelse panic();
        if (f.kind == kindObject) {
          for (var i = 0; i < f.names.length; i += 1) {
            if (f.names[i] == name) { return f.items[i]; }
          }
        }
        missing
      }
      public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void {
        let member = memberOr(node, name, this);
        if (!(member is FakeNavigator)) { visit(name, 0, member); }
      }
      public forEachChild(node: AnyValue, visit: ChildVisitor): Void {
        let f = node as Fake orelse panic();
        if (f.kind == kindObject) {
          for (var i = 0; i < f.names.length; i += 1) { visit(f.names[i], 0, f.items[i]); }
        } else if (f.kind == kindArray) {
          for (var i = 0; i < f.items.length; i += 1) { visit(null, i, f.items[i]); }
        }
      }
      public arrayLength(node: AnyValue): Int {
        let f = node as Fake orelse panic();
        if (f.kind == kindArray) { f.items.length } else { -1 }
      }
      public memberCount(node: AnyValue): Int { (node as Fake orelse panic()).names.length }
      public element(node: AnyValue, index: Int): AnyValue { (node as Fake orelse panic()).items[index] }
      public stringOf(node: AnyValue): String { (node as Fake orelse panic()).text }
      public integerOf(node: AnyValue): Int64 { (node as Fake orelse panic()).text.toInt64() orelse panic() }
      public floatOf(node: AnyValue): Float64 { (node as Fake orelse panic()).text.toFloat64() orelse panic() }
      public numberTextOf(node: AnyValue): String { (node as Fake orelse panic()).text }
    }

Another navigator's nodes, counting the copies into trees, in a held
counter, so no navigator method changes its navigator.

    class Counter { public var count: Int = 0; }

    class CopyCountingNavigator(private inner: JsonNavigator, public copies: Counter) extends JsonNavigator {
      public kind(node: AnyValue): Int { inner.kind(node) }
      public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue { inner.memberOr(node, name, missing) }
      public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void { inner.forMember(node, name, visit); }
      public forEachChild(node: AnyValue, visit: ChildVisitor): Void { inner.forEachChild(node, visit); }
      public arrayLength(node: AnyValue): Int { inner.arrayLength(node) }
      public element(node: AnyValue, index: Int): AnyValue { inner.element(node, index) }
      public memberCount(node: AnyValue): Int { inner.memberCount(node) }
      public stringOf(node: AnyValue): String { inner.stringOf(node) }
      public integerOf(node: AnyValue): Int64 { inner.integerOf(node) }
      public floatOf(node: AnyValue): Float64 { inner.floatOf(node) }
      public numberTextOf(node: AnyValue): String { inner.numberTextOf(node) }
      public toTree(node: AnyValue): JsonSyntaxTree {
        copies.count += 1;
        inner.toTree(node)
      }
    }

    test("a navigator of a program's own") {
      // {"a": [1, "x", 2.5, true, null], "b": {"c": "y"}}
      let document = new Fake(kindObject, "", ["a", "b"], [
        new Fake(kindArray, "", [], [
          fake(kindInteger, "1"), fake(kindString, "x"), fake(kindFloat, "2.5"),
          fake(kindTrue, ""), fake(kindNull, ""),
        ]),
        new Fake(kindObject, "", ["c"], [fake(kindString, "y")]),
      ]);
      let copies = new Counter();
      let navigator = new CopyCountingNavigator(new FakeNavigator(), copies);
      let pathsIn(query: String): String {
        (JsonPath.compile(query) orelse panic()).nodesIn(document, navigator).join(" ") { n => n.path.toString() }
      }
      assert(pathsIn("$..*") == "$['a'] $['b'] $['a'][0] $['a'][1] $['a'][2] $['a'][3] $['a'][4] $['b']['c']");
      assert(pathsIn("$.a[?@ > 1]") == "$['a'][2]");
      assert(pathsIn("$.a[?@ == 1.0 || @ == null || @ == true]") == "$['a'][0] $['a'][3] $['a'][4]");
      assert(pathsIn("$[?@.c == 'y']") == "$['b']");
      assert(pathsIn("$[?@.c == $.b.c]") == "$['b']");
      assert(pathsIn("$[?length(@) == 5]") == "$['a']");
      assert(pathsIn("$.a[-1:0:-2]") == "$['a'][4] $['a'][2]");
      // Steps that don't apply to a node select nothing.
      for (let query of ["$.a.c", "$.b[0]", "$.b[0:1]", "$.a[0].c", "$.a[0][0]", "$.a[0].*", "$.b.c.d", "$.b[?@ == 1].x"]) {
        assert(pathsIn(query) == "") { query };
      }
      assert(pathsIn("$..c") == "$['b']['c']");
      assert(pathsIn("$.a[1,-1]") == "$['a'][1] $['a'][4]");
      assert(pathsIn("$[?@ == $.b]") == "$['b']");
      assert(pathsIn("$[?@.c == $.b.c && count(@.*) == 1]") == "$['b']");
      // Functions read their arguments through the navigator, without
      // copying them into trees, built-ins and extensions alike.
      assert(pathsIn("$[?length(@) == 1]") == "$['b']");
      assert(pathsIn("$.a[?match(@, 'x') || search(@, 'x')]") == "$['a'][1]");
      assert(pathsIn("$[?value(@.c) == 'y']") == "$['b']");
      assert(pathsIn("$[?value(@.*) == $.b.c]") == "$['b']");
      assert(pathsIn("$[?length(value(@.c)) == 1]") == "$['b']");
      let pathsWithIn(query: String): String {
        (JsonPath.compile(query, testExtensions()) orelse panic()).nodesIn(document, navigator).join(" ") { n => n.path.toString() }
      }
      assert(pathsWithIn("$[?first(@.*) == 'y']") == "$['b']");
      assert(pathsWithIn("$.a[?is_string(@)]") == "$['a'][1]");
      assert(pathsWithIn("$[?is_string(first(@.*))]") == "$['b']");
      assert(copies.count == 0);
      let values = (JsonPath.compile("$.b.c") orelse panic()).valuesIn(document, navigator);
      assert((values[0] as Fake orelse panic()).text == "y");
      let node = (JsonPath.compile("$.b") orelse panic()).nodesIn(document, navigator)[0];
      assert(jsonText(node.value) == "{\"c\":\"y\"}");
      assert(copies.count == 1);
    }

The value navigator, on the host's own values as its own parser gives
them (`jsonValueOf`, which is `parseJson` where there's no value
navigator), selects what the tree navigator does from `parseJson`'s
tree, the same paths in the same order: repeated names give their
last value, at the name's first place. Numbers are checked by
comparisons, which hold however a host keeps them, and, on hosts that
keep integers exactly (not JavaScript), by kind too.

    @connected(["csharp", "js", "lua", "py"])
    @keep
    let jsonValueOf(text: String): AnyValue { parseJson(text) orelse panic() }

In Lua, `cjsonValuesOf` gives the same text as lua-cjson parses it,
each way it can mark arrays (see `src/_connected.lua`), if it's
installed; elsewhere, none. Its numbers are all doubles, as cjson's
are, so its paths are checked here only where numbers compare by
value, and its kinds below.

    @connected(["lua"])
    @keep
    let cjsonValuesOf(text: String): List<AnyValue> { [] }

    test("host values") {
      if (!valueNavigatorMissingIn().isEmpty) { return; }
      let host = new JsonValueNavigator();
      let checkIn(documents: List<AnyValue>, text: String, queries: List<String>): Void {
        let tree = parseJson(text) orelse panic();
        for (let document of documents) {
          for (let query of queries) {
            let path = JsonPath.compile(query) orelse panic();
            let byHost = path.nodesIn(document, host).join(" ") { n => n.path.toString() };
            let byTree = path.nodes(tree).join(" ") { n => n.path.toString() };
            assert(byHost == byTree) { "${query} on ${text}: ${byHost}, not ${byTree}" };
          }
        }
      }
      let check(text: String, queries: List<String>): Void {
        let documents = new ListBuilder<AnyValue>();
        documents.add(jsonValueOf(text));
        documents.addAll(cjsonValuesOf(text));
        checkIn(documents.toList(), text, queries);
      }
      let checkExact(text: String, queries: List<String>): Void { checkIn([jsonValueOf(text)], text, queries); }
      let repeats = "{\"a\": 1, \"b\": [2, {\"c\": 3, \"c\": 4}], \"a\": 5}";
      check(repeats, [
        "$.*", "$..*", "$.a", "$.b[1].c", "$[?@ == 5]", "$.b[?@.c == 4]", "$.b[?@.c == 3]",
        "$.b[?length(@) == 1]", "$.b[?count(@.*) == 1]", "$.b[?value(@.c) == 4]",
      ]);
      // A copy has each name once; a tree's own `value` keeps repeats.
      let node = (JsonPath.compile("$.b[1]") orelse panic()).nodesIn(jsonValueOf(repeats), host)[0];
      assert(jsonText(treeOf(host, node.hostValue)) == "{\"c\":4}");
      assert(host.memberCount(jsonValueOf(repeats)) == 2);
      check("[1, 1.0, 0.5, -0, 1e2, 1E-2, \"1\", true, false, null, [], {}, [1], {\"x\": 1}]", [
        "$[?@ == 1]", "$[?@ < 1]", "$[?@ == 100]", "$[?@ == 0.01]", "$[?@ == 0]", "$[?@ == '1']",
        "$[?@ == true]", "$[?@ == false]", "$[?@ == null]", "$[?@ == $[12]]", "$[?@ == $[13]]",
        "$[?length(@) == 0]", "$[?length(@) == 1]", "$[?@ > 'a' || @ >= 1]", "$[-3:]", "$[::-4]",
      ]);
      // Nulls and empty arrays and objects, nested, which hosts mark
      // their own ways.
      check("[null, [null], {\"a\": null, \"b\": []}, [[]], {\"c\": {}}, [], {}, [{}, [], null]]", [
        "$..*", "$..[?@ == null]", "$..[?length(@) == 0]", "$[?@ == $[3]]", "$..[?@ == $[5]]",
        "$..[?@ == $[6]]", "$..[?count(@.*) == 1]", "$[1][0]", "$[2].a", "$[2].b", "$[3][0]", "$..[0]",
        "$[*][?@ == null]", "$..c", "$[5][0]", "$[7][1:]",
      ]);
      check("[]", ["$", "$[0]", "$.*", "$..*", "$[?@ == null]", "$[?length(@) == 0]"]);
      check("{}", ["$", "$.a", "$.*", "$..*"]);
      check("null", ["$", "$.a", "$[0]", "$.*"]);
      // Names in sorted order, as Lua, whose tables keep none, walks them.
      check("{\"a\\u0062\": \"d\", \"x\": [{\"y\": [1, {\"z\": \"\\u00e9\"}]}]}", [
        "$..z", "$..*", "$.x[0].y[1:]", "$.x[-1].y[-1].z", "$.ab", "$[?@ == 'd']",
        "$..[?match(@, '.')]", "$..[?search(@, '\u{e9}')]",
      ]);
      // Exact past 2^53 where the host keeps 64-bit integers exactly, and
      // number text past 64 bits where it keeps those too.
      if (host.kind(jsonValueOf("9007199254740993")) == kindInteger) {
        checkExact("[9007199254740993, 9007199254740992, 9223372036854775807, -9223372036854775807, 1, 1.0]", [
          "$[?@ == 9007199254740993]", "$[?@ > 9007199254740992]", "$[?@ == 9223372036854775807]",
          "$[?@ < -9223372036854775806]",
        ]);
      }
      if (host.kind(jsonValueOf("100000000000000000000")) == kindNumberText) {
        let numbers = "[9007199254740993, 9007199254740992, 9223372036854775807, 9223372036854775808, -9223372036854775809, 100000000000000000000, 1, 1.0, 1e2, 2.5E-3, -0, 1.5e300]";
        checkExact(numbers, [
          "$[?@ == 9007199254740993]", "$[?@ > 9007199254740992]", "$[?@ == 9223372036854775807]",
          "$[?@ < -9223372036854775807]", "$[?@ == 100000000000000000000]",
        ]);
        // std/json gives -2^63 as number text, for now, and hosts an
        // integer, so its kind isn't compared below.
        checkExact("[-9223372036854775808, -9223372036854775807]", ["$[?@ < -9223372036854775807]", "$[?@ == -9223372036854775807]"]);
        let kinds(navigator: JsonNavigator, array: AnyValue): String {
          let out = new ListBuilder<String>();
          navigator.forEachChild(array) { name: String?, i: Int, child: AnyValue => out.add(navigator.kind(child).toString()); }
          out.join(" ") { k => k }
        }
        let hostKinds = kinds(host, jsonValueOf(numbers));
        let treeKinds = kinds(jsonTreeNavigator, parseJson(numbers) orelse panic());
        assert(hostKinds == treeKinds) { "${hostKinds}, not ${treeKinds}" };
      }
    }

Where a host's JSON numbers are all doubles (JavaScript's, Lua 5.1's
and LuaJIT's, and lua-cjson's, even on Lua 5.4), whole ones up to
2^53 − 1 in magnitude are integers, `Int64`s in a copy, so `4` copies
as `4`, not `4.0`. Past that a double may not be exact, so it's a
float, as fractions are; `-0` is `0`, as such hosts can't tell `-0`
from `-0.0`.

    test("whole doubles are integers") {
      if (!valueNavigatorMissingIn().isEmpty) { return; }
      let host = new JsonValueNavigator();
      let text = "[4, 9007199254740991, -9007199254740991, 9007199254740992, -9007199254740992, -0, -0.0, 1e300, 2.5]";
      let documents = new ListBuilder<AnyValue>();
      // The host's own values, where it keeps doubles only.
      if (host.kind(jsonValueOf("9007199254740993")) != kindInteger) { documents.add(jsonValueOf(text)); }
      documents.addAll(cjsonValuesOf(text));
      for (let document of documents.toList()) {
        let kinds = new ListBuilder<String>();
        host.forEachChild(document) { name: String?, i: Int, child: AnyValue => kinds.add(host.kind(child).toString()); }
        assert(kinds.join(" ") { k => k } == "3 3 3 4 4 3 3 4 4");
        let copy = jsonText(treeOf(host, document));
        let expected = "[4,9007199254740991,-9007199254740991,9007199254740992.0,-9007199254740992.0,0,0,1.0e+300,2.5]";
        assert(copy == expected) { copy };
      }
    }

A navigator given what it can't read panics, saying so, rather than
selecting nothing: a query checks its document first, and `kind`
checks each node it's asked about. Where there's no value navigator
yet, making one panics.

    test("wrong input panics") { test =>
      let path = JsonPath.compile("$.a") orelse panic();
      let tree = parseJson("{\"a\": 1}") orelse panic();
      // A node of the test navigator's, which neither reads.
      let other = fake(kindNull, "");
      test.assertPanics { path.nodesIn(other, jsonTreeNavigator); };
      test.assertPanics { jsonTreeNavigator.kind(other); };
      if (valueNavigatorMissingIn().isEmpty) {
        let host = new JsonValueNavigator();
        test.assertPanics { path.nodesIn(other, host); };
        test.assertPanics { host.kind(other); };
        let document = jsonValueOf("{\"a\": 1}");
        if (!(document is JsonSyntaxTree)) {
          // Each the other's documents.
          test.assertPanics { path.nodesIn(tree, host); };
          test.assertPanics { path.nodesIn(document, jsonTreeNavigator); };
        }
        assert(path.nodesIn(document, host).length == 1);
      } else {
        test.assertPanics { new JsonValueNavigator(); };
      }
      assert(path.nodes(tree).length == 1);
    }

The tree navigator gives what `nodes` and `values` give.

    test("the tree navigator") {
      let document = parseJson("{\"a\": [1, {\"b\": null}]}") orelse panic();
      let path = JsonPath.compile("$..*") orelse panic();
      let trees = new JsonTreeNavigator();
      let byNavigator = path.nodesIn(document, trees).join(" ") { n => n.path.toString() };
      assert(byNavigator == path.nodes(document).join(" ") { n => n.path.toString() });
      assert(path.valuesIn(document, trees).join(",") { v => jsonText(v as JsonSyntaxTree orelse panic()) } == "[1,{\"b\":null}],1,{\"b\":null},null");
    }

Kinds are stable, names and values both, since navigators in host
languages may return the numbers.

    test("kinds are stable") {
      let kinds = [
        kindObject, kindArray, kindString, kindInteger, kindFloat,
        kindNumberText, kindTrue, kindFalse, kindNull, kindNothing,
      ];
      assert(kinds.join(" ") { k => k.toString() } == "0 1 2 3 4 5 6 7 8 -1");
    }
