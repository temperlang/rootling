# Plan

A JSONPath library for every language Temper supports, following
[RFC 9535](https://www.rfc-editor.org/rfc/rfc9535) exactly, built like
Hrefine and Argmas: one Temper source, tests from an outside authority
(the [JSONPath Compliance Test
Suite](https://github.com/jsonpath-standard/jsonpath-compliance-test-suite)),
a tour in each language, and a site that makes the point.

## Why

JSONPath had only Goessner's 2007 article for 17 years, so every
library grew its own dialect, and most of what people install still
predates the RFC (February 2024). Some examples, as of 2026-12-18:

- **JavaScript:** `jsonpath-plus` (20M weekly downloads) passes about a
  fifth of the suite, and evaluated filters as script: two critical
  code-injection CVEs (CVE-2024-21534, CVE-2025-1302).
- **Java:** Jayway JsonPath, the de facto standard, is a Goessner port;
  we found no Java library claiming RFC 9535 conformance.
- **Lua:** one rock, Goessner's syntax, built on LPeg (C).
- **Python, C#, Rust:** compliant libraries exist, beside popular ones
  that aren't, or that turn on extensions by default.

The pitch: **RFC 9535, all of it, checked by the official suite,
identical in seven languages, with no eval anywhere.** The same query
gives the same nodes, in the same order, with the same paths, in
every language.

## Scope for 1.0

1. **The whole RFC:** root and current node, child and descendant
   segments, name, wildcard, index, slice, and filter selectors, and
   filters with `||`, `&&`, `!`, comparisons, existence tests, and
   function calls.
2. **Errors when compiling, never when running.** Any query that isn't
   well-formed and well-typed fails to compile, with a message and an
   offset in code points; evaluation never fails.
3. **Normalized paths** for every result node, as RFC 9535 §2.7
   writes them.
4. **The five functions,** `length`, `count`, `match`, `search`, and
   `value`, and a program's own functions with declared types, checked
   when a query compiles.
5. **JSON Pointer** (RFC 6901): parse, format, and resolve, as text
   and as URI fragments, and convert from normalized paths.

Out of 1.0: JSON Patch, query plus update, non-RFC extensions
(arithmetic, `in`, script filters, parent selectors), and streaming.

## Phases

1. **Core:** the parser (the RFC's whole grammar, well-typedness, error
   offsets), evaluation of every selector, normalized paths, and
   `length`, `count`, and `value`; the suite on every backend, but for
   the cases that need `match` and `search`.
   *Done* (2026-12-18): 690 of the suite's 753 cases pass on all seven
   backends; the other 63, valid queries calling `match` or `search`,
   are skipped (see "Regular expressions" below). Queries using them
   compile and are type-checked, so the suite's invalid ones pass.
2. **I-Regexp:** `match` and `search`, so 100% of the suite passes
   everywhere.
   *Done but for Unicode categories* (2026-12-18): 749 of 753 pass on
   all seven backends, with Temper's regex-consistency fixes (whole
   matches before a final `\n` on Python, Java, and C#) and, on Lua,
   the regex engine's regenerated runtime; the 4 skipped need `\p{..}`
   and `\P{..}`.
3. **Showcase:** JSON Pointer, typed user functions, tours in seven
   languages, benchmarks, releases, and a site page showing where
   popular libraries depart from the RFC.
   *Tours done* (2026-12-18): `jpath`, a `jq`-like command, in all
   seven languages, with the site's section examples beside it
   ([demos](../demos/README.md)).
   *Benchmarks done* (2026-12-22): against the usual libraries in each
   language, values checked first, with each library's score on the
   suite ([benchmarks](benchmarks.md)).
   *JSON Pointer and function extensions done* (2026-12-29):
   `JsonPointer`, tested with RFC 6901's own examples, and
   `JsonPathExtensions` for `JsonPath.compile`, whose functions
   are type-checked as the built-ins are (§2.4.3). A result of the
   wrong type counts as Nothing, false, or no nodes, so running still
   never fails.
   *API settled for 1.0* (2026-12-30), after a review of every
   language's generated API, with these breaking changes:
   - `compileWith(query, extensions)` is now `compile(query,
     extensions)`, an optional parameter, as Celvet's `compile` takes
     its environment.
   - `first()` is gone: take the first of `nodes()`.
   - `LocatedNode` is a sealed interface (`hostValue`, `navigator`,
     `value`, `path`), so programs can't make nodes, and how nodes link
     stays internal.
   - `ValueArg.node` is `ValueArg.hostValue`, as on `LocatedNode`.
   - `JsonNavigator`: `int64Of` and `float64Of` are `integerOf` and
     `floatOf` (C# made them `Int64_Of`), matching `kindInteger` and
     `kindFloat`; and `toTree` has a default, a deep copy. The
     `kind…` constants keep their names and values, now documented as
     stable. (`forMember` stays: name steps through `memberOr` and a
     sentinel test were up to 8x slower on JavaScript.)
   - `jsonTreeNavigator` isn't exported: use `new JsonTreeNavigator()`.
   - `FunctionType` has no `==` (its three values are singletons), so
     it's hashable in Python.
   - A literal `match`/`search` pattern with a Unicode category
     (`\p{Lu}`) no longer compiles quietly to false: the query fails
     to compile, saying categories aren't supported yet.
4. **Maybe:** JSON Patch, adapters for hosts' own JSON values, and
   query plus update.

## Design

- **Documents** are `std/json` trees (`JsonSyntaxTree`), as `parseJson`
  gives them. Objects keep insertion order, which is stricter than the
  RFC asks; the suite's tests accept any order where it's open.
- **Compile once, run many:** `JsonPath.compile` parses and checks;
  each run allocates only nodes, and paths are built from parent links
  only when asked for. Singular queries in comparisons walk values
  without building nodes.
- **Numbers** compare by value, exactly: `std/json` keeps integers that
  fit in 64 bits as integers and others as doubles, and an integer is
  compared with a double without converting either, so 2^53 + 1 isn't
  the double 2^53. -0.0 is 0. Numbers too large for a double
  (`JsonNumericToken`) compare as infinities for now (open question 7).
- **Strings** compare by code point (Unicode scalar values), as
  Temper's strings do on every backend, and `length` counts scalar
  values, not UTF-16 units.
- **Repeated member names,** which the RFC doesn't expect: Rootling sees
  only the last of each name, everywhere (selectors, `length`, and
  equality), as `std/json`'s `propertyValueOrNull` and most JSON
  parsers do (open question 6).

### Regular expressions

`match` and `search` take I-Regexps (RFC 9485). Rootling has no regex
engine of its own: the Temper regex parser's I-Regexp dialect, a
library Rootling depends on (a git submodule in `deps/`, so Rootling is
published only once the parser is), parses a pattern into a `std/regex`
node, which `std/regex` matches, wrapped in `entire` for `match`. The
dialect pins down what hosts disagree on: `.` is any code point but
`\n` and `\r` (so U+2028 and astral characters too), `^` and `$` are
plain characters, and patterns are capped at 1000 code points and
classes once expanded, groups at 100 deep (RFC 9485's security
section). A pattern that isn't an I-Regexp gives false, as RFC 9535
says, not an error, and a literal pattern compiles once, with the
query.

Unicode categories (`\p{..}`, `\P{..}`) wait for `std/regex` to have
them, with the general category tables and their version shared with
Hrefine and Ordable. Until then the dialect rejects them: a literal
pattern using one fails to compile, saying categories aren't supported
yet, rather than quietly matching nothing, and a pattern from the
document gives false, since running never fails.

## Checking the RFC

The RFC sites (rfc-editor.org, datatracker.ietf.org) refused
connections from the dev container on 2026-12-18, so the RFC details
here and the section numbers in the sources are from memory of RFC
9535, checked against the suite wherever it covers them: blanks inside
singular segments are errors, integers in indices and slices must be
within ±(2^53 − 1), `-0` and leading zeros aren't integers, numbers
compare by value (`1 == 1.0`, `1e2 == 100`), and function arguments
and results are typed as §2.4 says (`count(1)`, `length(@.*)`, and
`match(…) == true` are errors). Number literals in filters have no
range limit in the suite; Rootling accepts any. Check the section
numbers against the RFC's text before anything public cites them.

## Open questions

1. **Name:** Rootling, from `$`, the root; checks for clashes (npm,
   PyPI, crates.io, NuGet, Maven, LuaRocks) still to do.
2. **JSON Pointer in 1.0?** Decided: yes, and done. A repeated member
   name resolves to nothing, as RFC 6901 §4 says, though selectors see
   the last.
3. **JSON Patch:** phase 4 here, its own library, or not at all?
4. **Query plus update:** worth designing, or leave it out?
5. **Host values:** an interface hosts implement (a navigator over
   `dict`s, Jackson, and serde trees), `@connected` adapters, or
   `JsonSyntaxTree` only? See [host values](host-values.md): queries
   now walk a `JsonNavigator`, with trees within the 1.5x budget on
   every backend measured (1.0x to 1.35x), and C#, JavaScript, and
   Python over their own values, experimental, go from seconds or a
   tenth of one to milliseconds; Lua's tables too. Open: C++, Java,
   and Rust, waiting on optional host dependencies in Temper.
6. **Repeated member names:** the last (as now), all, or the first?
7. **Number edge cases:** NaN and infinities in host-built trees, and
   numeric tokens too large for a double: compare exactly by decimal
   value, or as doubles (as now)?
8. **Regex limits:** a fixed pattern size cap (1000, as now), or one
   per environment?
9. **Extensions:** only functions (the RFC's mechanism), or any opt-in
   syntax? Recommended: functions only.
10. **Differential testing:** approve `json-p3` (npm),
    `python-jsonpath` and `jsonpath-rfc9535` (PyPI), and
    `serde_json_path` (crates.io) as test-only tools?
11. **API names:** decided: class entry points. `JsonPath` is a
    class, with static `JsonPath.compile(query, extensions =
    standard)`, and no top-level functions but the `kind…`
    constants, plain `Int`s with stable names and values (real host
    constants may come with RFC 676). Compiling is also the check: a
    separate `check`, which gave only the error, made validate-then-use
    compile twice, so it's gone. Its compiled query is a private
    field, so its internal types stay out of the public API: Temper's
    export rule applies only to public members. The constructor is
    private and takes only public types (the text and the
    extensions), since C# makes Temper's private constructors public,
    as do Python, JavaScript, and C++ (`make`). `LocatedNode` is a
    sealed interface over an internal class, so its links aren't API;
    C++ still declares that class in its header (Temper's C++ headers
    hold every type), and Java's interface isn't sealed, but neither
    names it as API.
