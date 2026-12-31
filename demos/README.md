# Demos

## Tour

`tour/` has the same small program in each supported language: `jpath`,
a `jq`-like command that queries JSON with JSONPath. It reads a JSON
document from standard input, or from the file `-f` names, and runs
each query given, printing every node it selects with its normalized
path, or only the values (`--values`), or only the first node
(`--first`). It compiles every query before reading the document, and
prints mistakes in queries to standard error, with where they are, and
exits with status 2. `tour/store.json` is a small document to try it
on.

`run.py` runs each one with the command lines in its `CASES` and
compares the transcript with `tour/expected.txt`, so the tours double
as a cross-language test of selecting, paths, and errors.

Beside each tour, `examples` (`examples.py`, `examples.cpp`, and so on;
C#'s is the project in `csharp/examples/`, Rust's
`src/site_examples.rs`) holds the site's section examples, each
between `snippet:` comments, built with the tour. `run.py` runs it too
and compares what it prints with `tour/examples.txt`. The site
(`site/`) shows these snippets, and the tours' `compile` and `run`
ones, in every language.

First build the libraries from the repo's top, with
[Temper](https://temperlang.dev/):

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust

Each tour uses the generated libraries in `temper.out/` by relative
path: Rootling and the regex parser it depends on, beside Temper's
runtime and std. The C#, JavaScript, and Python tours read documents
with the language's own parser (`JsonDocument`, `JSON.parse`,
`json.loads`) and query those values in place, through
`JsonValueNavigator`, printing them with its own JSON writer. The
others read `std/json` trees, with `parseJson`: Lua has no JSON parser
of its own, and C++, Java, and Rust have no value navigator yet. Build
and run one from its directory:

| Language | In `tour/…` | Commands |
|---|---|---|
| C++ | `cpp` | `cmake -B build && cmake --build build --target tour && ./build/tour '$..author' < ../store.json` |
| C# | `csharp` | `dotnet run -- '$..author' < ../store.json` |
| Java | `java` | `./gradlew installDist && build/install/tour/bin/tour '$..author' < ../store.json` |
| JavaScript | `js` | `npm ci && node --preserve-symlinks tour.js '$..author' < ../store.json` |
| Lua | `lua` | `lua -l paths tour.lua '$..author' < ../store.json` |
| Python | `py` | `uv run tour.py '$..author' < ../store.json` |
| Rust | `rust` | `cargo run -- '$..author' < ../store.json` |

Or run them all and compare each with `expected.txt`:

    uv run demos/run.py [LANGUAGE ...]

CI does the same for each backend, after its tests.

C++ builds Rootling, and the std it uses, with the CMake project Temper
generates; std's net needs libcurl's headers. Java's Gradle build
compiles the generated sources along with the tour, so the generated
Maven projects needn't be installed first. JavaScript's
`--preserve-symlinks` lets the generated packages, which `npm ci` links
into the tour's `node_modules`, find each other there. Python's and
JavaScript's tours name Temper's runtime, std, and the regex parser as
dependencies too, so they come from `temper.out/`, not from releases
elsewhere.
