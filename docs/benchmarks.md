# Benchmarks

Rootling against each language's usual JSONPath libraries, on the same
documents and queries. Each library's values are checked first, and a
library is timed only on the queries it answered correctly. How to run
them, and exactly what each task times, is in
[bench/README.md](../bench/README.md). Every number below is from
[bench/results/2026-12-22.md](../bench/results/2026-12-22.md), which
has the full tables per language (each query on each document, with
ranges, compile and load times, errors, suite failures, and peak
memory), and its `.json` has every sample.

## Results (2026-12-22)

On an Intel i7-1165G7 (4 cores, 8 threads) with 7.6 GiB, in a dev
container on WSL2, shared with other agents' builds; three rounds of
every language, run one after another, a language at a time. Rootling
at commit 0918a59, built by Temper at d2ec0e03f (CI's pin).

The documents are a shop's customers, products, and orders, generated
the same way every time, at 16 KB, 263 KB, and 2.6 MB. There are 19
queries: names, an index, a wildcard, a slice, a union, descendants,
filters of several kinds, and the RFC's five functions (see
bench/README.md).

### Correctness first

Each query's values on each document are compared with Rootling's.
Rootling gives the same values in all seven languages. **Right** counts
the queries a library got right on every document. **Suite** is the
[JSONPath Compliance Test
Suite](https://github.com/jsonpath-standard/jsonpath-compliance-test-suite)'s
753 cases, run the same way for every library.

| Language | Library | Right | Suite | What it got wrong here |
|---|---|---|---|---|
| all seven | Rootling | 19 of 19 | 749 | |
| C# | JsonPath.Net 3.2.1 | 19 of 19 | 753 | |
| Java | Jayway JsonPath 3.0.0 | 12 of 19 | 361 | none of the five functions; ignores a slice's step; a nested filter selecting nothing still counts as a match |
| JavaScript | jsonpath-plus 11.3.0 | 11 of 19 | 136 | none of the five functions; no `$` in filters; drops a negative index in a union; a member that's `null` counts as missing |
| Python | python-jsonpath 2.4.1 | 19 of 19 | 739 | |
| Python | jsonpath-ng 1.18.0 | 14 of 19 | 390 | none of the five functions |
| Rust | serde_json_path 0.7.2 | 19 of 19 | 745 | |
| Rust | jsonpath-rust 1.0.13 | 18 of 19 | 735 | `count()` of nothing never equals 0 |

In short, four of the seven libraries are fully or nearly compliant:
JsonPath.Net passes every case, and serde_json_path, python-jsonpath,
and jsonpath-rust miss 8 to 18. The other three, Jayway, jsonpath-plus,
and jsonpath-ng, follow JSONPath as it was before RFC 9535: none has the
RFC's five functions, and they pass 136 to 390 of the cases.

Each departure was checked against RFC 9535 on a small document. A
query a library got wrong, or refused, isn't timed for it. Rootling's
4 failing suite cases need Unicode categories (`\p{Lu}`), which it
doesn't have yet. JsonPath.Net passes all 753, those 4 included.
python-jsonpath runs in its RFC mode (`strict=True`), and jsonpath-ng
with its extended parser, which has filters. The filters here are
written `[?(...)]`, with parentheses RFC 9535 allows, since that's the
older form most libraries know. Without the parentheses, Jayway refuses
filters, and jsonpath-plus silently selects nothing.

### Speed

This table gives Rootling's time over each library's, running a query
compiled beforehand on a document loaded beforehand. Under 1 means
Rootling is faster. Each round gives the geometric mean, over the
queries both got right, of the ratios of medians. The table shows the
median round, with the lowest and highest round in brackets.

| Language | Against | Queries | small | medium | large | compile |
|---|---|---|---|---|---|---|
| C# | JsonPath.Net | 19 | 0.25 (0.25 to 0.26) | 0.26 (0.26 to 0.27) | 0.34 (0.32 to 0.36) | 2.9 (2.9 to 3) |
| Java | Jayway | 12 | 0.34 (0.33 to 0.36) | 0.39 (0.37 to 0.41) | 0.46 (0.44 to 0.51) | 1.1 (1 to 1.1) |
| JavaScript | jsonpath-plus | 11 | 0.67 (0.66 to 0.68) | 0.62 (0.62 to 0.63) | 0.69 (0.62 to 0.7) | |
| Python | python-jsonpath | 19 | 0.39 (0.37 to 0.39) | 0.39 (0.38 to 0.4) | 0.43 (0.42 to 0.47) | 0.64 (0.63 to 0.65) |
| Python | jsonpath-ng | 14 | 0.73 (0.68 to 0.76) | 0.74 (0.72 to 0.75) | 0.76 (0.75 to 0.85) | 0.063 (0.062 to 0.064) |
| Rust | serde_json_path | 19 | 8 (7.5 to 8) | 7.7 (7.6 to 8.1) | 7.4 (7.1 to 7.4) | 2.1 (1.9 to 2.1) |
| Rust | jsonpath-rust | 18 | 2.7 (2.7 to 2.8) | 2.8 (2.7 to 2.8) | 2.8 (2.8 to 2.8) | 0.65 (0.63 to 0.66) |

What it means:

- **In C#, Java, JavaScript, and Python, Rootling runs queries faster
  than every library compared,** over all of each one's correct
  queries: about 3 to 4 times as fast as JsonPath.Net, the one fully
  compliant C# library, 2 to 3 times as fast as Jayway and
  python-jsonpath, and about 1.5 times as fast as jsonpath-plus and
  jsonpath-ng. Query by query, Rootling is faster on every one against
  JsonPath.Net (1.5 to 9 times), Jayway (1.2 to 9 times), and
  python-jsonpath (1.4 to 5 times). Filters gain the most, up to 9
  times. Descendants gain the
  least, since they mostly walk the tree: jsonpath-plus is faster on
  them, by up to 1.5 times, and jsonpath-ng is about even on `$..*`
  and the simplest queries.
- **In Rust, Rootling is slower:** about 7.5 times serde_json_path's
  time and 2.8 times jsonpath-rust's, and as much as 30 times
  serde_json_path's on filters under descendants. Temper's Rust
  translation shares values through `Arc`, and a class with `var`
  fields takes a lock on each read. Hand-written Rust on
  `serde_json::Value` borrows instead. This is the clearest place to
  speed up, in Temper's Rust backend more than in Rootling. One
  exception: `match` and `search` are about 10 times as fast in
  Rootling as in serde_json_path, which compiles the pattern again for
  every node. Rootling compiles patterns with the query, and
  jsonpath-rust is run with its pattern cache.
- **Compiling** costs Rootling a few hundred nanoseconds to tens of
  microseconds a query (130 ns to 3.3 µs in Java, 4 µs to 125 µs in
  Python). That is more than JsonPath.Net (2.9 times) and
  serde_json_path (2 times), about the same as Jayway, and less than
  the rest. jsonpath-ng's compile takes about 0.5 ms a query, so
  Rootling's is 16 times as fast. Rootling checks types when it
  compiles, so a query never fails while it runs. Compile once and
  run many times: one compile of a filter costs less than one run of
  it on the medium document.
- **C++ and Lua** have no usual library to compare with (C++'s
  JSONPath libraries are niche, and Lua's one rock is a Goessner
  dialect on LPeg). Rootling's own times on the large document:
  `$.store.name` 0.9 µs in C++ and 16 µs in Lua; the price filter
  2.5 ms and 30 ms; `$..*` (186,307 values) 127 ms and 1.7 s.

Rootling's time on the large document (2.6 MB) per language, medians
of all rounds:

| Query | C++ | C# | Java | JavaScript | Lua | Python | Rust |
|---|---|---|---|---|---|---|---|
| `$.store.name` | 903 ns | 579 ns | 248 ns | 708 ns | 15.9 µs | 4.93 µs | 1.28 µs |
| `$.products[?(@.price < 20)].sku` | 2.49 ms | 915 µs | 256 µs | 1.9 ms | 30.4 ms | 11.5 ms | 6.99 ms |
| `$.orders[?(@.items[?(@.qty > 4)])].id` | 18.2 ms | 9.61 ms | 3.94 ms | 9.99 ms | 163 ms | 63 ms | 34.5 ms |
| `$..sku` | 75.6 ms | 30.7 ms | 11.1 ms | 42.8 ms | 1.2 s | 417 ms | 96.1 ms |
| `$..*` | 127 ms | 67.6 ms | 25.2 ms | 74.2 ms | 1.66 s | 937 ms | 180 ms |

C++ trails C#, Java, and JavaScript here: its translation keeps every
value in a `shared_ptr`, and the reference counting costs it on every
step. Java's JIT does best.

### Loading documents

Rootling queries `std/json` trees, so a document must be parsed by
`std/json`'s `parseJson`. That parser is Temper's, in Temper, and it's
slower than each language's own. On the large document: 97 ms in Java
(46 ms for json-smart), 113 ms in C# (23 ms for System.Text.Json), 140
ms in JavaScript (15 ms for `JSON.parse`), 251 ms in Rust (28 ms for
serde_json), 2.3 s in Python (30 ms for `json`, which is C), 222 ms in
C++, and 3.2 s in Lua. Loading isn't in the comparisons above, but in
Python a program that loads a document to run one query spends most of
its time loading. Faster `std/json` parsing would close this, as
does, in C#, JavaScript, Lua, and Python, querying the host's own values through
`JsonValueNavigator` ([host values](host-values.md)).

### Memory

Peak resident memory loading the large document (2.6 MB), and loading
it and running `$..*`, above a worker that only reads the file:

| Language | Rootling, load | and query | Others, load | and query |
|---|---|---|---|---|
| C++ | 53 MiB | 87 MiB | | |
| C# | 111 MiB | 142 MiB | JsonPath.Net: 18 MiB | 250 MiB |
| Java | 81 MiB | 121 MiB | Jayway: 57 MiB | 100 MiB |
| JavaScript | 78 MiB | 126 MiB | jsonpath-plus: 4 MiB | 141 MiB |
| Lua | 67 MiB | 160 MiB | | |
| Python | 35 MiB | 51 MiB | python-jsonpath: 10 MiB, jsonpath-ng: 10 MiB | 13 MiB, 62 MiB |
| Rust | 50 MiB | 68 MiB | serde_json_path: 25 MiB, jsonpath-rust: 25 MiB | 29 MiB, 44 MiB |

`std/json` trees take 2 to 6 times the memory of each language's usual
JSON values. Running a query adds about the same or less than it does
for the others, because Rootling's nodes are small and build their
paths only when asked. These are single runs, and the garbage-collected
runtimes' peaks depend on when they collect.

### Caveats

- The machine was shared with other agents' builds throughout, so
  absolute times are noisy. Ratios are taken within each round, with
  jobs for the same query back to back, which keeps them steadier:
  rounds agree within about 15%.
- One kind of document, a shop. Deeper or wider documents, or very
  long strings, could shift the ratios.
- Each library is used as its documentation shows, with its default
  JSON, which differs between them. Rootling's times include building
  the result list of values, and so do the others', except where a
  library offers a count (JsonPath.Net, serde_json_path, jsonpath-ng),
  which is what's timed for them.
- Rust's three rounds were run again after the others, once
  jsonpath-rust's pattern cache was turned on (without it, Rootling's
  ratio to it was 2.0).
- jsonpath-plus has no compiled query. It parses a path on first use
  and caches it by its text, so its query times include only finding
  the cached path.
