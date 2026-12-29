# Parsing

The parser follows RFC 9535's grammar (its ABNF, collected in §A)
closely, by recursive descent over the query's code points, and checks
well-typedness (§2.4.3) as it goes, so a query that compiles is valid.
It throws a `JsonPathError` at the first error, with a message and the
offset, in code points.

    let {
      JsonSyntaxTree, JsonString, JsonBoolean, JsonNull,
      JsonInt32, JsonInt64, JsonFloat64, JsonNumericToken,
    } = import("std/json");

I-JSON's exact integers, which index and slice bounds must be within
(§2.1).

    let maxExactInteger = 9007199254740991i64;

    class Parser {
      private codePoints: List<Int>;
      private functions: List<JsonPathFunction>;
      private var pos: Int;

      public constructor(query: String, functions: List<JsonPathFunction>) {
        let codePoints = new ListBuilder<Int>();
        query.forEach { c: Int => codePoints.add(c); };
        this.codePoints = codePoints.toList();
        this.functions = functions;
        this.pos = 0;
      }

The error at `at`, for `throw fail(...)`.

      private fail(message: String, at: Int): JsonPathError {
        new JsonPathError(message, at)
      }

      private peek(): Int { codePoints.getOr(pos, -1) }

      private peekAt(offset: Int): Int { codePoints.getOr(pos + offset, -1) }

      private skipBlanks(): Void {
        while (isBlank(peek())) { pos += 1; }
      }

      private expect(c: Int, what: String): Void throws JsonPathError {
        if (peek() != c) { throw fail("expected ${what}", pos); }
        pos += 1;
      }

## Queries

`jsonpath-query = root-identifier segments`, with nothing around it,
not even blanks.

      public parseQuery(): PathQuery throws JsonPathError {
        if (peek() != char'$') { throw fail("expected $ to start the query", pos); }
        pos += 1;
        let query = try parseSegments(true);
        if (pos < codePoints.length) { throw fail(unexpected(), pos); }
        query
      }

      private unexpected(): String {
        let c = peek();
        if (c < 0) {
          "unexpected end of query"
        } else {
          "unexpected ${describe(c)}"
        }
      }

`segments = *(S segment)`: blanks are allowed before each segment, but
blanks not followed by one belong to whatever comes next.

      private parseSegments(absolute: Boolean): PathQuery throws JsonPathError {
        let segments = new ListBuilder<Segment>();
        while (true) {
          let before = pos;
          skipBlanks();
          let c = peek();
          if (c == char'[') {
            segments.add(try parseBracketed(false));
          } else if (c == char'.' && peekAt(1) == char'.') {
            pos += 2;
            let d = peek();
            if (d == char'[') {
              segments.add(try parseBracketed(true));
            } else if (d == char'*') {
              pos += 1;
              segments.add(new Segment(true, [new WildcardSelector()], false));
            } else if (isNameFirst(d)) {
              segments.add(new Segment(true, [new NameSelector(parseShorthand())], false));
            } else {
              throw fail("expected a name, *, or [ after ..", pos);
            }
          } else if (c == char'.') {
            pos += 1;
            let d = peek();
            if (d == char'*') {
              pos += 1;
              segments.add(new Segment(false, [new WildcardSelector()], false));
            } else if (isNameFirst(d)) {
              segments.add(new Segment(false, [new NameSelector(parseShorthand())], true));
            } else {
              throw fail("expected a name or * after .", pos);
            }
          } else {
            pos = before;
            break;
          }
        }
        new PathQuery(absolute, segments.toList())
      }

      private parseShorthand(): String {
        let start = pos;
        while (isNameChar(peek())) { pos += 1; }
        stringOf(start, pos)
      }

      private stringOf(start: Int, end: Int): String {
        String.fromCodePoints(codePoints.slice(start, end)) orelse panic()
      }

`bracketed-selection = "[" S selector *(S "," S selector) S "]"`. It's
singular when it's one name or index with no blanks inside.

      private parseBracketed(descendant: Boolean): Segment throws JsonPathError {
        let open = pos;
        pos += 1;
        let selectors = new ListBuilder<Selector>();
        skipBlanks();
        selectors.add(try parseSelector());
        while (true) {
          skipBlanks();
          if (peek() == char',') {
            pos += 1;
            skipBlanks();
            selectors.add(try parseSelector());
          } else {
            break;
          }
        }
        if (peek() != char']') {
          throw fail(if (peek() < 0) { "expected ] to close the [ at ${open.toString()}" } else { "expected , or ]" }, pos);
        }
        pos += 1;
        let only = selectors.length == 1 && (selectors[0] is NameSelector || selectors[0] is IndexSelector);
        // Blanks, if any, make the segment longer than its parts.
        let tight = !descendant && only && pos - open == 2 + selectorWidth;
        new Segment(descendant, selectors.toList(), tight)
      }

The width of the last selector parsed, in code points, to tell a
singular segment from one with blanks.

      private var selectorWidth: Int = 0;

      private parseSelector(): Selector throws JsonPathError {
        let start = pos;
        let c = peek();
        let selector = if (c == char'\'' || c == char'"') {
          new NameSelector(try parseString())
        } else if (c == char'*') {
          pos += 1;
          new WildcardSelector()
        } else if (c == char'?') {
          pos += 1;
          skipBlanks();
          new FilterSelector(try toLogical(try parseOr()))
        } else if (c == char':' || c == char'-' || isDigit(c)) {
          try parseIndexOrSlice()
        } else {
          throw fail(if (c < 0) { "unexpected end of query" } else { "expected a selector" }, pos);
        };
        selectorWidth = pos - start;
        selector
      }

`slice-selector = [start S] ":" S [end S] [":" [S step]]`, and an
index is a lone `int`.

      private parseIndexOrSlice(): Selector throws JsonPathError {
        let start = try parseOptionalInt();
        skipBlanks();
        if (peek() != char':') {
          if (start == null) { throw fail("expected a selector", pos); }
          return new IndexSelector(start as Int64 orelse panic());
        }
        pos += 1;
        skipBlanks();
        let end = try parseOptionalInt();
        skipBlanks();
        var step: Int64 = 1i64;
        if (peek() == char':') {
          pos += 1;
          skipBlanks();
          step = try parseOptionalInt() ?? 1i64;
        }
        new SliceSelector(start, end, step)
      }

`int = "0" / (["-"] DIGIT1 *DIGIT)`, within ±(2^53 − 1); no `-0`, no
leading zeros.

      private parseOptionalInt(): Int64? throws JsonPathError {
        let c = peek();
        if (c != char'-' && !isDigit(c)) { return null; }
        let start = pos;
        let negative = c == char'-';
        if (negative) { pos += 1; }
        let first = peek();
        if (!isDigit(first)) { throw fail("expected a digit", pos); }
        if (first == char'0' && (negative || isDigit(peekAt(1)))) {
          throw fail(if (negative) { "-0 isn't an integer here" } else { "leading zeros aren't allowed" }, start);
        }
        var value = 0i64;
        while (isDigit(peek())) {
          value = value * 10i64 + (peek() - char'0').toInt64();
          if (value > maxExactInteger) {
            throw fail("integer out of range: beyond ±(2^53 − 1)", start);
          }
          pos += 1;
        }
        if (negative) { -value } else { value }
      }

## Strings

`string-literal`: in double or single quotes, with JSON's escapes, and
`\'` in single quotes. Control characters must be escaped, and
`\u` escapes must not leave a surrogate unpaired.

      private parseString(): String throws JsonPathError {
        let quote = peek();
        let open = pos;
        pos += 1;
        let out = new StringBuilder();
        while (true) {
          let c = peek();
          if (c < 0) { throw fail("unclosed string", open); }
          if (c == quote) { break; }
          if (c < 0x20) { throw fail("control characters must be escaped in strings", pos); }
          if (c == char'\\') {
            let escapeAt = pos;
            pos += 1;
            let e = peek();
            let simple = simpleEscape(e, quote);
            if (simple >= 0) {
              pos += 1;
              out.appendCodePoint(simple) orelse panic();
            } else if (e == char'u') {
              pos += 1;
              let unit = try parseHex4(escapeAt);
              if (0xDC00 <= unit && unit <= 0xDFFF) {
                throw fail("unpaired surrogate in \\u escape", escapeAt);
              } else if (0xD800 <= unit && unit <= 0xDBFF) {
                if (peek() != char'\\' || peekAt(1) != char'u') {
                  throw fail("unpaired surrogate in \\u escape", escapeAt);
                }
                pos += 2;
                let low = try parseHex4(escapeAt);
                if (low < 0xDC00 || low > 0xDFFF) { throw fail("unpaired surrogate in \\u escape", escapeAt); }
                out.appendCodePoint(0x10000 + (unit - 0xD800) * 0x400 + (low - 0xDC00)) orelse panic();
              } else {
                out.appendCodePoint(unit) orelse panic();
              }
            } else {
              throw fail("invalid escape", escapeAt);
            }
          } else {
            out.appendCodePoint(c) orelse panic();
            pos += 1;
          }
        }
        pos += 1;
        out.toString()
      }

      private parseHex4(escapeAt: Int): Int throws JsonPathError {
        var value = 0;
        for (var k = 0; k < 4; k += 1) {
          let digit = hexValue(peek());
          if (digit < 0) { throw fail("expected 4 hex digits in \\u escape", escapeAt); }
          value = value * 16 + digit;
          pos += 1;
        }
        value
      }

## Filter expressions

The grammar's expressions, from loosest to tightest: `||`, `&&`, then
basic expressions, which are parenthesized, negated, comparisons, or
tests. Operands come back as `Operand`s, not yet typed, since what a
query or function call may be depends on where it's used: a test, a
side of a comparison, or a function's argument.

      private parseOr(): Operand throws JsonPathError {
        var left = try parseAnd();
        while (true) {
          let before = pos;
          skipBlanks();
          if (peek() == char'|' && peekAt(1) == char'|') {
            pos += 2;
            skipBlanks();
            let right = try parseAnd();
            left = new LogicalOperand(left.at, new OrExpr(try toLogical(left), try toLogical(right)));
          } else {
            pos = before;
            break;
          }
        }
        left
      }

      private parseAnd(): Operand throws JsonPathError {
        var left = try parseBasic();
        while (true) {
          let before = pos;
          skipBlanks();
          if (peek() == char'&' && peekAt(1) == char'&') {
            pos += 2;
            skipBlanks();
            let right = try parseBasic();
            left = new LogicalOperand(left.at, new AndExpr(try toLogical(left), try toLogical(right)));
          } else {
            pos = before;
            break;
          }
        }
        left
      }

`paren-expr = [logical-not-op S] "(" S logical-expr S ")"`,
`test-expr = [logical-not-op S] (filter-query / function-expr)`, and
`comparison-expr = comparable S comparison-op S comparable`.

      private parseBasic(): Operand throws JsonPathError {
        let at = pos;
        if (peek() == char'!') {
          pos += 1;
          skipBlanks();
          if (peek() == char'(') {
            return new LogicalOperand(at, new NotExpr(try parseParen()));
          }
          let operand = try parsePrimary();
          if (operand is LiteralOperand) { throw fail("! needs a query, a function, or parentheses", operand.at); }
          return new LogicalOperand(at, new NotExpr(try toLogical(operand)));
        }
        if (peek() == char'(') {
          return new LogicalOperand(at, try parseParen());
        }
        let left = try parsePrimary();
        let before = pos;
        skipBlanks();
        let op = parseComparisonOp();
        if (op < 0) {
          pos = before;
          return left;
        }
        skipBlanks();
        let right = try parsePrimary();
        new LogicalOperand(at, new CompareExpr(op, try toComparable(left), try toComparable(right)))
      }

      private parseParen(): LogicalExpr throws JsonPathError {
        let open = pos;
        pos += 1;
        skipBlanks();
        let inner = try toLogical(try parseOr());
        skipBlanks();
        if (peek() != char')') {
          throw fail(if (peek() < 0) { "expected ) to close the ( at ${open.toString()}" } else { "expected )" }, pos);
        }
        pos += 1;
        inner
      }

      private parseComparisonOp(): Int {
        let c = peek();
        let d = peekAt(1);
        if (c == char'=' && d == char'=') {
          pos += 2;
          opEq
        } else if (c == char'!' && d == char'=') {
          pos += 2;
          opNe
        } else if (c == char'<') {
          if (d == char'=') { pos += 2; opLe } else { pos += 1; opLt }
        } else if (c == char'>') {
          if (d == char'=') { pos += 2; opGe } else { pos += 1; opGt }
        } else {
          -1
        }
      }

A primary is a literal, a query, or a function call.

      private parsePrimary(): Operand throws JsonPathError {
        let at = pos;
        let c = peek();
        if (c == char'@' || c == char'$') {
          pos += 1;
          new QueryOperand(at, try parseSegments(c == char'$'))
        } else if (c == char'\'' || c == char'"') {
          new LiteralOperand(at, new JsonString(try parseString()))
        } else if (c == char'-' || isDigit(c)) {
          new LiteralOperand(at, try parseNumber())
        } else if (isLowerAlpha(c)) {
          while (isFunctionNameChar(peek())) { pos += 1; }
          let name = stringOf(at, pos);
          if (peek() == char'(') {
            new CallOperand(at, try parseCall(name, at))
          } else if (name == "true") {
            new LiteralOperand(at, new JsonBoolean(true))
          } else if (name == "false") {
            new LiteralOperand(at, new JsonBoolean(false))
          } else if (name == "null") {
            new LiteralOperand(at, new JsonNull())
          } else {
            throw fail("unknown name ${name}; literals are true, false, and null, and functions need ()", at);
          }
        } else {
          throw fail(if (c < 0) { "unexpected end of query" } else { "expected a query, literal, or function" }, pos);
        }
      }

`number = (int / "-0") [ frac ] [ exp ]`. Integers that fit in 64 bits
stay integers; others are doubles, or text when too large for one, as
`std/json` reads numbers.

      private parseNumber(): JsonSyntaxTree throws JsonPathError {
        let start = pos;
        if (peek() == char'-') { pos += 1; }
        let first = peek();
        if (!isDigit(first)) { throw fail("expected a digit", pos); }
        pos += 1;
        if (first == char'0') {
          if (isDigit(peek())) { throw fail("leading zeros aren't allowed", start); }
        } else {
          while (isDigit(peek())) { pos += 1; }
        }
        var integer = true;
        if (peek() == char'.') {
          integer = false;
          pos += 1;
          if (!isDigit(peek())) { throw fail("expected a digit after .", pos); }
          while (isDigit(peek())) { pos += 1; }
        }
        if (peek() == char'e' || peek() == char'E') {
          integer = false;
          pos += 1;
          if (peek() == char'+' || peek() == char'-') { pos += 1; }
          if (!isDigit(peek())) { throw fail("expected a digit in the exponent", pos); }
          while (isDigit(peek())) { pos += 1; }
        }
        let text = stringOf(start, pos);
        if (integer) {
          let parsed = text.toInt64() orelse null;
          if (parsed != null) {
            // Typed first: Java casts a smart-cast Int64? (a Long) with
            // `(int)`, which javac rejects.
            let value: Int64 = parsed;
            return if (-0x8000_0000_i64 <= value && value <= 0x7fff_ffff_i64) {
              new JsonInt32(value.toInt32Unsafe())
            } else {
              new JsonInt64(value)
            };
          }
        }
        let double = text.toFloat64() orelse null;
        if (double != null && double != Infinity && double != -Infinity) {
          new JsonFloat64(double)
        } else {
          new JsonNumericToken(text)
        }
      }

`function-expr = function-name "(" S [function-argument *(S "," S
function-argument)] S ")"`. The function must exist, and take as many
arguments as given, each of its parameter's type.

      private parseCall(name: String, at: Int): FunctionCall throws JsonPathError {
        var function: JsonPathFunction? = null;
        for (let f of functions) {
          if (f.name == name) { function = f; }
        }
        if (function == null) { throw fail("unknown function ${name}", at); }
        let f = function as JsonPathFunction orelse panic();
        pos += 1;
        skipBlanks();
        let operands = new ListBuilder<Operand>();
        if (peek() != char')') {
          operands.add(try parseOr());
          while (true) {
            skipBlanks();
            if (peek() != char',') { break; }
            pos += 1;
            skipBlanks();
            operands.add(try parseOr());
          }
          skipBlanks();
        }
        if (peek() != char')') {
          throw fail(if (peek() < 0) { "expected ) to close ${name}(" } else { "expected , or )" }, pos);
        }
        pos += 1;
        let parameters = f.parameters;
        if (operands.length != parameters.length) {
          let n = parameters.length;
          throw fail("${name}() takes ${n.toString()} argument${if (n == 1) { "" } else { "s" }}, not ${operands.length.toString()}", at);
        }
        let arguments = new ListBuilder<ArgumentExpr>();
        let literals = new ListBuilder<JsonSyntaxTree?>();
        for (var i = 0; i < operands.length; i += 1) {
          let operand = operands[i];
          arguments.add(try toArgument(operand, parameters[i], name));
          literals.add(if (operand is LiteralOperand) { operand.value } else { null });
        }
        // `match` and `search` compile a literal pattern once, here. The
        // result type is read once too, so a call keeps the type it was
        // checked with.
        let called = if (f is MatchFunction) { f.forCall(literals.toList()) } else { f };
        new FunctionCall(called, name, f.result, arguments.toList())
      }

## Types

Where each kind of operand may go (§2.4.3): a test takes a query, a
logical expression, or a function giving a logical value or nodes; a
comparison takes a literal, a singular query, or a function giving a
value; and a function's argument depends on its parameter's type.

      private toLogical(operand: Operand): LogicalExpr throws JsonPathError {
        when (operand) {
          is LogicalOperand -> operand.expr;
          is QueryOperand -> new ExistsExpr(operand.query);
          is CallOperand -> do {
            let result = operand.call.result;
            if (result == FunctionType.value) {
              throw fail("${operand.call.name}() gives a value, not true or false; compare it", operand.at);
            }
            new FunctionTest(operand.call, result == FunctionType.nodes)
          }
          else -> do {
            throw fail("a literal can't be a test; compare it with something", operand.at);
          }
        }
      }

      private toComparable(operand: Operand): ValueExpr throws JsonPathError {
        when (operand) {
          is LiteralOperand -> new LiteralValue(operand.value);
          is QueryOperand -> do {
            if (!operand.query.singular) {
              throw fail("only singular queries, of names and indices without blanks, can be compared", operand.at);
            }
            new QueryValue(operand.query)
          }
          is CallOperand -> do {
            let call = operand.call;
            if (call.result != FunctionType.value) {
              throw fail("${call.name}() gives ${typeName(call.result)}, which can't be compared", operand.at);
            }
            new FunctionValue(operand.call)
          }
          else -> do {
            throw fail("a logical expression can't be compared", operand.at);
          }
        }
      }

      private toArgument(operand: Operand, type: FunctionType, name: String): ArgumentExpr throws JsonPathError {
        if (type == FunctionType.value) {
          if (operand is QueryOperand && !operand.query.singular) {
            throw fail("${name}() needs a value here, so a singular query", operand.at);
          }
          if (operand is LogicalOperand) {
            throw fail("${name}() needs a value here, not a logical expression", operand.at);
          }
          if (operand is CallOperand && operand.call.result != FunctionType.value) {
            throw fail("${name}() needs a value here, but ${operand.call.name}() gives ${typeName(operand.call.result)}", operand.at);
          }
          new ValueArgument(try toComparable(operand))
        } else if (type == FunctionType.logical) {
          if (operand is LiteralOperand) {
            throw fail("${name}() needs a logical value here, not a literal", operand.at);
          }
          if (operand is CallOperand && operand.call.result == FunctionType.value) {
            throw fail("${name}() needs a logical value here, but ${operand.call.name}() gives a value", operand.at);
          }
          new LogicalArgument(try toLogical(operand))
        } else if (operand is QueryOperand) {
          new NodesArgument(operand.query)
        } else if (operand is CallOperand && operand.call.result == FunctionType.nodes) {
          new CallArgument(operand.call)
        } else {
          throw fail("${name}() needs nodes here: a query", operand.at);
        }
      }
    }

