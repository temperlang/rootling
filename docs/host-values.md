# Querying host values (design note)

Open question 5 in the [plan](plan.md). Prototyped on 2026-12-29 in
four rounds, and a fifth on 2026-12-31. The first ran trees through
the navigator over the 1.5x budget on JavaScript; the second, with
cheaper steps, came within it
on every backend measured and is merged: queries walk documents
through a `JsonNavigator` (`src/navigator.temper.md`), and Python's
own values through an experimental connected one. The third has
functions read their arguments through the navigator too, and adds a
connected navigator for JavaScript's own values; the fourth, one for
C#'s `System.Text.Json` `JsonElement`s. The fifth adds Lua's tables,
and has every navigator panic, saying why, on what it can't read.

## The problem

Rootling queries `std/json` trees, so a program that already holds
JSON, a Python `dict`, a JavaScript object, a Jackson `JsonNode`, a
`System.Text.Json` `JsonElement`, a `serde_json::Value`, a Lua table,
must write it out and parse it again with `parseJson`. On the 2.6 MB
benchmark document that load is 2 times the native parser's time in
Java, 5 in C#, 9 in JavaScript and Rust, and 77 in Python
([benchmarks](benchmarks.md#loading-documents)), and the tree takes 2
to 6 times the memory. For one query on a big document, loading is
most of the work.

## A navigator

The query engine walks documents through an interface, with the
`std/json` tree as one implementation, so there is still one engine.
As merged (round two):

```temper
export interface JsonNavigator {
  public kind(node: AnyValue): Int;  // object, array, string, integer, float, number text, true, false, null
  public memberOr(node: AnyValue, name: String, missing: AnyValue): AnyValue;  // missing if none, or not an object
  public forMember(node: AnyValue, name: String, visit: ChildVisitor): Void;
  public forEachChild(node: AnyValue, visit: ChildVisitor): Void;  // members or elements, in order
  public arrayLength(node: AnyValue): Int;  // -1 if not an array
  public element(node: AnyValue, index: Int): AnyValue;
  public memberCount(node: AnyValue): Int;
  public stringOf(node: AnyValue): String;  // also integerOf, floatOf, numberTextOf
  public toTree(node: AnyValue): JsonSyntaxTree { treeOf(this, node) }
}
```

(As of 2026-12-30, with `int64Of` and `float64Of` renamed and a
default `toTree`. Dropping `forMember` for `memberOr` and a sentinel
test was measured then and kept out: name steps slowed by up to 8x on
JavaScript, whose type tests are slow, and 1.4x overall on Rust.)

`JsonPath` has `nodesIn(document, navigator)` and `valuesIn`, giving
nodes whose `hostValue` is the host's own value, so results need no
conversion back. Absence can't be `null`: Python's `None`, Lua's
`cjson.null`, and serde's `Value::Null` are JSON null, so lookups take
a `missing` sentinel or a visitor.

## Who writes the adapters

**Host-written, against a pure-Temper interface.** Each user implements
`JsonNavigator` in their language: about 40 lines for Python or JS, 50
to 60 for Jackson, `JsonElement`, serde, nlohmann's `json` in C++, or a
Lua JSON library's tables. Rootling would ship these as optional
source files per backend, copied or vendored, beside tests. No
dependencies forced on anyone, but every user repeats the glue, and
implementing Temper interfaces in Rust and C++ is clumsy.

**`@connected` helpers in Rootling.** User libraries can connect
functions and classes to host code: a module's `_connected.js`,
`__connected__.py`, `_connected.lua`, `_connected.rs`, `_connected.hpp`,
or `NAMEConnected.java` / `.cs` beside it (see Temper's
`functions/connected` and `types/connected` funtests). A connected
navigator with a list of backends, `@connected(["csharp", "js", "lua",
"py"])`, and a Temper body over `std/json` trees as the pure fallback,
which the interpreter and unlisted backends use, keeps the semantics in
pure Temper. Connected code must match the names Temper generates,
handle `null` for defaulted parameters (connected classes can't have
defaults at all), and can reach unexported Temper helpers only via
`@keep`. Its catch: anything not built into the host becomes
Rootling's dependency (backend configs' `dependencies`), so Jackson,
serde_json, or nlohmann would land on every user.

## Costs and edge cases

- **Speed:** each step is a call through the interface instead of a
  field read on a known class, so queries on trees are up to a third
  slower ([round two](#round-two-2026-12-29)), against loads 2 to 77
  times faster. Exact number comparison still needs the int, float, or
  decimal kind, which hosts know.
- **Repeated names:** Python, JS, serde, and Jackson keep the last;
  `JsonElement` keeps all, so its navigator gives only the last, at
  the name's first place, as Rootling's trees do (open question 6).
- **Numbers:** JS has only doubles, so 2^53 + 1 is lost when parsed, not
  queried ([JavaScript](#javascript)); Python ints and Jackson's
  `BigDecimal` exceed 64 bits and go as decimal text; serde's
  `arbitrary_precision` likewise.
- **Order:** results follow the host's member order, which RFC 9535
  leaves open: JS puts integer-like keys first, serde without
  `preserve_order` sorts keys, and Lua tables have no order. "Same
  nodes in the same order everywhere" would hold only for trees.
- **NaN and infinities:** Python's `json` accepts them by default; they
  compare as Rootling compares doubles (open question 7).
- **Lua:** an empty table is an object or an array only by the library's
  metatable or sentinel, and tables keep no order
  ([round five](#round-five-2026-12-31)).
- **Mutation:** the host value must not change while a query runs.

## Recommendation

Done: the engine is generic over a navigator, as round two kept trees
within the budget, and C#, JavaScript, Lua, and Python have connected
navigators over their usual JSON values (rounds three to five). C++,
Java, and Rust have no JSON model in the box, and Rootling takes no
dependencies for one, so there `JsonValueNavigator` panics, saying it
isn't supported yet, until Temper libraries can declare optional host
dependencies (then Jackson, nlohmann/json, and serde_json). The tree API stays as it was. Python's navigator stays
experimental until it has users; faster `std/json` parsing still
helps every library.

## Round one (2026-12-29)

Built as sketched, with a few changes: nodes are `AnyValue`, not a type
parameter, so one compiled query runs with any navigator (a literal is
a tree, read by the tree navigator, beside a node read by the run's);
`memberOr(node, name, missing)` gives a sentinel for no member, one
dict lookup in Python; and `forEachElement` joins `forEachMember`, so
arrays aren't walked by index through the interface. Results were
`LocatedNode`s with `hostValue`, and `value` copied a host node into a
tree on demand. Functions take trees (`ValueArg` is public), so a
host value passed to one is copied first. The Python navigator was a
connected class (`@connected(["py"])`, `__connected__.py`) over dicts,
lists, `str`, `int`, `float`, `bool`, and `None`, with the tree
navigator as its Temper fallback. Temper at 94e172d3e; Rootling at
0ea2440.

**Correctness.** The compliance suite passed 749 of 753 through both
navigators, the same 4 failing (Unicode categories), including Python
over `json.loads` values. All 19 benchmark queries gave Rootling's
values in the same order. Rootling's tests passed on Python, Lua, and
JavaScript, with new ones for a navigator of a program's own.

**Query speed on trees,** the generic engine's time over today's: the
geometric mean over the 19 queries on the medium and large documents,
each query run by both builds in turn.

| Language | Generic over today's | Slowest queries |
|---|---|---|
| Java | 1.01 | 1.3 (`index`) |
| Rust | 1.30 | 1.5 (wildcard, slice) |
| Python | 1.40 (1.34 in an earlier round) | 2.0 (`index`, microseconds) |
| JavaScript | 1.55 (1.65 before `forEachElement`) | 2.0 (union), 1.9 (descendants) |

C#, C++, and Lua weren't measured. Each step costs an interface call,
and classifying a node by `kind` takes up to 9 type checks for a leaf
where today's code asks only "object or array?".

**Python over its own values,** through the connected navigator: queries
take 0.98 of today's time on trees (0.6 on descendants), except
`length()`, 3.0 to 3.3 times, since its argument is copied into a tree.
With loading, on the large document (2.6 MB), median seconds:

| Query | Rootling: `parseJson` + query | Rootling: `json.loads` + query | python-jsonpath: `json.loads` + query |
|---|---|---|---|
| `$.store.name` | 2.09 | 0.027 | 0.023 |
| `$.products[?(@.price < 20)].sku` | 2.10 | 0.034 | 0.046 |
| `$.orders[?(@.items[?(@.qty > 4)])].id` | 2.25 | 0.059 | 0.191 |
| `$..*` | 3.03 | 0.384 | 1.03 |

`parseJson` alone took 1.98 s, and `json.loads` 0.026 s. One query on a
document a Python program already has goes from seconds to tens of
milliseconds, faster than python-jsonpath except on the trivial query.

## Round two (2026-12-29)

**The cause.** Profiling JavaScript (`node --cpu-prof`, `$..sku` on the
large document) put half the time in Temper's JS type test, a
`Symbol.hasInstance` that looks a class's key up the prototype chain;
today's engine spends a third there. Round one's `kind` took up to 9
such tests on a leaf, and selectors asked it at every step, then the
navigator tested again inside `memberOr` or `element`.

**The change.** Steps ask only what they need, and the navigator's own
test is the only one: `memberOr`, `forMember`, and `forEachChild` do
nothing for nodes they don't apply to, and `arrayLength` is -1 for
anything but an array. A name selector visits its member through
`forMember`, to spare a sentinel test per node; `forEachChild` gives a
member's name or an element's index to one visitor, so wildcards,
filters, and descendants make one call per node. `kind` is asked only
by comparisons and copies, and tests leaves first. Walks stay callbacks, which round one found
faster than index loops on JavaScript, as `element` must test the
node's class each time.

**Query speed on trees,** the generic engine's time over today's, as in
round one (19 queries, medium and large documents, each run by both
builds in turn; geometric mean per round of 3):

| Language | Round two | Round one | Slowest queries |
|---|---|---|---|
| Java | 0.98 to 1.00 | 1.01 | 1.25 (descendants, medium) |
| Lua | 1.18 to 1.33 | not measured | 1.9 (`filter-or`, medium) |
| Rust | 1.22 | 1.30 | 1.6 (slice, wildcard) |
| Python | 1.28 to 1.33 | 1.40 | 1.7 (`$..*`) |
| JavaScript | 1.35 to 1.37 | 1.55 | 1.7 (slice, `filter-and`) |

C# and C++ weren't measured. The machine was shared with other jobs,
so single queries vary by a tenth or two between rounds.

**Python over its own values,** through the connected navigator, over
today's engine on trees: 1.00 to 1.07, but `length()` 2.5 to 3.2
times, since its argument is copied into a tree. Its type tests now
guard each step, as the contract asks, costing a few percent against
round one's 0.98. The compliance suite passed 749 of 753 through both
navigators again, the same 4 failing.

**Not done.** Slices and index lookups still test the array's class
once per element they read; a `forEachElement` over a range could
spare that. Functions still took trees, so `length()` on a host value
copied it (done in round three). Faster `std/json` parsing would still
help every host.

## Round three (2026-12-29)

**Functions read nodes.** A `ValueArg` is now a node and its navigator,
`ValueArg(node, navigator)`, or Nothing, so built-in functions and
extensions read a host value in place: `kind`, then `stringOf`,
`arrayLength`, and so on, through `navigator`. `value` still copies it
into a tree, for functions that want one, and `ValueArg.ofTree(tree)`,
with null for Nothing, replaces `new ValueArg(tree)`. A function's
value result keeps its navigator, so `value()` gives back the host's
node, uncopied, and comparisons read it with that navigator.
`LocatedNode.navigator` is public, for extensions that pass a node on.
Breaking for extensions that build values (`new ValueArg(tree)`
becomes `ValueArg.ofTree(tree)`); reading `.value` works as before.

**JavaScript.** `JsonValueNavigator` is connected for JavaScript too
(`src/_connected.js`), over what `JSON.parse` gives. It differs from
trees in its numbers and member order:

- Every number is a double. Whole ones up to 2^53 - 1 are integers,
  others doubles, so `1` and `1.0` are one value, as RFC 9535 has it.
  `JSON.parse` rounds 9007199254740993 to the double 2^53 before
  Rootling sees it, so `$[?@ == 9007199254740993]` selects it from a
  tree but not from parsed JavaScript, while `== 9007199254740992`
  does; comparisons are still exact, of the value the host holds.
  `bigint`s, as a reviver might give, are integers, as number text
  past 64 bits.
- Repeated names keep the last, as Rootling's trees do.
- Members come in JavaScript's order: integer-like names first, in
  numeric order, then the rest as written.
- Only own members count, so `$.constructor` selects nothing.

**Query speed on trees,** today's engine over round two's, as before
(19 queries, medium and large documents, geometric mean per round):

| Language | Rounds | Slowest queries |
|---|---|---|
| Java | 0.97 | 1.2 (`filter-or`, medium) |
| JavaScript | 1.00, 1.01 | 1.6 (`descendant-filter`, medium; 1.00 run in one process) |
| Python | 0.99, 1.00 | 1.25 (`filter-nested`, large) |
| Rust | 0.97, 0.99 | 1.3 (`filter-compare`, large) |

One round on the final build for Java, Python, and Rust, two for
JavaScript, plus one each on a build whose `length` tested the kind
first (Python's `length` 1.5 times; arrays are now tested first).
Single queries vary by a few tenths between rounds.

**Host values over trees,** the value navigator's time over the tree's:
JavaScript 0.46 to 0.47, Python 0.74 to 0.77 (geometric means), with
`length()` now 0.5 to 0.9 instead of round two's 2.5 to 3.2. The compliance suite passes
749 of 753 through the tree and both value navigators, the same 4
failing.

**JavaScript end to end,** loading the large document (2.6 MB) and one
query, median milliseconds of 11 (Node 24):

| Query | `parseJson` + query | `JSON.parse` + host | jsonpath-plus |
|---|---|---|---|
| `$.store.name` | 120 | 15 | 14 |
| `$.products[?(@.price < 20)].sku` | 124 | 17 | 16 |
| `$.orders[?(@.items[?(@.qty > 4)])].id` | 145 | 24 | 33 |
| `$..*` | 222 | 66 | 113 |
| `$.orders[?(length(@.items) > 3)].id` | 151 | 24 | none (no `length`) |

`JSON.parse` alone took 14 ms, and `parseJson` 118 to 138.

## Round four (2026-12-29)

**C#.** `JsonValueNavigator` is connected for C# too
(`src/JsonValueNavigator.cs`), over System.Text.Json's `JsonElement`,
boxed, as `JsonDocument` gives it: `nodesIn(document.RootElement,
navigator)`. Not `JsonNode`, the mutable model: on .NET 6 its
`JsonObject` throws on a repeated name, its values wrap `JsonElement`s
anyway, and one model keeps the navigator small;
`JsonSerializer.SerializeToElement(node)` gives an element of one.
`JsonElement` is in the box, so Rootling gains no dependency. It
differs from trees less than other hosts:

- Numbers come from their text, so their kinds are `parseJson`'s:
  integers without a fraction or exponent that fit in 64 bits, finite
  doubles with either, and number text otherwise (`1e400`,
  `9223372036854775808`), compared exactly. One difference:
  `parseJson` gives -2^63 as number text, for now, and `JsonElement`
  an integer; they compare the same. (Python's `json` gives `1e400` as
  infinity, a double.)
- `JsonElement` keeps repeated names, so the navigator gives each
  name once, at its first place, with its last value, as trees walk.
  Walking an object reads its members into pooled arrays to check;
  `TryGetProperty` already finds a name's last value.
- The document must stay undisposed while results are read: they're
  its elements.
- An index into an array of objects or arrays scans from its start, as
  `JsonDocument` has no table of them, so `[-1]` on the large
  document's 2,000 customers takes 13 µs where a tree takes 1.4.

Tests beside the navigator now run each value navigator on its host's
own values, through a kept connected `jsonValueOf` (`parseJson`
elsewhere), against the tree: repeated names, every kind, and, on
hosts that keep integers exactly, numbers past 2^53 and 64 bits.

**Query speed** (19 queries, medium and large documents, geometric
mean per round, two rounds, .NET 6.0.10): trees took 1.01 and 1.02 of
round three's time, as the engine didn't change. The value navigator
took 1.01 to 1.02 of the tree's on the large document and 1.14 to 1.24
on the medium one: each node is boxed, a number parsed again when
read, a string copied, while the large tree costs more in memory
traffic. Slowest: the union with `[-1]`, 8.8 times, then filters on
the medium document, 1.5; fastest `length()`, 0.5.

**End to end,** loading the large document (2.6 MB) and one query,
median milliseconds of 11:

| Query | `parseJson` + query | `JsonDocument` + host | JsonPath.Net (`JsonNode`) |
|---|---|---|---|
| `$.store.name` | 89 | 15 | 18 |
| `$.products[?(@.price < 20)].sku` | 93 | 18 | 26 |
| `$.orders[?(@.items[?(@.qty > 4)])].id` | 107 | 24 | 53 |
| `$..*` | 192 | 103 | 179 |
| `$.orders[?(length(@.items) > 3)].id` | 100 | 18 | 32 |

`parseJson` alone took 89 ms, and `JsonDocument.Parse` 15 to 21. The
compliance suite passes 749 of 753 through the tree and all three host
navigators, the same 4 failing.

## Round five (2026-12-31)

**Lua.** `JsonValueNavigator` is connected for Lua too
(`src/_connected.lua`), over plain tables as lua-cjson and dkjson give
them, needing neither:

- Null is `cjson.null`, dkjson's `json.null` (each looked up in
  `package.loaded`, so Rootling loads neither), Temper's `temper.null`,
  or a document of `nil`.
- A table is an array if its metatable marks it (dkjson's
  `__jsontype`, which any program may set, or cjson's `array_mt`, as
  `decode_array_with_array_mt(true)` gives), or `cjson.empty_array`,
  or if it has an element 1; otherwise an object. So an unmarked empty
  table is `{}`, as cjson writes it; mark empty arrays to keep them.
  Arrays mustn't have holes, so null elements need a null sentinel.
- Objects' members come sorted by name, in byte order, as tables keep
  no order (Lua 5.4 even varies it from run to run), so results are
  the same on each run, though not in the document's order.
- Numbers: Lua's integers are integers, and floats doubles; on Lua 5.1
  and LuaJIT, whose numbers are all doubles, whole ones up to
  2^53 - 1 are integers, as in JavaScript.

Lua has no JSON parser of its own, so tests and the benchmark's
`rootling-values` build tables from `parseJson`'s trees, with empty
arrays marked. The compliance suite passes 749 of 753 through them on
Lua 5.4, the same 4 failing; all 19 benchmark queries give Rootling's
values, in another order for the two descendant queries.

**Query speed,** the value navigator's time over the tree's, Lua
5.4.6, one quick round (small and medium documents, 19 queries
each): 0.77 geometric mean on both, from 0.54 (descendants, medium) to
1.5 (`length()`, medium, where each array is classified twice).

**Not supported yet: C++, Java, and Rust.** Their JSON libraries
(nlohmann/json, Jackson, serde_json) would be dependencies on every
user, as Temper libraries can't declare optional or test-only host
dependencies yet. There, making a `JsonValueNavigator` panics: "JsonValueNavigator
isn't supported yet in Java: query std/json trees, with nodes or
JsonTreeNavigator" (C++, Rust likewise), through connected code
naming the language.

**Wrong input fails loudly.** A query asks its navigator for the
document's kind first, and `kind` panics, saying why, on what the
navigator can't read: the tree navigator on anything but a `std/json`
tree, and each value navigator on anything but its host's JSON values,
a tree included, where before C#'s and Python's called it null, and
JavaScript's walked a class's object as a plain one. Walks still pass
over nodes they can't read without asking their kind; anything that
reads one panics. The panics are Temper's own, with messages, through a
connected `panicWith`: C#'s `Panic`, Java's `AssertionError`,
JavaScript's `Error`, Python's `BaseException`, a Lua error, a C++
`temper::core::panic`, and a Rust `panic!`.

**Tours.** The C#, JavaScript, and Python tours now read documents with
`JsonDocument`, `JSON.parse`, and `json.loads`, query them through the
value navigator, and print results with the host's own JSON writer, so
every tour still prints the same. A document that isn't JSON now says
only `not JSON`, as each parser describes it in its own words.

## Round six (2026-12-31)

**Lua's tests read lua-cjson's values,** as well as the tables built
from `parseJson`'s trees: `cjsonValuesOf` (connected for Lua, a test
helper) parses each text of the "host values" test with lua-cjson,
each way it marks arrays: with `array_mt`
(`decode_array_with_array_mt(true)`, empty arrays too); plain, with
empty arrays as `cjson.empty_array` and as tables marked with
`empty_array_mt`; and cjson's default, all plain, where the text has no
empty array, which the default reads as `{}`. Nulls are `cjson.null`.
New texts cover nulls and empty arrays and objects, nested and as the
whole document. Each of the navigator's cjson paths fails the test when
broken. They found no bugs.

lua-cjson 2.1.0.10 (LuaRocks' latest) gives every number as a double,
even on Lua 5.4 (newer lua-cjson, as OpenResty ships it, gives Lua 5.4
integers). So on Lua 5.4 too, as on 5.1, LuaJIT, and JavaScript, a
whole float up to 2^53 − 1 in magnitude is an integer: its kind is
`kindInteger`, `integerOf` gives it as an `Int64`, and a copy into a
tree is a `JsonInt64`, so `4` copies as `4`, not `4.0`. Past 2^53 − 1 a
double may not be exact (2^53 + 1 reads as 2^53), so whole ones there,
such as `9007199254740992` or `1e300`, are floats, as fractions are,
and copy as `9007199254740992.0` and `1.0e+300`. `-0` and `-0.0` are
both integer `0`, as these hosts can't tell them apart (a tree keeps
`-0.0` a float). A test, "whole doubles are integers", checks these
kinds and copies for cjson's values and for JavaScript's and Lua 5.1's
own.

**lua-cjson is a test-only dependency,** but Temper libraries can't
declare one yet, so the Lua tests look for it themselves (`require`,
in `src/_connected.lua`): missing, they fail, saying how to install it,
unless `LUA_CJSON_OPTIONAL` is set, when they read no cjson values and
say so on stderr (which `temper test` doesn't show). CI installs
2.1.0.10-1 with Ubuntu's LuaRocks for Lua 5.4 and 5.1, LuaJIT using
5.1's. Locally, either:

    luarocks --lua-version 5.4 install --local lua-cjson 2.1.0.10-1
    eval "$(luarocks --lua-version 5.4 path)"

(likewise 5.1, for LuaJIT too), or build it from its source
(openresty/lua-cjson, tag 2.1.0.10) against each Lua's headers and
point `LUA_CPATH` at the directory:

    cc -O2 -fPIC -shared -I<lua's include dir> lua_cjson.c strbuf.c fpconv.c -o <dir>/cjson.so
    LUA_CPATH='<dir>/?.so;;' temper test -b lua

**Benchmark.** `rootling-values` now loads with lua-cjson
(`array_mt`), so the benchmark needs it, and its load time is cjson's.
The compliance suite gives 749 of 753 through it on Lua 5.4, the same 4
failing, and the benchmark's 19 queries give Rootling's values, in
another order for the two descendant queries, as before.

**The Lua tour stays on `parseJson`:** objects print in the document's
order in every tour, which cjson's tables don't keep, and the tour
would need cjson to run.
