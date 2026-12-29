# JSON Pointer

A JSON Pointer ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901))
names one value in a document by its reference tokens, member names or
array indices, each after a `/`: `/store/book/0`. JSONPath finds
values; a pointer is how other standards (JSON Patch, JSON Schema,
OpenAPI) refer to one, and any normalized path converts to one
(RFC 9535 Appendix C).

    let { JsonSyntaxTree, JsonObject, JsonArray, parseJson } = import("std/json");

`JsonPointer.parse` throws a `JsonPointerError` for text that isn't a
pointer, saying why, at an offset in code points, as `JsonPathError`
does.

    export class JsonPointerError(
      public message: String,
      public offset: Int,
    ) extends RootlingError {
      public toString(): String { "${message} at ${offset.toString()}" }
    }

    export class JsonPointer(
      /** The reference tokens, unescaped: `/a~1b` has the one token `a/b`. */
      public tokens: List<String>,
    ) {
      /** Parses a pointer, or throws why and where it isn't one. */
      public static parse(text: String): JsonPointer throws JsonPointerError {
        let codePoints = new ListBuilder<Int>();
        text.forEach { c: Int => codePoints.add(c); };
        try pointerOf(codePoints.toList(), null)
      }

      /** Parses a URI fragment, `#` then a pointer, percent-encoded. */
      public static parseFragment(fragment: String): JsonPointer throws JsonPointerError {
        try parseFragmentText(fragment)
      }

      /** The value the pointer names in `document`, or null if there's none. */
      public resolve(document: JsonSyntaxTree): JsonSyntaxTree? {
        var value = document;
        for (let token of tokens) {
          let child = childOf(value, token);
          if (child == null) { return null; }
          value = child;
        }
        value
      }

      /** The pointer, `~` and `/` in tokens escaped as `~0` and `~1`. */
      public toString(): String {
        let out = new StringBuilder();
        for (let token of tokens) {
          out.append("/");
          token.forEach { c: Int =>
            if (c == char'~') {
              out.append("~0");
            } else if (c == char'/') {
              out.append("~1");
            } else {
              out.appendCodePoint(c) orelse panic();
            }
          };
        }
        out.toString()
      }

      /** The pointer as a URI fragment, `#` then the pointer, percent-encoded. */
      public toFragment(): String {
        let out = new StringBuilder();
        out.append("#");
        toString().forEach { c: Int => appendFragmentChar(c, out); };
        out.toString()
      }
    }

### Parsing

`json-pointer = *( "/" reference-token )`, where a token has `~0` for
`~` and `~1` for `/`, and any other `~` is an error (§3). Each code
point's offset in the text, for errors, is its index, or for a
fragment where it came from.

    let pointerOf(codePoints: List<Int>, offsets: List<Int>?): JsonPointer throws JsonPointerError {
      let at(i: Int): Int { if (offsets == null) { i } else { offsets[i] } }
      let tokens = new ListBuilder<String>();
      if (codePoints.isEmpty) { return new JsonPointer([]); }
      if (codePoints[0] != char'/') {
        throw new JsonPointerError("a pointer must be empty or start with /", at(0));
      }
      let token = new StringBuilder();
      var i = 1;
      while (i < codePoints.length) {
        let c = codePoints[i];
        if (c == char'/') {
          tokens.add(token.toString());
          token.clear();
        } else if (c == char'~') {
          let next = codePoints.getOr(i + 1, -1);
          if (next == char'0') {
            token.append("~");
          } else if (next == char'1') {
            token.append("/");
          } else {
            throw new JsonPointerError("~ must be followed by 0 or 1", at(i));
          }
          i += 1;
        } else {
          token.appendCodePoint(c) orelse panic();
        }
        i += 1;
      }
      tokens.add(token.toString());
      new JsonPointer(tokens.toList())
    }

