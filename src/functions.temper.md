# Functions

RFC 9535 §2.4 gives filters five functions, each with declared
parameter and result types, which a query must use correctly to
compile: a value (ValueType), true or false (LogicalType), or a list of
nodes (NodesType).

    let { JsonSyntaxTree, JsonString, JsonArray, JsonObject, JsonInt32 } = import("std/json");
    let { Regex, entire } = import("std/regex");
    let { parseIRegexp } = import("../deps/temper-regex-parser/iregexp");

    let valueType = 0;
    let logicalType = 1;
    let nodesType = 2;

    let typeName(type: Int): String {
      if (type == valueType) { "a value" } else if (type == logicalType) { "a logical value" } else { "nodes" }
    }

An argument or a result, of the type its parameter declares. A value
of null is Nothing: no value at all, as a singular query that selects
no node gives.

    sealed interface FunctionArg {}

    class ValueArg(public value: JsonSyntaxTree?) extends FunctionArg {}

    class LogicalArg(public value: Boolean) extends FunctionArg {}

    class NodesArg(public nodes: List<LocatedNode>) extends FunctionArg {}

A function, as the parser and evaluator see it. User functions, from
the RFC's registry or a program's own, can come later through the same
interface.

    interface PathFunction {
      public get name(): String;
      public get parameters(): List<Int>;
      public get result(): Int;
      public call(arguments: List<FunctionArg>): FunctionArg;

The function for one call, given its arguments that are literals, and
null for the others, so it can do work once when the query compiles,
as `match` and `search` compile a literal pattern.

      public forCall(literals: List<JsonSyntaxTree?>): PathFunction { this }
    }

    let standardFunctions: List<PathFunction> = [
      new LengthFunction(),
      new CountFunction(),
      new MatchFunction(true),
      new MatchFunction(false),
      new ValueFunction(),
    ];

`length(value)`: a string's length in Unicode scalar values, an
array's in elements, or an object's in members; Nothing for anything
else (§2.4.4).

    class LengthFunction extends PathFunction {
      public get name(): String { "length" }
      public get parameters(): List<Int> { [valueType] }
      public get result(): Int { valueType }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let value = (arguments[0] as ValueArg orelse panic()).value;
        let length = if (value is JsonString) {
          codePointCount(value.content)
        } else if (value is JsonArray) {
          value.elements.length
        } else if (value is JsonObject) {
          memberCount(value)
        } else {
          -1
        };
        if (length < 0) { return new ValueArg(null); }
        // Typed first: Rust can't yet upcast a class straight to a
        // nullable interface (JsonInt32 to JsonSyntaxTree?).
        let tree: JsonSyntaxTree = new JsonInt32(length);
        new ValueArg(tree)
      }
    }

    let codePointCount(s: String): Int {
      s.countBetween(String.begin, s.end)
    }

Members with repeated names count once, as [selectors](select.temper.md)
see them.

    let memberCount(object: JsonObject): Int {
      var count = 0;
      object.properties.forEach { name: String, values: List<JsonSyntaxTree> =>
        if (!values.isEmpty) { count += 1; }
      }
      count
    }

`count(nodes)`: how many nodes (§2.4.5).

    class CountFunction extends PathFunction {
      public get name(): String { "count" }
      public get parameters(): List<Int> { [nodesType] }
      public get result(): Int { valueType }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let tree: JsonSyntaxTree = new JsonInt32((arguments[0] as NodesArg orelse panic()).nodes.length);
        new ValueArg(tree)
      }
    }

`value(nodes)`: the value of the only node, or Nothing unless there's
exactly one (§2.4.8).

    class ValueFunction extends PathFunction {
      public get name(): String { "value" }
      public get parameters(): List<Int> { [nodesType] }
      public get result(): Int { valueType }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let nodes = (arguments[0] as NodesArg orelse panic()).nodes;
        new ValueArg(if (nodes.length == 1) { nodes[0].value } else { null })
      }
    }

## Regular expressions

`match(string, pattern)` is true when the whole string matches the
pattern, and `search(string, pattern)` when some substring does
(§2.4.6, §2.4.7). Patterns are I-Regexps (RFC 9485); anything not a
string, or a pattern that isn't an I-Regexp, gives false, as the RFC
says, not an error.

