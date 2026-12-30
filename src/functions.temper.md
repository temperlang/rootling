# Functions

RFC 9535 §2.4 gives filters five functions, and lets programs add
their own, function extensions, each with declared parameter and
result types, which a query must use correctly to compile (§2.4.3).

    let { JsonSyntaxTree, JsonString, JsonObject, JsonInt32, parseJson } = import("std/json");
    let { Regex, entire } = import("std/regex");
    let { parseIRegexp } = import("../deps/temper-regex-parser/iregexp");
    let { RegexSyntaxError } = import("../deps/temper-regex-parser/shared");

## Types

A parameter or result is of one of the RFC's three types (§2.4.1): a
value or Nothing (ValueType), true or false (LogicalType), or a list of
nodes (NodesType). There are only these three, each one object, so
they have no `==`: Rootling tells them apart by name.

    export class FunctionType {
      /** The RFC's name for the type: `ValueType`, `LogicalType`, or `NodesType`. */
      public name: String;

      private constructor(name: String) {
        this.name = name;
      }

      public toString(): String { name }

      public static value = new FunctionType("ValueType");
      public static logical = new FunctionType("LogicalType");
      public static nodes = new FunctionType("NodesType");
    }

    let isValueType(type: FunctionType): Boolean { type.name == FunctionType.value.name }
    let isLogicalType(type: FunctionType): Boolean { type.name == FunctionType.logical.name }
    let isNodesType(type: FunctionType): Boolean { type.name == FunctionType.nodes.name }

    let typeName(type: FunctionType): String {
      if (isValueType(type)) {
        "a value"
      } else if (isLogicalType(type)) {
        "a logical value"
      } else {
        "nodes"
      }
    }

An argument or a result, of the type its parameter declares.

    export sealed interface FunctionArg {}

A value is a node as its navigator has it, so a function reads a host
value in place, as queries do, through `navigator`: `kind`, then
`stringOf`, `arrayLength`, and so on. Or it's Nothing, no value at
all, as a singular query that selects no node gives. `ValueArg.ofTree`
makes one of a `std/json` tree, or Nothing of null, and `value` copies
any back into a tree, or gives null for Nothing.

    export class ValueArg(
      /** The node, as `navigator` walks it, as `LocatedNode.hostValue` is; unless `isNothing`. */
      public hostValue: AnyValue,
      public navigator: JsonNavigator,
    ) extends FunctionArg {
      /** A tree's value, or Nothing for null. */
      public static ofTree(value: JsonSyntaxTree?): ValueArg {
        new ValueArg(value ?? nothing, jsonTreeNavigator)
      }

      public get isNothing(): Boolean { hostValue is Nothing }

      /** The node's kind, as `JsonNavigator.kind` gives it, or `kindNothing`. */
      public get kind(): Int {
        if (hostValue is Nothing) { kindNothing } else { navigator.kind(hostValue) }
      }

      /** The node as a `std/json` tree, copied unless it is one, or null for Nothing. */
      public get value(): JsonSyntaxTree? {
        if (hostValue is Nothing) { null } else { navigator.toTree(hostValue) }
      }
    }

    export class LogicalArg(public value: Boolean) extends FunctionArg {}

    export class NodesArg(public nodes: List<LocatedNode>) extends FunctionArg {}

## Functions

A function, built in or a program's own. Its name is the one queries
call it by, `[a-z][_a-z0-9]*`, and `call` gets one argument per
parameter, each of its declared type, and must give a result of the
declared type, without side effects (§2.4), and without throwing or
panicking, since running a query never fails: one that throws throws
out of `nodes`. A result of the wrong type counts as Nothing, false,
or no nodes.

    export interface JsonPathFunction {
      public get name(): String;
      public get parameters(): List<FunctionType>;
      public get result(): FunctionType;
      public call(arguments: List<FunctionArg>): FunctionArg;
    }