A fragment (§6) is `#` then the pointer's UTF-8, with `%XX` for each
byte RFC 3986's fragment rule doesn't allow as it is. Decoding checks
the UTF-8: no overlong forms, surrogates, or code points past
U+10FFFF.

    let parseFragmentText(fragment: String): JsonPointer throws JsonPointerError {
      let codePoints = new ListBuilder<Int>();
      fragment.forEach { c: Int => codePoints.add(c); };
      let text = codePoints.toList();
      if (text.getOr(0, -1) != char'#') {
        throw new JsonPointerError("a fragment must start with #", 0);
      }
      let decoded = new ListBuilder<Int>();
      let offsets = new ListBuilder<Int>();
      var i = 1;
      while (i < text.length) {
        let c = text[i];
        let start = i;
        if (c == char'%') {
          let first = try percentByte(text, i);
          i += 3;
          let more = if (first < 0x80) { 0 } else if (first < 0xC2) { -1 } else if (first < 0xE0) { 1 } else if (first < 0xF0) { 2 } else if (first < 0xF5) { 3 } else { -1 };
          if (more < 0) { throw new JsonPointerError("invalid UTF-8", start); }
          var codePoint = if (more == 0) { first } else if (more == 1) { first & 0x1F } else if (more == 2) { first & 0x0F } else { first & 0x07 };
          for (var k = 0; k < more; k += 1) {
            if (text.getOr(i, -1) != char'%') { throw new JsonPointerError("invalid UTF-8", start); }
            let byte = try percentByte(text, i);
            if ((byte & 0xC0) != 0x80) { throw new JsonPointerError("invalid UTF-8", start); }
            codePoint = (codePoint << 6) | (byte & 0x3F);
            i += 3;
          }
          let least = if (more == 2) { 0x800 } else if (more == 3) { 0x10000 } else { 0 };
          if (codePoint < least || (0xD800 <= codePoint && codePoint <= 0xDFFF) || codePoint > 0x10FFFF) {
            throw new JsonPointerError("invalid UTF-8", start);
          }
          decoded.add(codePoint);
        } else if (isFragmentChar(c)) {
          decoded.add(c);
          i += 1;
        } else {
          throw new JsonPointerError("U+${c.toString(16)} must be percent-encoded in a fragment", i);
        }
        offsets.add(start);
      }
      try pointerOf(decoded.toList(), offsets.toList())
    }

    let percentByte(text: List<Int>, i: Int): Int throws JsonPointerError {
      let high = hexDigit(text.getOr(i + 1, -1));
      let low = hexDigit(text.getOr(i + 2, -1));
      if (high < 0 || low < 0) { throw new JsonPointerError("% needs two hex digits", i); }
      high * 16 + low
    }

    let hexDigit(c: Int): Int {
      if (char'0' <= c && c <= char'9') {
        c - char'0'
      } else if (char'a' <= c && c <= char'f') {
        c - char'a' + 10
      } else if (char'A' <= c && c <= char'F') {
        c - char'A' + 10
      } else {
        -1
      }
    }

RFC 3986's `fragment = *( pchar / "/" / "?" )`, as it is:
unreserved characters (letters, digits, `-._~`), sub-delimiters
(`!$&'()*+,;=`), `:`, `@`, `/`, and `?`.

    let isFragmentChar(c: Int): Boolean {
      (char'a' <= c && c <= char'z') || (char'A' <= c && c <= char'Z') || (char'0' <= c && c <= char'9') ||
        fragmentPunctuation.indexOf(String.fromCodePoint(c) orelse "") is StringIndex
    }

    let fragmentPunctuation = "-._~!$&'()*+,;=:@/?";

    let appendFragmentChar(c: Int, out: StringBuilder): Void {
      if (isFragmentChar(c)) {
        out.appendCodePoint(c) orelse panic();
      } else if (c < 0x80) {
        appendPercent(c, out);
      } else if (c < 0x800) {
        appendPercent(0xC0 | (c >> 6), out);
        appendPercent(0x80 | (c & 0x3F), out);
      } else if (c < 0x10000) {
        appendPercent(0xE0 | (c >> 12), out);
        appendPercent(0x80 | ((c >> 6) & 0x3F), out);
        appendPercent(0x80 | (c & 0x3F), out);
      } else {
        appendPercent(0xF0 | (c >> 18), out);
        appendPercent(0x80 | ((c >> 12) & 0x3F), out);
        appendPercent(0x80 | ((c >> 6) & 0x3F), out);
        appendPercent(0x80 | (c & 0x3F), out);
      }
    }

    let appendPercent(byte: Int, out: StringBuilder): Void {
      out.append("%");
      out.append(upperHexDigits[byte >> 4]);
      out.append(upperHexDigits[byte & 0xF]);
    }

    let upperHexDigits = [
      "0", "1", "2", "3", "4", "5", "6", "7",
      "8", "9", "A", "B", "C", "D", "E", "F",
    ];

### Resolving

