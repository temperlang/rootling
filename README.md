# Rootling

JSONPath, exactly as [RFC 9535](https://www.rfc-editor.org/rfc/rfc9535)
says, the same in every language. The same query gives the same nodes,
in the same order, with the same paths, in C++, C#, Java, JavaScript,
Lua, Python, and Rust, checked on each by the official [JSONPath
Compliance Test
Suite](https://github.com/jsonpath-standard/jsonpath-compliance-test-suite).
Filters are parsed and checked, never evaluated as code.

**Status: early.** The whole RFC grammar, every selector, filters,
all five functions, function extensions of a program's own, normalized
paths, and JSON Pointer (RFC 6901) work, passing 749 of the
suite's 753 cases on every backend. `match` and `search` take
I-Regexps (RFC 9485), but not yet Unicode categories like `\p{Lu}`: a
query with one in its pattern doesn't compile, saying so, and the
suite's 4 cases that need them are skipped. See
[docs/plan.md](docs/plan.md).
Rootling stays beta until Temper's translations reach 1.0, and the API
may change.

## Example

In Temper:

```temper
let { parseJson } = import("std/json");

let document = parseJson("""
  "{"store": {"book": [{"title": "Moby Dick", "price": 8.99},
  "                    {"title": "Ulysses", "price": 21}]}}
) orelse panic();

// Compile once; a bad query throws a JsonPathError, saying why and where.
let cheap = JsonPath.compile("$.store.book[?@.price < 10].title") orelse panic();
for (let node of cheap.nodes(document)) {
  node.value;             // JsonString("Moby Dick")
  node.path.toString();   // "$['store']['book'][0]['title']"
}

// Compiling is also how to check a query, as one a user typed.
let problem = do {
  JsonPath.compile("$.store.book[?length(@.*) > 1]");
  ""
} catch (e) { e.toString() };
// "length() needs a value here, so a singular query at 21"

// match() matches a whole string, and search() any part of it.
let moby = JsonPath.compile("$.store.book[?search(@.title, '[Dd]ick')].price") orelse panic();
moby.values(document);   // [JsonFloat64(8.99)]
```

A program can add its own functions, as RFC 9535 §2.4 allows, each
with declared types that queries are checked against when they
compile:

```temper
class FirstFunction extends JsonPathFunction {
  public get name(): String { "first" }
  public get parameters(): List<FunctionType> { [FunctionType.nodes] }
  public get result(): FunctionType { FunctionType.value }
  public call(arguments: List<FunctionArg>): FunctionArg {
    let nodes = (arguments[0] as NodesArg orelse panic()).nodes;
    if (nodes.isEmpty) { ValueArg.ofTree(null) } else { new ValueArg(nodes[0].hostValue, nodes[0].navigator) }
  }
}

let extensions = new JsonPathExtensions([new FirstFunction()]) orelse panic();
JsonPath.compile("$[?first(@.*) == 'x']", extensions);  // fine
JsonPath.compile("$[?first(1) == 'x']", extensions);    // throws: first() needs nodes here
```

A value argument is a node as its document's navigator has it, its
`hostValue`, read through `navigator` (`kind`, `stringOf`, and so on)
without copying, or Nothing (`isNothing`); `value` copies it into a
`std/json` tree, and `ValueArg.ofTree` makes one of a tree.

Every result node's path converts to a JSON Pointer, which parses,
formats (also as a URI fragment), and resolves:

```temper
node.path.toPointer().toString();   // "/store/book/0/title"
let price = JsonPointer.parse("/store/book/1/price") orelse panic();
price.resolve(document);            // JsonInt32(21)
price.toFragment();                 // "#/store/book/1/price"
```

Queries that aren't valid RFC 9535 fail when they compile, with a
message and an offset, so running a compiled query never fails, and a
query checked is already compiled. That holds as long as function
extensions and navigators don't throw: one that does throws out of
`nodes`.

Every language calls it the same way: `JsonPath.compile(query)`, as
`JsonPath.Compile` in C# and `JsonPath::compile` in C++ and Rust, which
throws a `JsonPathError` (`JsonPathException` in C# and Java) or, in
C++ and Rust, gives it as the error of its result. Extensions are an
optional second argument (`null` for none in C# and Rust). Error types
and offsets are stable; message text isn't. Offsets count code points,
so in C#, Java, and JavaScript, whose strings count UTF-16 units, they
aren't string indices past an astral character such as an emoji.

Queries walk documents through a `JsonNavigator`, of which `std/json`
trees are one (`JsonTreeNavigator`), so `nodesIn(document, navigator)`
and `valuesIn` query a program's own JSON model in place. A navigator
reports each node's kind as one of the `kind…` constants, plain `Int`s
whose names and values are stable, and reads numbers as 64-bit
(`integerOf`, `floatOf`). In C#, JavaScript, Lua, and Python,
`JsonValueNavigator` walks what `JsonDocument`, `JSON.parse`,
lua-cjson or dkjson, or `json.loads` gives, with no `parseJson` first,
which on big documents is most of a query's time. It's experimental;
see [host values](docs/host-values.md) for how host values differ from
trees (JavaScript's numbers are all doubles, for one, so whole ones
up to 2^53 − 1 read as integers, `Int64`s in a copy). It isn't
supported yet in C++, Java, and Rust, whose JSON libraries aren't in
the box: making one panics, saying so, so query trees there, with
`nodes` or `JsonTreeNavigator`. A navigator given what it can't read,
such as a tree for the value navigator, panics, saying why.

A [tour](demos/README.md), `jpath`, a small `jq`-like command, uses
Rootling from each language, with identical output: in C#,
JavaScript, and Python on the language's own parsed JSON.

## Development

Written with Claude Code and Opus 5.5.

Clone with the regex parser, a submodule (`git submodule update
--init` adds it to a clone made without):

    git clone --recurse-submodules https://github.com/temperlang/rootling

Run tests with [Temper](https://temperlang.dev/), on the interpreter
while working:

    temper test -b interp --library rootling

Or on every backend:

    temper test -b cpp -b csharp -b java -b js -b lua -b py -b rust --library rootling

`--library rootling` leaves out the regex parser's own tests. Lua's
tests also need [lua-cjson](https://github.com/openresty/lua-cjson),
for testing only (`luarocks install lua-cjson 2.1.0.10-1`; see [host
values](docs/host-values.md#round-six-2026-12-31)), or
`LUA_CJSON_OPTIONAL=1` to test without it.

Source files in `src/` are literate Markdown: `query.temper.md` has
the API and normalized paths, `parse.temper.md` the parser and type
checks, `select.temper.md` segments and selectors,
`navigator.temper.md` how they read documents, `filter.temper.md`
filter expressions, `compare.temper.md` comparisons, and
`functions.temper.md` the functions. Each ends with tests of its own
code, if any, using helpers from `query.temper.md`.

`match` and `search` parse their patterns with the I-Regexp dialect of
the [Temper regex parser](https://github.com/temperlang/temper-regex-parser),
a git submodule in `deps/temper-regex-parser`, pinned to a commit of
its `dialects` branch. It's a library of its own in the same build, so
`temper build` generates it beside Rootling, and every generated
Rootling package depends on its `temper-regex-parser` package. Rootling
won't be published until the parser is, at a release with the I-Regexp
dialect. To move the pin, fix or change the parser upstream first, then
check out the new commit and commit `deps/temper-regex-parser`:

    git -C deps/temper-regex-parser fetch
    git -C deps/temper-regex-parser checkout <commit>

The suite is vendored in `tests/cts/` (see NOTICE), and
`scripts/cts_tests.py` generates `src/cts-tests.temper.md` from it,
with the cases skipped for features not done yet:

    uv run scripts/cts_tests.py

Run the tours, after `temper build` for their languages, and compare
their output (see [demos](demos/README.md)):

    uv run demos/run.py [LANGUAGE ...]

The [site](https://temperlang.github.io/rootling/), with a playground
running the JavaScript library, is built from the tours and their
examples, checking the playground against the tours' output (see
`site/build.py`):

    npm ci --prefix site
    temper build -b js
    uv run site/build.py
    python3 -m http.server --bind 127.0.0.1 -d site/build

[Benchmarks](docs/benchmarks.md) compare Rootling with each
language's usual JSONPath libraries, checking their answers first (see
[bench](bench/README.md)):

    uv run scripts/bench.py [LANGUAGE ...]

CI ([test.yml](.github/workflows/test.yml)) runs the tests and the
tours on every backend, Lua on 5.4, 5.1, and LuaJIT, with Temper's
compiler at a pinned commit, and builds the site, publishing it to
GitHub Pages from main.

## License

Apache-2.0 OR MIT, at your option; see [COPYRIGHT](COPYRIGHT).
