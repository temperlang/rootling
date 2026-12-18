# Query tests

Rootling's own checks, beside the [compliance suite](cts-tests.temper.md):
the API, error offsets, normalized path escapes, exact number
comparison, and choices RFC 9535 leaves open.

    let { JsonSyntaxTree, JsonTextProducer, parseJson } = import("std/json");

Runs `query` on the JSON text `document`, giving the values as JSON
text, then the paths.

    let run(query: String, document: String): String {
      let path = JsonPath.compile(query) orelse panic();
      let nodes = path.nodes(parseJson(document) orelse panic());
      let values = nodes.join(",") { n => jsonText(n.value) };
      let paths = nodes.join(" ") { n => n.path.toString() };
      "[${values}] ${paths}"
    }

    let jsonText(tree: JsonSyntaxTree): String {
      let producer = new JsonTextProducer();
      tree.produce(producer);
      producer.toJsonString() orelse panic()
    }

    let pathsOf(query: String, document: String): String {
      let path = JsonPath.compile(query) orelse panic();
      path.nodes(parseJson(document) orelse panic()).join(" ") { n => n.path.toString() }
    }

    let errorOf(query: String): String {
      (JsonPath.check(query) ?? panic()).toString()
    }

## The API

    test("values, first, and text") {
      let path = JsonPath.compile("$.a[*]") orelse panic();
      let document = parseJson("{\"a\": [1, \"x\"]}") orelse panic();
      assert(path.text == "$.a[*]");
      assert(path.values(document).join(",") { v => jsonText(v) } == "1,\"x\"");
      // A local first: Java can't call a method on `x ?? panic()` (its
      // ternary's type is Object).
      let first = path.first(document) ?? panic();
      assert(first.path.toString() == "$['a'][0]");
      assert(path.first(parseJson("{}") orelse panic()) == null);
      assert(JsonPath.check("$.a[*]") == null);
    }

    test("compiling a bad query throws") {
      let offset = do { JsonPath.compile("$.a["); -1 } catch (e) { e.offset };
      assert(offset == 4);
      let message = do { JsonPath.compile("$.a["); "" } catch (e) { e.message };
      assert(message == "unexpected end of query");
    }

## Errors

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

## Normalized paths

RFC 9535 §2.7 escapes names with `\b`, `\f`, `\n`, `\r`, `\t`, `\'`,
and `\\`, other control characters as `\u00XX` in lowercase, and
nothing else.

    test("normalized path escapes") {
      assert(run("$.*", "{\"a'b\\\\c\": 1}") == "[1] $['a\\'b\\\\c']");
      assert(run("$.*", "{\"\\b\\f\\n\\r\\t\": 1}") == "[1] $['\\b\\f\\n\\r\\t']");
      assert(run("$.*", "{\"\\u0000\\u000b\\u001F\\u007f\": 1}") == "[1] $['\\u0000\\u000b\\u001f\u{7F}']");
      assert(run("$.*", "{\"\\\"/\u{E9}\u{1F600}\": 1}") == "[1] $['\"/\u{E9}\u{1F600}']");
      assert(run("$[-1]", "[1, 2]") == "[2] $[1]");
    }

## Numbers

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

## Duplicate member names

RFC 9535 assumes member names are unique. When they aren't, Rootling
sees only the last of each name, everywhere.

    test("duplicate member names") {
      let doubled = "{\"a\": 1, \"a\": 2}";
      assert(run("$.a", doubled) == "[2] $['a']");
      assert(run("$.*", doubled) == "[2] $['a']");
      assert(run("$..*", doubled) == "[2] $['a']");
      assert(run("$[?length(@) == 1]", "[{\"a\": 1, \"a\": 2}]") == "[{\"a\":1,\"a\":2}] $[0]") {
        run("$[?length(@) == 1]", "[{\"a\": 1, \"a\": 2}]")
      };
      assert(pathsOf("$[?@ == $[1]]", "[{\"a\": 1, \"a\": 2}, {\"a\": 2}]") == "$[0] $[1]");
    }

## Functions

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
      assert(JsonPath.check("$[?match(@, '[')]") == null);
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

## The README's example

    test("README example") {
      let document = parseJson("""
        "{"store": {"book": [{"title": "Moby Dick", "price": 8.99},
        "                    {"title": "Ulysses", "price": 21}]}}
      ) orelse panic();
      let cheap = JsonPath.compile("$.store.book[?@.price < 10].title") orelse panic();
      let nodes = cheap.nodes(document);
      assert(nodes.length == 1);
      assert(jsonText(nodes[0].value) == "\"Moby Dick\"");
      assert(nodes[0].path.toString() == "$['store']['book'][0]['title']");
      assert(errorOf("$.store.book[?length(@.*) > 1]") == "length() needs a value here, so a singular query at 21");
      let moby = JsonPath.compile("$.store.book[?search(@.title, '[Dd]ick')].price") orelse panic();
      assert(moby.values(document).join(",") { v => jsonText(v) } == "8.99");
    }