A token names an object's member, or an array's element when it's an
`array-index`: `0`, or digits without a leading zero. `-`, the element
after the last, never exists (§4). A member name that's repeated names
nothing, as §4 says, though JSONPath's selectors see the last.

    let childOf(value: JsonSyntaxTree, token: String): JsonSyntaxTree? {
      if (value is JsonObject) {
        let members = value.properties.getOr(token, []);
        if (members.length == 1) { members[0] } else { null }
      } else if (value is JsonArray) {
        let i = arrayIndexOf(token, value.elements.length);
        if (i >= 0) { value.elements[i] } else { null }
      } else {
        null
      }
    }

The index a token names in an array of `length`, or -1.

    let arrayIndexOf(token: String, length: Int): Int {
      var index = 0;
      var digits = 0;
      var leadingZero = false;
      for (var i = String.begin; token.hasIndex(i); i = token.next(i)) {
        let c = token[i];
        if (c < char'0' || c > char'9' || leadingZero) { return -1; }
        leadingZero = digits == 0 && c == char'0';
        index = index * 10 + (c - char'0');
        // Past the end already, so stop before the index could overflow.
        if (index >= length) { return -1; }
        digits += 1;
      }
      if (digits == 0) { -1 } else { index }
    }

## Tests

RFC 6901's own examples, its document and the values its pointers
name, as JSON strings (§5) and URI fragments (§6). Each also formats
back to the same text.

    let rfc6901Document(): JsonSyntaxTree {
      parseJson(
        "{\"foo\": [\"bar\", \"baz\"], \"\": 0, \"a/b\": 1, \"c%d\": 2, \"e^f\": 3, \"g|h\": 4, \"i\\\\j\": 5, \"k\\\"l\": 6, \" \": 7, \"m~n\": 8}"
      ) orelse panic()
    }

    let rfc6901Values = [
      "", "[\"bar\",\"baz\"]", "\"bar\"", "0", "1", "2", "3", "4", "5", "6", "7", "8",
    ];

    let pointerValue(pointer: JsonPointer, document: JsonSyntaxTree): String {
      let value = pointer.resolve(document);
      if (value == null) { "missing" } else { jsonText(value) }
    }

    test("RFC 6901 section 5: JSON strings") {
      let document = rfc6901Document();
      let pointers = [
        "", "/foo", "/foo/0", "/", "/a~1b", "/c%d", "/e^f", "/g|h",
        "/i\\j", "/k\"l", "/ ", "/m~0n",
      ];
      for (var i = 0; i < pointers.length; i += 1) {
        let pointer = JsonPointer.parse(pointers[i]) orelse panic();
        let expected = if (i == 0) { jsonText(document) } else { rfc6901Values[i] };
        assert(pointerValue(pointer, document) == expected) { pointers[i] };
        assert(pointer.toString() == pointers[i]) { pointers[i] };
      }
    }

    test("RFC 6901 section 6: URI fragments") {
      let document = rfc6901Document();
      let fragments = [
        "#", "#/foo", "#/foo/0", "#/", "#/a~1b", "#/c%25d", "#/e%5Ef", "#/g%7Ch",
        "#/i%5Cj", "#/k%22l", "#/%20", "#/m~0n",
      ];
      for (var i = 0; i < fragments.length; i += 1) {
        let pointer = JsonPointer.parseFragment(fragments[i]) orelse panic();
        let expected = if (i == 0) { jsonText(document) } else { rfc6901Values[i] };
        assert(pointerValue(pointer, document) == expected) { fragments[i] };
        assert(pointer.toFragment() == fragments[i]) { fragments[i] };
      }
    }

Tokens unescape `~1` before `~0`, so `~01` is `~1`, not `/` (§4), and
format the other way.

    test("escapes") {
      let pointer = JsonPointer.parse("/~01/a~1~0b/") orelse panic();
      assert(pointer.tokens.join("|") { t => t } == "~1|a/~b|");
      assert(pointer.toString() == "/~01/a~1~0b/");
      assert(new JsonPointer(["a/b", "~", ""]).toString() == "/a~1b/~0/");
      assert(new JsonPointer([]).toString() == "");
    }

