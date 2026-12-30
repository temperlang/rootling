# Comparing values

Filters compare JSON values as RFC 9535 §2.3.5.2.2 says: numbers by
their value, strings by their Unicode scalar values, `true`, `false`,
and `null` by themselves, and arrays and objects by their contents.
Only numbers and strings are ordered; `<` between anything else, or
between different types, is false.

Each side has its navigator, as a literal is a `std/json` tree and a
query's value is the run's.

Kinds are each side's, or `kindNothing` for Nothing, which is equal
only to Nothing and less than nothing.

    /** Nothing's kind, as `ValueArg.kind` gives it: no value at all. */
    export let kindNothing = -1;

    let jsonEqual(na: JsonNavigator, a: AnyValue, nb: JsonNavigator, b: AnyValue): Boolean {
      sameValue(na, na.kind(a), a, nb, nb.kind(b), b)
    }

    let sameValue(na: JsonNavigator, ka: Int, a: AnyValue, nb: JsonNavigator, kb: Int, b: AnyValue): Boolean {
      if (isNumber(ka)) {
        isNumber(kb) && compareNumbers(na, ka, a, nb, kb, b) == 0
      } else if (ka == kindString) {
        kb == kindString && na.stringOf(a) == nb.stringOf(b)
      } else if (ka == kindArray) {
        kb == kindArray && arraysEqual(na, a, nb, b)
      } else if (ka == kindObject) {
        kb == kindObject && objectsEqual(na, a, nb, b)
      } else {
        ka == kb
      }
    }

    let isNumber(kind: Int): Boolean {
      kind == kindInteger || kind == kindFloat || kind == kindNumberText
    }

    let arraysEqual(na: JsonNavigator, a: AnyValue, nb: JsonNavigator, b: AnyValue): Boolean {
      let n = na.arrayLength(a);
      if (n != nb.arrayLength(b)) { return false; }
      for (var i = 0; i < n; i += 1) {
        if (!jsonEqual(na, na.element(a, i), nb, nb.element(b, i))) { return false; }
      }
      true
    }

Objects are equal with the same names, each with an equal value, in
any order; repeated names count by their last value, as selectors see
them.

    let objectsEqual(na: JsonNavigator, a: AnyValue, nb: JsonNavigator, b: AnyValue): Boolean {
      if (na.memberCount(a) != nb.memberCount(b)) { return false; }
      var equal = true;
      na.forEachChild(a) { name: String?, i: Int, value: AnyValue =>
        if (equal) {
          let other = nb.memberOr(b, name ?? "", nothing);
          equal = !(other is Nothing) && jsonEqual(na, value, nb, other);
        }
      }
      equal
    }

    let lessValue(na: JsonNavigator, ka: Int, a: AnyValue, nb: JsonNavigator, kb: Int, b: AnyValue): Boolean {
      if (isNumber(ka)) {
        isNumber(kb) && compareNumbers(na, ka, a, nb, kb, b) < 0
      } else {
        ka == kindString && kb == kindString && na.stringOf(a) < nb.stringOf(b)
      }
    }

## Numbers

`std/json` keeps integers that fit in 64 bits as `JsonInt32` or
`JsonInt64`, and other numbers as `JsonFloat64`, or as text
(`JsonNumericToken`) when they don't fit in a double. Comparing an
integer with a double converts neither: 2^53 + 1 isn't equal to the
double 2^53, though converting the integer to a double would make it
so. Numeric tokens compare as the doubles nearest them, infinite when
past the largest.

`compareNumbers` gives -1, 0, or 1, or 2 when a NaN (only possible in
trees a program built) makes them unordered.

    let unordered = 2;

    let compareNumbers(na: JsonNavigator, ka: Int, a: AnyValue, nb: JsonNavigator, kb: Int, b: AnyValue): Int {
      if (ka == kindInteger) {
        let i = na.integerOf(a);
        if (kb == kindInteger) {
          let j = nb.integerOf(b);
          if (i < j) { -1 } else if (i == j) { 0 } else { 1 }
        } else {
          compareIntegerToDouble(i, doubleOf(nb, kb, b))
        }
      } else if (kb == kindInteger) {
        let c = compareIntegerToDouble(nb.integerOf(b), doubleOf(na, ka, a));
        if (c == unordered) { c } else { -c }
      } else {
        compareDoubles(doubleOf(na, ka, a), doubleOf(nb, kb, b))
      }
    }

    let doubleOf(navigator: JsonNavigator, kind: Int, n: AnyValue): Float64 {
      if (kind == kindFloat) {
        navigator.floatOf(n)
      } else {
        let text = navigator.numberTextOf(n);
        text.toFloat64() orelse if (!text.isEmpty && text[String.begin] == char'-') { -Infinity } else { Infinity }
      }
    }