An operand as parsed, with its offset for errors.

    sealed interface Operand {
      public get at(): Int;
    }

    class LiteralOperand(public at: Int, public value: JsonSyntaxTree) extends Operand {}

    class QueryOperand(public at: Int, public query: PathQuery) extends Operand {}

    class CallOperand(public at: Int, public call: FunctionCall) extends Operand {}

    class LogicalOperand(public at: Int, public expr: LogicalExpr) extends Operand {}

## Characters

`B = %x20 / %x09 / %x0A / %x0D`.

    let isBlank(c: Int): Boolean {
      c == 0x20 || c == 0x09 || c == 0x0A || c == 0x0D
    }

    let isDigit(c: Int): Boolean { char'0' <= c && c <= char'9' }

    let isLowerAlpha(c: Int): Boolean { char'a' <= c && c <= char'z' }

    let isAlpha(c: Int): Boolean { isLowerAlpha(c) || (char'A' <= c && c <= char'Z') }

`name-first = ALPHA / "_" / %x80-D7FF / %xE000-10FFFF` and
`name-char = name-first / DIGIT`.

    let isNameFirst(c: Int): Boolean {
      isAlpha(c) || c == char'_' || (0x80 <= c && c <= 0xD7FF) || (0xE000 <= c && c <= 0x10FFFF)
    }

    let isNameChar(c: Int): Boolean { isNameFirst(c) || isDigit(c) }