Fragments percent-encode UTF-8, in uppercase hex, everything but what
RFC 3986's fragment allows as it is: letters, digits, `-._~`,
`!$&'()*+,;=`, `:`, `@`, `/`, and `?`. Parsing accepts either case,
and `%7E` is `~`, still an escape.

    test("fragments encode UTF-8") {
      let pointer = new JsonPointer(["\u{E9}\u{1F600}", "a b%", "-._~!$&'()*+,;=:@?", "[]{}#"]);
      let fragment = "#/%C3%A9%F0%9F%98%80/a%20b%25/-._~0!$&'()*+,;=:@?/%5B%5D%7B%7D%23";
      assert(pointer.toFragment() == fragment);
      let parsed = JsonPointer.parseFragment(fragment) orelse panic();
      assert(parsed.tokens.join("|") { t => t } == pointer.tokens.join("|") { t => t });
      let lower = JsonPointer.parseFragment("#/%c3%a9/%7E1") orelse panic();
      assert(lower.tokens.join("|") { t => t } == "\u{E9}|/");
    }

    let pointerError(text: String): String {
      do { JsonPointer.parse(text); panic() } catch (e) { e.toString() }
    }

    let fragmentError(text: String): String {
      do { JsonPointer.parseFragment(text); panic() } catch (e) { e.toString() }
    }

Bad pointers and fragments throw, with offsets in code points of the
text given, so a fragment's are where its `%` escapes are.

    test("parse errors") {
      assert(pointerError("a") == "a pointer must be empty or start with / at 0");
      assert(pointerError("/a~") == "~ must be followed by 0 or 1 at 2");
      assert(pointerError("/\u{1F600}~2") == "~ must be followed by 0 or 1 at 2");
      assert(fragmentError("/a") == "a fragment must start with # at 0");
      assert(fragmentError("#a") == "a pointer must be empty or start with / at 1");
      assert(fragmentError("#/a%2") == "% needs two hex digits at 3");
      assert(fragmentError("#/a%zz") == "% needs two hex digits at 3");
      assert(fragmentError("#/a b") == "U+20 must be percent-encoded in a fragment at 3");
      assert(fragmentError("#/\u{E9}") == "U+e9 must be percent-encoded in a fragment at 2");
      assert(fragmentError("#/%C3") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%C3x") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%80") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%C0%80") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%ED%A0%80") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%F4%90%80%80") == "invalid UTF-8 at 2");
      assert(fragmentError("#/%7E2") == "~ must be followed by 0 or 1 at 2");
    }

A pointer names nothing when a member or element is missing, or a
token is used on a value that isn't an object or array. Array tokens
are `0` or digits without a leading zero; `-`, the element after the
last, never exists (§4). A repeated member name names nothing either,
as RFC 6901 says, though JSONPath's selectors see the last.

    test("resolving") {
      let document = parseJson("{\"a\": [10, {\"b\": null}], \"0\": \"zero\", \"r\": 1, \"r\": 2}") orelse panic();
      let at(text: String): String { pointerValue(JsonPointer.parse(text) orelse panic(), document) }
      assert(at("/a/1/b") == "null");
      assert(at("/a/1") == "{\"b\":null}");
      assert(at("/0") == "\"zero\"");
      assert(at("/a/0") == "10");
      assert(at("/a/2") == "missing");
      assert(at("/a/-") == "missing");
      assert(at("/a/01") == "missing");
      assert(at("/a/+1") == "missing");
      assert(at("/a/-1") == "missing");
      assert(at("/a/") == "missing");
      assert(at("/a/1e0") == "missing");
      assert(at("/a/99999999999999999999999") == "missing");
      assert(at("/a/0/x") == "missing");
      assert(at("/b") == "missing");
      assert(at("/r") == "missing");
    }

### Normalized paths

Every node's normalized path converts to the pointer that names it,
without the document (RFC 9535 Appendix C).

    test("normalized paths to pointers") {
      let document = parseJson("{\"a/b\": [{\"~\": 1}, {\"x y\": [true]}], \"\u{E9}'\": 2}") orelse panic();
      let path = JsonPath.compile("$..*") orelse panic();
      let pointers = new ListBuilder<String>();
      for (let node of path.nodes(document)) {
        let pointer = node.path.toPointer();
        pointers.add(pointer.toString());
        assert(pointerValue(pointer, document) == jsonText(node.value)) { pointer.toString() };
      }
      assert(pointers.join(" ") { p => p } == "/a~1b /\u{E9}' /a~1b/0 /a~1b/1 /a~1b/0/~0 /a~1b/1/x y /a~1b/1/x y/0");
      assert(new NormalizedPath([]).toPointer().toString() == "");
    }