I-Regexps are parsed by the I-Regexp dialect of the
[Temper regex parser](https://github.com/temperlang/temper-regex-parser),
a library Rootling depends on, and matched by `std/regex`. The dialect rejects Unicode categories (`\p{..}` and
`\P{..}`) until `std/regex` has them, so patterns using them give false
for now.

    class MatchFunction(private whole: Boolean) extends PathFunction {
      public get name(): String { if (whole) { "match" } else { "search" } }
      public get parameters(): List<Int> { [valueType, valueType] }
      public get result(): Int { logicalType }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let pattern = valueOf(arguments[1]);
        let regex = if (pattern is JsonString) { iRegexp(pattern.content, whole) } else { null };
        new LogicalArg(matchesText(regex, valueOf(arguments[0])))
      }

A literal pattern, the usual case, compiles once, with the query.

      public forCall(literals: List<JsonSyntaxTree?>): PathFunction {
        let pattern = literals[1];
        if (pattern is JsonString) {
          new LiteralMatchFunction(this, iRegexp(pattern.content, whole))
        } else {
          this
        }
      }
    }

    class LiteralMatchFunction(private general: PathFunction, private regex: Regex?) extends PathFunction {
      public get name(): String { general.name }
      public get parameters(): List<Int> { general.parameters }
      public get result(): Int { general.result }

      public call(arguments: List<FunctionArg>): FunctionArg {
        new LogicalArg(matchesText(regex, valueOf(arguments[0])))
      }
    }

The regex for an I-Regexp, matching the whole text or anywhere in it,
or null if the pattern isn't one. I-Regexp groups don't capture, so
`new Regex` takes any node the dialect gives.

    let iRegexp(pattern: String, whole: Boolean): Regex? {
      let node = parseIRegexp(pattern) orelse null;
      if (node == null) { return null; }
      new Regex(if (whole) { entire(node) } else { node })
    }

    let matchesText(regex: Regex?, text: JsonSyntaxTree?): Boolean {
      regex != null && text is JsonString && regex.found(text.content)
    }

    let valueOf(argument: FunctionArg): JsonSyntaxTree? {
      (argument as ValueArg orelse panic()).value
    }

## Tests

`length` counts Unicode scalar values, not UTF-16 code units or bytes.

    test("length counts scalar values") {
      assert(pathsOf("$[?length(@) == 2]", "[\"\u{1F600}\u{E9}\", \"ab\", \"abc\"]") == "$[0] $[1]");
    }

`match` and `search` take I-Regexps (RFC 9485): `match` must match the
whole string, `search` any substring. `.` is any code point but `\n`
and `\r`, so an astral character is one, and `^` and `$` are ordinary
characters.

    test("match is whole, search is anywhere") {
      let texts = "[\"abc\", \"xabc\", \"abcx\", \"a\\nc\", \"ab\"]";
      assert(pathsOf("$[?match(@, 'a.c')]", texts) == "$[0]");
      assert(pathsOf("$[?search(@, 'a.c')]", texts) == "$[0] $[1] $[2]");
      assert(pathsOf("$[?match(@, 'ab')]", "[\"ab\\n\", \"ab\"]") == "$[1]");
      assert(pathsOf("$[?match(@, '.')]", "[\"\u{1F600}\", \"\\r\", \"\\n\", \"\u{2028}\", \"\u{E9}\"]") == "$[0] $[3] $[4]");
      assert(pathsOf("$[?search(@, '^a|c$')]", "[\"^a\", \"c$\", \"ac\"]") == "$[0] $[1]");
      assert(pathsOf("$[?match(@, '[a-c\\\\]]+x?')]", "[\"ab]c\", \"abx\", \"abd\", \"\"]") == "$[0] $[1]");
    }

A pattern that isn't an I-Regexp, from the query or the document,
gives false, not an error: RFC 9535 only asks for false. So does one
past the size cap, and, for now, a Unicode category like `\p{Lu}`,
which the dialect rejects until `std/regex` has categories.

    test("bad patterns give false") {
      assert(pathsOf("$[?match(@, '[')]", "[\"[\"]") == "");
      assert(pathsOf("$[?match(@, 'a{2,1}')]", "[\"aa\"]") == "");
      assert(pathsOf("$[?!match(@, 'a{2,1}')]", "[\"aa\"]") == "$[0]");
      assert(pathsOf("$[?search(@, '\\\\d')]", "[\"1\", \"\\\\d\"]") == "");
      assert(pathsOf("$[?search(@, 'a{1001}')]", "[\"a\"]") == "");
      assert(pathsOf("$[?match(@, 'a{0,1000}')]", "[\"aaa\", \"b\"]") == "$[0]");
      assert(pathsOf("$[?match(@, '\\\\p{Lu}')]", "[\"A\", \"a\"]") == "");
      assert(pathsOf("$[?match(@, null)]", "[\"a\"]") == "");
      let fromDocument = "{\"p\": [\"a+\", \"(\", \"b\", 1], \"t\": \"aa\"}";
      assert(pathsOf("$.p[?match($.t, @)]", fromDocument) == "$['p'][0]");
      assert(pathsOf("$.p[?search('xbx', @)]", fromDocument) == "$['p'][2]");
    }
