# Benchmarks

Rootling against each language's usual JSONPath libraries, on the same
documents and queries. Each library's values are checked against
Rootling's before anything is timed, and a library is timed only on
the queries it answered correctly. Results, and what they mean, are in
[docs/benchmarks.md](../docs/benchmarks.md).

| Language | Rootling against | Project |
|---|---|---|
| C++ | (none usual; Rootling alone) | `cpp/`, CMake |
| C# | JsonPath.Net; also rootling-values, Rootling over `JsonDocument` values | `csharp/`, `packages.lock.json` |
| Java | Jayway JsonPath | `java/`, Gradle, `gradle.lockfile` |
| JavaScript | jsonpath-plus; also rootling-values, Rootling over `JSON.parse` values | `js/`, `package-lock.json` |
| Lua | (none usual; Rootling alone); also rootling-values, Rootling over lua-cjson's tables (arrays marked with `array_mt`), which it needs | `lua/`, lua-cjson as in [host values](../docs/host-values.md) |
| Python | python-jsonpath, jsonpath-ng; also rootling-values, Rootling over `json.loads` values | `py/`, the repo's top-level `pyproject.toml` and `uv.lock` |
| Rust | serde_json_path, jsonpath-rust | `rust/`, `Cargo.lock` |

## Running

Build the libraries, then run all languages or some:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run scripts/bench.py [LANGUAGE ...]

Set `TEMPER` to the compiler you built with, so the results name its
version (`temper` on the path otherwise).

It builds each project, writes the documents to `build/inputs/`,
checks every library's values, runs the compliance suite, runs three
rounds of timing (`--rounds`), measures peak memory, and writes
`results/<date>.json` and a summary table, `results/<date>.md`. A run
of some languages replaces just those in the day's file. Other options:

- `--quick`: the small and medium documents, one short round, to check
  everything works.
- `--check-only`: check values and run the suite, but don't time.
- `--add-rounds`: add this run's rounds to the day's file instead of
  replacing them, keeping its suite and memory results when skipped,
  so a long run can be split: run `--rounds 1` for each language, then
  `--rounds 1 --add-rounds --no-build --no-cts --no-memory` twice.
- `--no-cts`, `--no-memory`, `--no-build`: skip those steps.
- `--lock FILE`: hold an exclusive `flock` on `FILE` while building and
  timing, so other heavy jobs sharing that lock wait.
- `--summary results/<date>.json`: print a summary again.

One round of every language takes about 25 minutes, Python the longest
at about 5. Close what you can; timing is noisy on a busy machine.

## What it measures

Documents: a shop's customers, products, and orders (names, emails,
addresses, prices, nested item lists, some nulls and missing members),
generated deterministically by `scripts/bench.py` at three sizes:
`shop-small` (16 KB), `shop-medium` (263 KB), and `shop-large`
(2.6 MB).

Queries, in `QUERIES` there, each named for what it exercises: a name
path, an index, a wildcard, a slice, a union with a negative index,
descendants (`$..sku`, `$..*`), filters comparing, combining with `&&`
and `||`, testing existence, comparing with the root (`$`), nesting a
filter, and under descendants, and the RFC's five functions
(`length`, `count`, `match`, `search`, `value`). Filters are written
`[?(...)]`, parenthesized as RFC 9535 allows, since that's the older
form most libraries know.

Tasks:

- **query:** run a query compiled beforehand on a document loaded
  beforehand, and count the values it selects;
- **compile:** compile a query (jsonpath-plus has no compiled query: it
  caches each path by its text, so it has no compile times, and its
  query times include finding the cached path);
- **load:** parse a document's JSON text into what the library queries:
  std/json's tree for Rootling, and the language's usual JSON for the
  others (Python's `json`, serde_json, json-smart, System.Text.Json's
  `JsonNode`, `JSON.parse`). This is JSON parsing, not JSONPath, and
  isn't in the comparisons.

Libraries run in their RFC 9535 modes where they have one
(python-jsonpath's `strict=True`); jsonpath-ng with its extended
parser, which has filters; Jayway with `ALWAYS_RETURN_LIST` and
`SUPPRESS_EXCEPTIONS`, so a missing path gives an empty list, as the
RFC has it; jsonpath-rust with a context caching the patterns of
`match` and `search` (`with_regex_cache`), as its documentation
suggests for running queries many times; the rest with their
defaults. Rootling compiles patterns with the query.

## How

**Checking.** Each `<language>/` worker's `check PLAN` runs each query
once with each library on each document and prints its values as JSON.
The runner compares them with Rootling's values in the same language,
with keys sorted and 1 and 1.0 equal: `ok` if equal and in the same
order, `order` if equal in another order (the RFC leaves the order of
an object's members open, and serde_json keeps members sorted), `wrong`
otherwise, and `✗` if the library refused the query or failed. Only
`ok` and `order` are timed. It also compares Rootling's values across
languages.

**Compliance.** `cts LIBRARY FILE SKIP` runs the [JSONPath Compliance
Test Suite](https://github.com/jsonpath-standard/jsonpath-compliance-test-suite)
(vendored in `tests/cts/`) with a library: for each case, its selector
and document from `build/cts.txt`, printing the values or the error. A
case passes if an invalid selector fails, or a valid one gives the
expected values, in an order the suite allows.

**Timing.** `time PLAN` takes a plan (a header line `warmup_ms sample_ms
samples budget_ms`, then one `library<TAB>task<TAB>query name<TAB>query
<TAB>file` line per job) and prints one line per job: ops per sample,
a checksum (the number of values), and each sample's seconds per op.
For each job it warms up for `warmup_ms` (at least two ops; a second
for the JIT compilers of the JVM, .NET, and Node.js), picks enough ops
for a sample of about `sample_ms`, and times up to `samples` samples
within `budget_ms` (at least three). It collects garbage before each
sample where the runtime allows.

`mem LIBRARY TASK FILE QUERY` loads the file once (`load`), or loads it
and runs the query once (`query`), for peak resident memory (the runner
reads it from `wait4`), against `none read`, which only reads the file.

Jobs for the same task, query, and document run back to back, library
by library, and every round runs every language again, so slow moments
spread over all libraries. The summary gives medians over all samples
of all rounds, with the fastest and slowest sample. Ratios are per
round: for a query, Rootling's median over the other library's; over
many queries, the geometric mean of those. The summary gives the
median round's, with the lowest and highest. A worker that dies or
hangs on a job has it recorded with its error, and a new worker goes on
with the rest.
