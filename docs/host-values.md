# Querying host values (design note)

Open question 5 in the [plan](plan.md). Not implemented; this note is
for deciding.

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

Make the engine generic over a navigator only once a Python prototype
shows queries within the 1.5x budget; then use `@connected` navigators
for hosts with built-in JSON values (Python, JavaScript, C#'s in-box
`System.Text.Json`), with the tree as the fallback, and ship
host-written adapters as optional files for third-party models
(Jackson, serde_json, nlohmann, Lua libraries). Not for 1.0: the tree
API stays, and the generic engine can come later without breaking it.
Faster `std/json` parsing helps every library and should come first.