`function-name-char = LCALPHA / "_" / DIGIT`.

    let isFunctionNameChar(c: Int): Boolean { isLowerAlpha(c) || c == char'_' || isDigit(c) }

`escapable`: the code point an escape's letter stands for, or -1.
Each kind of quote escapes only itself.

    let simpleEscape(e: Int, quote: Int): Int {
      if (e == char'b') {
        0x08
      } else if (e == char'f') {
        0x0C
      } else if (e == char'n') {
        0x0A
      } else if (e == char'r') {
        0x0D
      } else if (e == char't') {
        0x09
      } else if (e == char'/' || e == char'\\' || e == quote) {
        e
      } else {
        -1
      }
    }

    let hexValue(c: Int): Int {
      if (isDigit(c)) {
        c - char'0'
      } else if (char'a' <= c && c <= char'f') {
        c - char'a' + 10
      } else if (char'A' <= c && c <= char'F') {
        c - char'A' + 10
      } else {
        -1
      }
    }

    let describe(c: Int): String {
      if (0x21 <= c && c <= 0x7E) {
        "'${String.fromCodePoint(c) orelse ""}'"
      } else {
        "U+${c.toString(16)}"
      }
    }

## Tests

Offsets count code points, so an astral character before an error
counts once.

    test("error messages and offsets") {
      assert(errorOf("a") == "expected $ to start the query at 0");
      assert(errorOf("$ ") == "unexpected U+20 at 1");
      assert(errorOf("$.a.") == "expected a name or * after . at 4");
      assert(errorOf("$['\u{1F600}'.b]") == "expected , or ] at 5");
      assert(errorOf("$[01]") == "leading zeros aren't allowed at 2");
      assert(errorOf("$[-0]") == "-0 isn't an integer here at 2");
      assert(errorOf("$[9007199254740992]") == "integer out of range: beyond ±(2^53 − 1) at 2");
      assert(errorOf("$[?@.a == @.*]") == "only singular queries, of names and indices without blanks, can be compared at 10");
      assert(errorOf("$[?count(@.a)]") == "count() gives a value, not true or false; compare it at 3");
      assert(errorOf("$[?length(@.*) == 1]") == "length() needs a value here, so a singular query at 10");
      assert(errorOf("$[?count(1) == 1]") == "count() needs nodes here: a query at 9");
      assert(errorOf("$[?foo(@)]") == "unknown function foo at 3");
      assert(errorOf("$[?length(@, @) == 1]") == "length() takes 1 argument, not 2 at 3");
      assert(errorOf("$[?true]") == "a literal can't be a test; compare it with something at 3");
      assert(errorOf("$['\\x']") == "invalid escape at 3");
      assert(errorOf("$['\\uD800']") == "unpaired surrogate in \\u escape at 3");
    }