`JsonPathExtensions` adds functions to the RFC's five, for
`JsonPath.compile`. Each name must be of the RFC's form and new,
or it throws a `JsonPathFunctionError`. Names and types are read as
queries compile, so they should stay the same.

    export class JsonPathFunctionError(public message: String) extends RootlingError {
      public toString(): String { message }
    }

    export class JsonPathExtensions {
      /** Every function a query can call: the RFC's five, then the extensions. */
      public functions: List<JsonPathFunction>;

      public constructor(extensions: List<JsonPathFunction>): Void throws JsonPathFunctionError {
        let functions = new ListBuilder<JsonPathFunction>();
        functions.addAll(standardFunctions);
        for (let extension of extensions) {
          let name = extension.name;
          if (!isFunctionName(name)) {
            throw new JsonPathFunctionError(
              "function names are a lowercase letter, then lowercase letters, digits, and _: ${name}"
            );
          }
          for (var i = 0; i < functions.length; i += 1) {
            if (functions[i].name == name) { throw new JsonPathFunctionError("${name}() is already a function"); }
          }
          functions.add(extension);
        }
        this.functions = functions.toList();
      }
    }

`function-name = function-name-first *function-name-char`, with
`function-name-first = LCALPHA`.

    let isFunctionName(name: String): Boolean {
      var first = true;
      for (var i = String.begin; name.hasIndex(i); i = name.next(i)) {
        let c = name[i];
        if (!(if (first) { isLowerAlpha(c) } else { isFunctionNameChar(c) })) { return false; }
        first = false;
      }
      !first
    }

    let standardFunctions: List<JsonPathFunction> = [
      new LengthFunction(),
      new CountFunction(),
      new MatchFunction(true),
      new MatchFunction(false),
      new ValueFunction(),
    ];

    let standardExtensions = new JsonPathExtensions([]) orelse panic();

`length(value)`: a string's length in Unicode scalar values, an
array's in elements, or an object's in members; Nothing for anything
else (§2.4.4).

    class LengthFunction extends JsonPathFunction {
      public get name(): String { "length" }
      public get parameters(): List<FunctionType> { [FunctionType.value] }
      public get result(): FunctionType { FunctionType.value }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let value = arguments[0] as ValueArg orelse panic();
        if (value.isNothing) { return value; }
        let navigator = value.navigator;
        let node = value.hostValue;
        // Arrays first, the commonest, with one test.
        var length = navigator.arrayLength(node);
        if (length < 0) {
          length = when (navigator.kind(node)) {
            kindString -> codePointCount(navigator.stringOf(node));
            kindObject -> navigator.memberCount(node);
            else -> -1;
          };
        }
        if (length < 0) { return ValueArg.ofTree(null); }
        intArg(length)
      }
    }

    let codePointCount(s: String): Int {
      s.countBetween(String.begin, s.end)
    }

A function's integer result.

    let intArg(n: Int): ValueArg {
      // Typed first: Rust can't yet upcast a class straight to a
      // nullable interface (JsonInt32 to JsonSyntaxTree?).
      let tree: JsonSyntaxTree = new JsonInt32(n);
      ValueArg.ofTree(tree)
    }

Members with repeated names count once, as [selectors](select.temper.md)
see them.

    let countMembers(object: JsonObject): Int {
      var count = 0;
      object.properties.forEach { name: String, values: List<JsonSyntaxTree> =>
        if (!values.isEmpty) { count += 1; }
      }
      count
    }

`count(nodes)`: how many nodes (§2.4.5).

    class CountFunction extends JsonPathFunction {
      public get name(): String { "count" }
      public get parameters(): List<FunctionType> { [FunctionType.nodes] }
      public get result(): FunctionType { FunctionType.value }

      public call(arguments: List<FunctionArg>): FunctionArg {
        intArg((arguments[0] as NodesArg orelse panic()).nodes.length)
      }
    }

