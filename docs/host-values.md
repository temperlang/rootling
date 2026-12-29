# Querying host values (design note)

Open question 5 in the [plan](plan.md). Prototyped and measured on
2026-12-29 (see [the prototype](#the-prototype-2026-12-29)), but not
merged: on JavaScript, trees through the navigator ran over the 1.5x
budget. This note is for deciding.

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

The query engine would walk documents through an interface, with the
`std/json` tree as one implementation, so there is still one engine:

```temper
export interface JsonNavigator<N> {
  public kind(node: N): Int;                       // object, array, string, int, float, decimal text, true, false, null
  public member(node: N, name: String): JsonFound<N>;  // found or not, never null for "missing"
  public forEachMember(node: N, visit: fn (String, N): Void): Void;  // in the host's order
  public element(node: N, index: Int): N;
  public length(node: N): Int;                     // elements or members
  public string(node: N): String;
  public int64(node: N): Int64;                    // also float64(node), decimalText(node)
}
```

`JsonPath` would gain `nodesIn(document, navigator)`, giving nodes whose
`value` is the host's own value, so results need no conversion back.
Absence can't be `null`: Python's `None`, Lua's `cjson.null`, and
serde's `Value::Null` are JSON null, so lookups say found or not.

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
  field read on a known class. Expect queries somewhat slower than on
  trees (to measure: a 1.5x budget), against loads 2 to 77 times
  faster. Exact number comparison still needs the int, float, or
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

Make the engine generic over a navigator only once a prototype shows
queries on trees within the 1.5x budget on every backend (the first
didn't, on JavaScript; see below); then use `@connected` navigators
for hosts with built-in JSON values (Python, JavaScript, C#'s in-box
`System.Text.Json`), with the tree as the fallback, and ship
host-written adapters as optional files for third-party models
(Jackson, serde_json, nlohmann, Lua libraries). Not for 1.0: the tree
API stays, and the generic engine can come later without breaking it.
Faster `std/json` parsing helps every library and should come first.

## The prototype (2026-12-29)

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

**What next.** The payoff is large where the host parses JSON in
native code, as Python's does; the cost falls on trees everywhere else.
To keep one engine, trees through the navigator need to cost less on
JavaScript (and Python): fewer type checks per step, for one, such as
asking only for a node's container kind while walking. Faster
`std/json` parsing would shrink the gap for every host without any of
this.
