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
   `value`, and later user functions with declared types, checked when
   a query compiles.
5. **JSON Pointer** (RFC 6901): parse, resolve, and convert from
   normalized paths (to decide: open question 2).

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
3. **Showcase:** JSON Pointer, typed user functions, tours in seven
   languages, benchmarks, releases, and a site page showing where
   popular libraries depart from the RFC.
4. **Maybe:** JSON Patch, adapters for hosts' own JSON values, and
   query plus update.

## Design

- **Documents** are `std/json` trees (`JsonSyntaxTree`), as `parseJson`
  gives them. Objects keep insertion order, which is stricter than the
  RFC asks; the suite's tests accept any order where it's open.
- **Compile once, run many:** `compileJsonPath` parses and checks;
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

`match` and `search` take I-Regexps (RFC 9485). Rootling won't have
its own regex engine: I-Regexp parsing will be a dialect in the
Temper regex parser, with matching through `std/regex`. Until then,
matching goes through a small internal interface (`IRegexp` in
`src/functions.temper.md`) whose stand-in matches nothing. Host
engines disagree on I-Regexp's details (`.` and line terminators,
`\p{..}` support, code units against code points), so the dialect must
pin them down, with the suite's cases and our own: every syntax rule,
categories, code points past U+FFFF, `.` against `\r` and `\n`, and a
cap on pattern size (RFC 9485's security section).

Unicode decisions (general category tables and their version, shared
with Hrefine and Ordable) wait for that work.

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
2. **JSON Pointer in 1.0?** Recommended: yes.
3. **JSON Patch:** phase 4 here, its own library, or not at all?
4. **Query plus update:** worth designing, or leave it out?
5. **Host values:** an interface hosts implement (a navigator over
   `dict`s, Jackson, and serde trees), conversions per host, or
   `JsonSyntaxTree` only?
6. **Repeated member names:** the last (as now), all, or the first?
7. **Number edge cases:** NaN and infinities in host-built trees, and
   numeric tokens too large for a double: compare exactly by decimal
   value, or as doubles (as now)?
8. **Regex limits:** a fixed pattern size cap, or one per environment?
9. **Extensions:** only functions (the RFC's mechanism), or any opt-in
   syntax? Recommended: functions only.
10. **Differential testing:** approve `json-p3` (npm),
    `python-jsonpath` and `jsonpath-rfc9535` (PyPI), and
    `serde_json_path` (crates.io) as test-only tools?
11. **API names:** `compileJsonPath` and `checkJsonPath` are top-level
    functions, since `JsonPath` is an interface (its implementation
    holds internal types, which C# can't expose); `JsonPath.compile`,
    as first sketched, would need static methods on an interface.