Temper orders doubles totally, with -0.0 before 0.0 and NaN after
everything, but RFC 9535 compares numbers by value, where -0.0 is 0, so
-0.0 becomes 0.0 before any comparison, here and below.

    let compareDoubles(x: Float64, y: Float64): Int {
      if (x == NaN || y == NaN) { return unordered; }
      let a = if (x == -0.0) { 0.0 } else { x };
      let b = if (y == -0.0) { 0.0 } else { y };
      if (a < b) { -1 } else if (a == b) { 0 } else { 1 }
    }

An integer against a double, exactly. Doubles past ±2^63 are beyond
every 64-bit integer. Otherwise the double's integer part, toward
zero, is a 64-bit integer, compared first; when that's equal, the
fraction decides.

    let twoTo63 = 9223372036854775808.0;
    let twoTo53 = 9007199254740992.0;
    let twoTo32 = 4294967296.0;
    let twoToMinus32 = 2.3283064365386963e-10;

    let compareIntegerToDouble(i: Int64, x: Float64): Int {
      if (x == NaN) { return unordered; }
      let f = if (x == -0.0) { 0.0 } else { x };
      if (f >= twoTo63) { return -1; }
      if (f < -twoTo63) { return 1; }
      let whole = truncate(f);
      if (i < whole) { return -1; }
      if (i > whole) { return 1; }
      if (f < twoTo53 && f > -twoTo53) {
        // Exact: both are doubles below 2^53 apart by less than 1.
        let fraction = f - whole.toFloat64Unsafe();
        if (fraction > 0.0) { -1 } else if (fraction < 0.0) { 1 } else { 0 }
      } else {
        0 // Doubles this large are integers.
      }
    }

`f` toward zero, for -2^63 <= f < 2^63. Below 2^53, `toInt64`
truncates exactly; above it, every double is an integer, split into
32-bit halves, each exact.

    let truncate(f: Float64): Int64 {
      if (f < twoTo53 && f > -twoTo53) {
        f.toInt64() orelse panic()
      } else {
        let high = (f * twoToMinus32).floor();
        let low = f - high * twoTo32;
        (high.toInt64() orelse panic()) * 4294967296i64 + (low.toInt64() orelse panic())
      }
    }

## Tests

Numbers compare by value: integers and doubles exactly, so 2^53 + 1,
an integer, isn't the double 2^53, which converting it to a double
would make it. -0.0 is 0.

    test("exact number comparison") {
      let big = "[9007199254740992, 9007199254740993]";
      assert(pathsOf("$[?@ == 9007199254740992.0]", big) == "$[0]");
      assert(pathsOf("$[?@ > 9007199254740992.0]", big) == "$[1]");
      assert(pathsOf("$[?@ == 9007199254740993]", big) == "$[1]");
      assert(pathsOf("$[?@ == 1]", "[1, 1.0, 1e0, 10e-1, 1.5]") == "$[0] $[1] $[2] $[3]");
      assert(pathsOf("$[?@ == 0]", "[0, -0, 0.0, -0.0, 1]") == "$[0] $[1] $[2] $[3]");
      assert(pathsOf("$[?@ == -0.0]", "[0, 1]") == "$[0]");
      assert(pathsOf("$[?@ < 2 && @ > -2]", "[-2.5, -1.5, 1.9999, 2]") == "$[1] $[2]");
      assert(pathsOf("$[?@ > 9223372036854775807]", "[9223372036854775807, 1e19]") == "$[1]");
      assert(pathsOf("$[?@ < -9223372036854775808]", "[-9223372036854775808, -1e19]") == "$[1]");
      assert(pathsOf("$[?@ > 1e300]", "[1e400, 1]") == "$[0]");
    }

Strings compare by code point, so an astral character sorts after
every character in the Basic Multilingual Plane, unlike UTF-16 order.

    test("string order by code point") {
      assert(run("$[?@ > '\u{FFFF}']", "[\"\u{FFFF}\", \"\u{10000}\", \"\u{E000}\"]") == "[\"\u{10000}\"] $[1]");
    }