`value(nodes)`: the value of the only node, or Nothing unless there's
exactly one (§2.4.8).

    class ValueFunction extends JsonPathFunction {
      public get name(): String { "value" }
      public get parameters(): List<FunctionType> { [FunctionType.nodes] }
      public get result(): FunctionType { FunctionType.value }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let nodes = (arguments[0] as NodesArg orelse panic()).nodes;
        if (nodes.length == 1) { new ValueArg(nodes[0].hostValue, nodes[0].navigator) } else { ValueArg.ofTree(null) }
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
a library Rootling depends on, and matched by `std/regex`. The dialect
rejects Unicode categories (`\p{..}` and `\P{..}`) until `std/regex`
has them. A query whose literal pattern uses one doesn't compile, with
a `JsonPathError` saying so, rather than quietly matching nothing; a
pattern from the document, read as the query runs, gives false, since
running never fails.

    class MatchFunction(private whole: Boolean) extends JsonPathFunction {
      public get name(): String { if (whole) { "match" } else { "search" } }
      public get parameters(): List<FunctionType> { [FunctionType.value, FunctionType.value] }
      public get result(): FunctionType { FunctionType.logical }

      public call(arguments: List<FunctionArg>): FunctionArg {
        let pattern = textOf(arguments[1]);
        let regex = if (pattern != null) { iRegexp(pattern, whole) } else { null };
        new LogicalArg(matchesText(regex, arguments[0]))
      }

A literal pattern, the usual case, compiles once, with the query: the
parser asks for the function for each call's literal arguments, with
null for the others.

      public forCall(literals: List<JsonSyntaxTree?>, at: Int): JsonPathFunction throws JsonPathError {
        let pattern = literals[1];
        if (pattern is JsonString) {
          new LiteralMatchFunction(this, try literalRegex(pattern.content, whole, name, at))
        } else {
          this
        }
      }
    }

    class LiteralMatchFunction(private general: JsonPathFunction, private regex: Regex?) extends JsonPathFunction {
      public get name(): String { general.name }
      public get parameters(): List<FunctionType> { general.parameters }
      public get result(): FunctionType { general.result }

      public call(arguments: List<FunctionArg>): FunctionArg {
        new LogicalArg(matchesText(regex, arguments[0]))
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

A literal pattern's regex, as `iRegexp` gives it, but throwing, at the
pattern's offset `at` in the query, for a Unicode category. The
dialect stops at a pattern's first problem, and says a category is
valid but not supported yet; that problem is at a backslash followed
by `p` or `P`, so an escaped backslash, as in `\\p`, never counts.

    let literalRegex(pattern: String, whole: Boolean, name: String, at: Int): Regex? throws JsonPathError {
      let category = do { parseIRegexp(pattern); "" } catch (e) { unsupportedCategory(pattern, e) };
      if (!category.isEmpty) {
        throw new JsonPathError("${name}() doesn't support Unicode categories like ${category} yet", at);
      }
      iRegexp(pattern, whole)
    }

The category, as `\p{Lu}`, if the parser's error is a valid one it
doesn't support yet, or "".

    let unsupportedCategory(pattern: String, error: RegexSyntaxError): String {
      if (error.message.indexOf(" is not supported yet") == StringIndex.none) { return ""; }
      let start = pattern.step(String.begin, error.offset);
      if (!pattern.hasIndex(start) || pattern[start] != char'\\') { return ""; }
      let letter = pattern.next(start);
      if (!pattern.hasIndex(letter) || (pattern[letter] != char'p' && pattern[letter] != char'P')) { return ""; }
      var end = letter;
      while (pattern.hasIndex(end) && pattern[end] != char'}') { end = pattern.next(end); }
      if (!pattern.hasIndex(end)) { return ""; }
      pattern.slice(start, pattern.next(end))
    }

    let matchesText(regex: Regex?, argument: FunctionArg): Boolean {
      if (regex == null) { return false; }
      let text = textOf(argument);
      text != null && regex.found(text)
    }

A value argument's string, or null if it isn't one.

    let textOf(argument: FunctionArg): String? {
      let value = argument as ValueArg orelse panic();
      if (value.kind == kindString) { value.navigator.stringOf(value.hostValue) } else { null }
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
past the size cap.

    test("bad patterns give false") {
      assert(pathsOf("$[?match(@, '[')]", "[\"[\"]") == "");
      assert(pathsOf("$[?match(@, 'a{2,1}')]", "[\"aa\"]") == "");
      assert(pathsOf("$[?!match(@, 'a{2,1}')]", "[\"aa\"]") == "$[0]");
      assert(pathsOf("$[?search(@, '\\\\d')]", "[\"1\", \"\\\\d\"]") == "");
      assert(pathsOf("$[?search(@, 'a{1001}')]", "[\"a\"]") == "");
      assert(pathsOf("$[?match(@, 'a{0,1000}')]", "[\"aaa\", \"b\"]") == "$[0]");
      assert(pathsOf("$[?match(@, null)]", "[\"a\"]") == "");
      let fromDocument = "{\"p\": [\"a+\", \"(\", \"b\", 1], \"t\": \"aa\"}";
      assert(pathsOf("$.p[?match($.t, @)]", fromDocument) == "$['p'][0]");
      assert(pathsOf("$.p[?search('xbx', @)]", fromDocument) == "$['p'][2]");
    }

A value argument is a node as its navigator has it, or Nothing, and
gives a `std/json` copy only when asked for one.

    test("value arguments") {
      let none = ValueArg.ofTree(null);
      assert(none.isNothing);
      assert(none.kind == kindNothing);
      assert(none.value == null);
      let tree = parseJson("[1, \"a\"]") orelse panic();
      let arg = ValueArg.ofTree(tree);
      assert(!arg.isNothing);
      assert(arg.kind == kindArray);
      assert(arg.navigator.arrayLength(arg.hostValue) == 2);
      assert(jsonText(arg.value ?? panic()) == "[1,\"a\"]");
    }

Unicode categories, valid I-Regexps that `std/regex` can't match yet,
make a literal pattern's query fail to compile, saying so, where the
pattern is. An escaped backslash before `p` isn't a category, and an
unknown category isn't an I-Regexp, so it gives false. Patterns from
the document give false, as running never fails.

    test("Unicode categories don't compile yet") {
      let unsupported = "doesn't support Unicode categories like";
      assert(errorOf("$[?match(@, '\\\\p{Lu}')]") == "match() ${unsupported} \\p{Lu} yet at 12");
      assert(errorOf("$[?search(@, 'a[x\\\\P{Nd}]')]") == "search() ${unsupported} \\P{Nd} yet at 13");
      assert(errorOf("$[?search(@.a, '\u{1F600}.\\\\p{L}') || @.b]") == "search() ${unsupported} \\p{L} yet at 15") {
        errorOf("$[?search(@.a, '\u{1F600}.\\\\p{L}') || @.b]")
      };
      assert(pathsOf("$[?search(@, '\\\\\\\\p')]", "[\"\\\\p\", \"p\"]") == "$[0]");
      assert(pathsOf("$[?match(@, '\\\\p{Xx}')]", "[\"A\"]") == "");
      assert(pathsOf("$.p[?match($.t, @)]", "{\"p\": [\"\\\\p{Lu}\", \"A\"], \"t\": \"A\"}") == "$['p'][1]");
    }

### Function extensions

Some functions of a program's own, one for each way a type can be used:
no arguments, nodes into a value, a logical value into a logical
value, a value into a logical value, and nodes into nodes.

    class AnswerFunction extends JsonPathFunction {
      public get name(): String { "answer" }
      public get parameters(): List<FunctionType> { [] }
      public get result(): FunctionType { FunctionType.value }
      public call(arguments: List<FunctionArg>): FunctionArg { intArg(42) }
    }

    class FirstFunction extends JsonPathFunction {
      public get name(): String { "first" }
      public get parameters(): List<FunctionType> { [FunctionType.nodes] }
      public get result(): FunctionType { FunctionType.value }
      public call(arguments: List<FunctionArg>): FunctionArg {
        let nodes = (arguments[0] as NodesArg orelse panic()).nodes;
        if (nodes.isEmpty) { ValueArg.ofTree(null) } else { new ValueArg(nodes[0].hostValue, nodes[0].navigator) }
      }
    }

    class NotFunction extends JsonPathFunction {
      public get name(): String { "not" }
      public get parameters(): List<FunctionType> { [FunctionType.logical] }
      public get result(): FunctionType { FunctionType.logical }
      public call(arguments: List<FunctionArg>): FunctionArg {
        new LogicalArg(!(arguments[0] as LogicalArg orelse panic()).value)
      }
    }

    class IsStringFunction extends JsonPathFunction {
      public get name(): String { "is_string" }
      public get parameters(): List<FunctionType> { [FunctionType.value] }
      public get result(): FunctionType { FunctionType.logical }
      public call(arguments: List<FunctionArg>): FunctionArg {
        new LogicalArg((arguments[0] as ValueArg orelse panic()).kind == kindString)
      }
    }

    class StringsFunction extends JsonPathFunction {
      public get name(): String { "strings" }
      public get parameters(): List<FunctionType> { [FunctionType.nodes] }
      public get result(): FunctionType { FunctionType.nodes }
      public call(arguments: List<FunctionArg>): FunctionArg {
        let nodes = (arguments[0] as NodesArg orelse panic()).nodes;
        new NodesArg(nodes.filter { n => n.navigator.kind(n.hostValue) == kindString })
      }
    }

One that breaks its promise, giving a logical value where it declared
a value, which counts as Nothing.

    class WrongFunction extends JsonPathFunction {
      public get name(): String { "wrong" }
      public get parameters(): List<FunctionType> { [] }
      public get result(): FunctionType { FunctionType.value }
      public call(arguments: List<FunctionArg>): FunctionArg { new LogicalArg(true) }
    }

    class NamedFunction(public name: String) extends JsonPathFunction {
      public get parameters(): List<FunctionType> { [] }
      public get result(): FunctionType { FunctionType.value }
      public call(arguments: List<FunctionArg>): FunctionArg { ValueArg.ofTree(null) }
    }

    let testExtensions(): JsonPathExtensions {
      new JsonPathExtensions([
        new AnswerFunction(), new FirstFunction(), new NotFunction(),
        new IsStringFunction(), new StringsFunction(), new WrongFunction(),
      ]) orelse panic()
    }

    let pathsWith(query: String, document: String): String {
      let path = JsonPath.compile(query, testExtensions()) orelse panic();
      path.nodes(parseJson(document) orelse panic()).join(" ") { n => n.path.toString() }
    }

    let errorWith(query: String): String {
      do { JsonPath.compile(query, testExtensions()); panic() } catch (e) { e.toString() }
    }

    let registerError(names: List<String>): String {
      let functions = new ListBuilder<JsonPathFunction>();
      for (let name of names) { functions.add(new NamedFunction(name)); }
      do { new JsonPathExtensions(functions.toList()); "" } catch (e) { e.toString() }
    }

Extensions run as the built-in functions do, with the RFC's
conversions: a query as a logical argument tests whether it selects
anything, and so do nodes (§2.4.2).

    test("function extensions evaluate") {
      assert(pathsWith("$[?@ == answer()]", "[1, 42, \"42\"]") == "$[1]");
      assert(pathsWith("$[?first(@.*) == 'x']", "[[\"x\", 1], [1, \"x\"], []]") == "$[0]");
      assert(pathsWith("$[?not(@.a)]", "[{\"a\": 1}, {\"b\": 1}]") == "$[1]");
      assert(pathsWith("$[?not(is_string(@))]", "[\"s\", 1]") == "$[1]");
      assert(pathsWith("$[?not(@ == 1 || @ == 2)]", "[1, 2, 3]") == "$[2]");
      assert(pathsWith("$[?strings(@.*)]", "[[\"s\"], [1], []]") == "$[0]");
      assert(pathsWith("$[?not(strings(@.*))]", "[[\"s\"], [1], []]") == "$[1] $[2]");
      assert(pathsWith("$[?count(strings(@.*)) == 1]", "[[\"s\", 1], [\"s\", \"t\"]]") == "$[0]");
      assert(pathsWith("$[?value(strings(@.*)) == 's']", "[[\"s\", 1], [\"s\", \"t\"]]") == "$[0]");
      assert(pathsWith("$[?length(@) == 1 && is_string(@)]", "[\"a\", \"bb\", [1]]") == "$[0]");
      assert(pathsWith("$[?match(@, 'a.')]", "[\"ab\", \"abc\"]") == "$[0]");
      assert(pathsWith("$[?wrong() == true]", "[1]") == "");
      assert(pathsWith("$[?wrong() != true]", "[1]") == "$[0]");
    }

Extensions are checked when the query compiles, as built-ins are: the
name, the number of arguments, and each argument's type, then the
result's where it's used (§2.4.3). Queries compiled without them don't
know them.

    test("function extensions are type-checked") {
      assert(errorOf("$[?answer() == 42]") == "unknown function answer at 3");
      assert(errorWith("$[?answr() == 42]") == "unknown function answr at 3");
      assert(errorWith("$[?answer(1) == 42]") == "answer() takes 0 arguments, not 1 at 3");
      assert(errorWith("$[?first(@.a, @.b) == 1]") == "first() takes 1 argument, not 2 at 3");
      assert(errorWith("$[?answer()]") == "answer() gives a value, not true or false; compare it at 3");
      assert(errorWith("$[?is_string(@) == true]") == "is_string() gives a logical value, which can't be compared at 3");
      assert(errorWith("$[?strings(@.*) == 1]") == "strings() gives nodes, which can't be compared at 3");
      assert(errorWith("$[?first(1) == 1]") == "first() needs nodes here: a query at 9");
      assert(errorWith("$[?first(answer()) == 1]") == "first() needs nodes here: a query at 9");
      assert(errorWith("$[?first(not(@.a)) == 1]") == "first() needs nodes here: a query at 9");
      assert(errorWith("$[?is_string(@.*)]") == "is_string() needs a value here, so a singular query at 13");
      assert(errorWith("$[?is_string(@ == 1)]") == "is_string() needs a value here, not a logical expression at 13");
      assert(errorWith("$[?is_string(strings(@.*))]") == "is_string() needs a value here, but strings() gives nodes at 13");
      assert(errorWith("$[?is_string(not(@.a))]") == "is_string() needs a value here, but not() gives a logical value at 13");
      assert(errorWith("$[?not(1)]") == "not() needs a logical value here, not a literal at 7");
      assert(errorWith("$[?not(answer())]") == "not() needs a logical value here, but answer() gives a value at 7");
    }

A function's name must be the RFC's form, and new.

    test("registering function extensions") {
      assert(registerError(["a_1", "b"]) == "");
      let form = "function names are a lowercase letter, then lowercase letters, digits, and _";
      assert(registerError(["Foo"]) == "${form}: Foo");
      assert(registerError([""]) == "${form}: ");
      assert(registerError(["a-b"]) == "${form}: a-b");
      assert(registerError(["_a"]) == "${form}: _a");
      assert(registerError(["1a"]) == "${form}: 1a");
      assert(registerError(["length"]) == "length() is already a function");
      assert(registerError(["a", "a"]) == "a() is already a function");
    }
