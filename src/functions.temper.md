# Functions

RFC 9535 §2.4 gives filters five functions, each with declared
parameter and result types, which a query must use correctly to
compile: a value (ValueType), true or false (LogicalType), or a list of
nodes (NodesType).

    let { JsonSyntaxTree, JsonString, JsonArray, JsonObject, JsonInt32 } = import("std/json");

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
    }

    let standardFunctions: List<PathFunction> = [
      new LengthFunction(),
      new CountFunction(),
      new MatchFunction(unavailableIRegexp, true),
      new MatchFunction(unavailableIRegexp, false),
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
string, or a pattern that isn't an I-Regexp, gives false.

Matching goes through `IRegexp`, so the engine can be swapped. The
plan: an I-Regexp dialect for the Temper regex parser, matched through
`std/regex`. Until then `unavailableIRegexp` matches nothing, so
queries using `match` and `search` compile and are type-checked, but
their filters are false; the compliance suite's cases that need them
are skipped (see [the suite's tests](cts-tests.temper.md)).

    interface IRegexp {
      /** Whether `pattern` matches all of `text` (`whole`) or some of it. */
      public matches(pattern: String, text: String, whole: Boolean): Boolean;
    }

    class UnavailableIRegexp extends IRegexp {
      public matches(pattern: String, text: String, whole: Boolean): Boolean { false }
    }

    let unavailableIRegexp: IRegexp = new UnavailableIRegexp();

    class MatchFunction(private engine: IRegexp, private whole: Boolean) extends PathFunction {
      public get name(): String { if (whole) { "match" } else { "search" } }
      public get parameters(): List<Int> { [valueType, valueType] }
      public get result(): Int { logicalType }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let text = (arguments[0] as ValueArg orelse panic()).value;
        let pattern = (arguments[1] as ValueArg orelse panic()).value;
        new LogicalArg(
          text is JsonString && pattern is JsonString &&
            engine.matches((pattern as JsonString orelse panic()).content, (text as JsonString orelse panic()).content, whole)
        )
      }
    }
