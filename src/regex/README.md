# I-Regexp dialect (copied)

Rootling's `match` and `search` parse their patterns with the I-Regexp
(RFC 9485) dialect of the Temper regex parser, copied here so Rootling
has no dependency to fetch. These are internal modules, not Rootling's
API, though every module of a Temper library is built with it.

- `iregexp/`: `parseIRegexp`, which gives a `std/regex` node, and
  `compileIRegexp`.
- `shared/`: the errors it throws, `RegexError` and `RegexSyntaxError`,
  and small helpers.

**Source:** [temperlang/temper-regex-parser](https://github.com/temperlang/temper-regex-parser),
its `iregexp/` and `shared/` at commit
4f984978222ac828776c8bd9b9431e4bdeea5c77 (recorded in `SOURCE`),
unchanged. It is licensed under Apache-2.0 OR MIT, as Rootling is.

To see whether the copy still matches its source, or what changed
upstream since (with `--rev`):

    uv run scripts/check_regex_copy.py

Fix bugs upstream first, then copy again and update `SOURCE`.
