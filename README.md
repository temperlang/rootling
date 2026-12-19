# Rootling

JSONPath, exactly as [RFC 9535](https://www.rfc-editor.org/rfc/rfc9535)
says, the same in every language. The same query gives the same nodes,
in the same order, with the same paths, in C++, C#, Java, JavaScript,
Lua, Python, and Rust, checked on each by the official [JSONPath
Compliance Test
Suite](https://github.com/jsonpath-standard/jsonpath-compliance-test-suite).
Filters are parsed and checked, never evaluated as code.

**Status: early.** The whole RFC grammar, every selector, filters,
all five functions, and normalized paths work, passing 749 of the
suite's 753 cases on every backend. `match` and `search` take
I-Regexps (RFC 9485), but not yet Unicode categories like `\p{Lu}`,
which give false; the suite's 4 cases that need them are skipped. See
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

JsonPath.check("$.store.book[?length(@.*) > 1]");
// length() needs a value here, so a singular query at 21

// match() matches a whole string, and search() any part of it.
let moby = JsonPath.compile("$.store.book[?search(@.title, '[Dd]ick')].price") orelse panic();
moby.values(document);   // [JsonFloat64(8.99)]
```

Queries that aren't valid RFC 9535 fail when they compile, with a
message and an offset, so running a compiled query never fails.

Every language calls it the same way: `JsonPath.compile(query)` and
`JsonPath.check(query)`, as `JsonPath.Compile` in C# and
`JsonPath::compile` in C++ and Rust.

A [tour](demos/README.md), `jpath`, a small `jq`-like command, uses
Rootling from each language, with identical output.

## Development

Written with Claude Code and Opus 5.5.

Run tests with [Temper](https://temperlang.dev/), on the interpreter
while working:

    temper test -b interp

Or on every backend:

    temper test -b cpp -b csharp -b java -b js -b lua -b py -b rust

Source files in `src/` are literate Markdown: `query.temper.md` has
the API and normalized paths, `parse.temper.md` the parser and type
checks, `select.temper.md` segments and selectors, `filter.temper.md`
filter expressions, `compare.temper.md` comparisons, and
`functions.temper.md` the functions. `query-tests.temper.md` has
Rootling's own tests. `regex/` holds the Temper regex parser's
I-Regexp dialect, copied, which `match` and `search` use; see
[its README](src/regex/README.md), and check the copy against its
source with:

    uv run scripts/check_regex_copy.py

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

CI ([test.yml](.github/workflows/test.yml)) runs the tests and the
tours on every backend, with Temper's compiler at a pinned commit, and
builds the site, publishing it to GitHub Pages from main.

## License

Apache-2.0 OR MIT, at your option; see [COPYRIGHT](COPYRIGHT).
