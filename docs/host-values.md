# Querying host values (design note)

Open question 5 in the [plan](plan.md). Prototyped on 2026-12-29 in
two rounds. The first ran trees through the navigator over the 1.5x
budget on JavaScript; the second, with cheaper steps, came within it
on every backend measured and is merged: queries walk documents
through a `JsonNavigator` (`src/navigator.temper.md`), and Python's
own values through an experimental connected one.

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
  public stringOf(node: AnyValue): String;  // also int64Of, float64Of, numberTextOf
  public toTree(node: AnyValue): JsonSyntaxTree;
}
```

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
  `JsonElement` keeps all, so its adapter must give only the last, as
  Rootling does (open question 6).
- **Numbers:** JS has only doubles, so 2^53 + 1 is lost when parsed, not
  queried; Python ints and Jackson's `BigDecimal` exceed 64 bits and go
  as decimal text; serde's `arbitrary_precision` likewise.
- **Order:** results follow the host's member order, which RFC 9535
  leaves open: JS puts integer-like keys first, serde without
  `preserve_order` sorts keys, and Lua tables have no order. "Same
  nodes in the same order everywhere" would hold only for trees.
- **NaN and infinities:** Python's `json` accepts them by default; they
  compare as Rootling compares doubles (open question 7).
- **Lua:** an empty table is an object or an array only by the library's
  metatable or sentinel, so the adapter is per Lua JSON library.
- **Mutation:** the host value must not change while a query runs.

## Recommendation

Done: the engine is generic over a navigator, as round two kept trees
within the budget. Next, `@connected` navigators for other hosts with
built-in JSON values (JavaScript, C#'s in-box `System.Text.Json`),
with the tree as the fallback, and host-written adapters as optional
files for third-party models (Jackson, serde_json, nlohmann, Lua
libraries). The tree API stays as it was. Python's navigator stays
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
spare that. Functions still take trees, so `length()` on a host value
copies it. Faster `std/json` parsing would still help every host.
