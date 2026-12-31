# Queries

A JSONPath query, compiled once and run on any number of documents.
Documents are `std/json` trees, as `parseJson` gives them.

    let { JsonSyntaxTree, JsonTextProducer, parseJson } = import("std/json");

Rootling's errors share one root, `RootlingError`. A `JsonPathError`
says why a query isn't valid, and where: its offset counts code points
from the query's start, so it's the same in every language (in C#,
Java, and JavaScript, whose strings count UTF-16 units, it isn't a
`string` index past an astral character). Error types and offsets are
stable API; message text isn't, and may improve.

    export sealed interface RootlingError extends Error {}

    export class JsonPathError(
      public message: String,
      public offset: Int,
    ) extends RootlingError {
      public toString(): String { "${message} at ${offset.toString()}" }
    }

## Compiling and running

`JsonPath.compile` compiles a query, or throws a `JsonPathError` when
it isn't a valid RFC 9535 query: not well-formed, or not well-typed
(RFC 9535 §2.1). Every check happens here, so running a compiled query
never fails, as long as the navigator and any function extensions
don't throw (one that does throws out of `nodes`). Compiling is also
how to check a query: there's no separate check, so validating a query
and then using it compiles it once.

A compiled query gives the nodes it selects, in the order RFC 9535
gives them, duplicates kept: `$[0,0]` selects the same node twice.
Each node knows where it is, as a normalized path; `values` leaves the
paths out.

Given `extensions`, a query may also call a program's own
[functions](functions.temper.md), checked the same way. It's an
optional parameter, as Celvet's `CelProgram.compile` takes its
environment (`null` gives the default in C# and Rust).

The compiled query is a private field, so its internal types stay out
of the public API. The constructor is private too, and takes only
public types, since C# makes Temper's private constructors public.

    export class JsonPath {
      /** The query's text, as compiled. */
      public text: String;
      private query: PathQuery;

      private constructor(text: String, extensions: JsonPathExtensions): Void throws JsonPathError {
        this.text = text;
        this.query = try new Parser(text, extensions.functions).parseQuery();
      }

      /**
       * Compiles `query`, which may also call the functions `extensions`
       * adds, or throws why and where it isn't valid.
       */
      public static compile(query: String, extensions: JsonPathExtensions = standardExtensions): JsonPath throws JsonPathError {
        try new JsonPath(query, extensions)
      }

      /** The nodes the query selects from `document`. */
      public nodes(document: JsonSyntaxTree): List<LocatedNode> {
        nodesIn(document, jsonTreeNavigator)
      }

      /** The values of the nodes the query selects from `document`. */
      public values(document: JsonSyntaxTree): List<JsonSyntaxTree> {
        let out = new ListBuilder<JsonSyntaxTree>();
        for (let node of nodes(document)) { out.add(node.value); }
        out.toList()
      }

      /** The nodes the query selects from `document`, walked by `navigator`. */
      public nodesIn(document: AnyValue, navigator: JsonNavigator): List<LocatedNode> {
        // A document the navigator can't read panics here, saying so,
        // rather than selecting nothing.
        navigator.kind(document);
        let root = Located.root(document, navigator);
        query.select(new Run(navigator, root), root)
      }

      /** The values, as `navigator` has them, of the nodes the query selects from `document`. */
      public valuesIn(document: AnyValue, navigator: JsonNavigator): List<AnyValue> {
        let out = new ListBuilder<AnyValue>();
        for (let node of nodesIn(document, navigator)) { out.add(node.hostValue); }
        out.toList()
      }
    }

A node is a value and where it is in its document. Queries make them;
programs only read them, so `LocatedNode` is a sealed interface, and
how nodes link to their parents stays Rootling's own.

    export sealed interface LocatedNode {
      /** The value, as its `navigator` walks it (for a `std/json` tree, the same as `value`). */
      public get hostValue(): AnyValue;
      public get navigator(): JsonNavigator;
      /** The value, as a `std/json` tree. */
      public get value(): JsonSyntaxTree;
      /** Where the node is, from the document's root. */
      public get path(): NormalizedPath;
    }

Each node links to the node it's a member or element of, with its name
there or its index, and paths are built from those links only when
asked for. A root has no parent; other nodes are made from theirs, by
`child` and `element` below, and share its navigator.

    class Located(
      public hostValue: AnyValue,
      public navigator: JsonNavigator,
      private parent: LocatedNode?,
      private name: String?,
      private index: Int,
    ) extends LocatedNode {
      public static root(document: AnyValue, navigator: JsonNavigator): Located {
        { hostValue: document, navigator, parent: null, name: null, index: 0 }
      }

      public get value(): JsonSyntaxTree { navigator.toTree(hostValue) }

      public get path(): NormalizedPath {
        let elements = new ListBuilder<PathElement>();
        var name = this.name;
        var index = this.index;
        var next = parent;
        while (true) {
          let above = next;
          if (above == null) { break; }
          let n = name;
          elements.add(if (n != null) { new NameElement(n) } else { new IndexElement(index) });
          let up = above as Located orelse panic();
          name = up.name;
          index = up.index;
          next = up.parent;
        }
        elements.reverse();
        new NormalizedPath(elements.toList())
      }
    }

Selectors hold nodes as `LocatedNode`s, so `child` and `element` are
extensions of it, not methods of `Located`. `child` takes what a
navigator's visit gives: a member's `name`, or an element's `index`
with `name` null.

    @extension("child")
    let locatedChild(parent: LocatedNode, value: AnyValue, name: String?, index: Int): LocatedNode {
      { hostValue: value, navigator: parent.navigator, parent, name, index }
    }

    /** `parent`'s array element at `index`, which is in range. */
    @extension("element")
    let locatedElement(parent: LocatedNode, index: Int): LocatedNode {
      let navigator = parent.navigator;
      { hostValue: navigator.element(parent.hostValue, index), navigator, parent, name: null, index }
    }

## Normalized paths

A normalized path names one node, one member name or array index at a
time, in the one form RFC 9535 §2.7 allows: `$['store']['book'][0]`.
Names are in single quotes, escaped as the RFC says: `\b`, `\f`, `\n`,
`\r`, `\t`, `\'`, and `\\`, other control characters as `\u00XX` in
lowercase hex, and everything else as itself.

    export sealed interface PathElement {}

    export class NameElement(public name: String) extends PathElement {}

    export class IndexElement(public index: Int) extends PathElement {}

    export class NormalizedPath(public elements: List<PathElement>) {
      public toString(): String {
        let out = new StringBuilder();
        out.append("$");
        for (let element of elements) {
          when (element) {
            is NameElement -> do {
              out.append("['");
              appendNormalName(element.name, out);
              out.append("']");
            }
            is IndexElement -> out.append("[${element.index.toString()}]");
            else -> do {}
          }
        }
        out.toString()
      }

      /** The JSON Pointer naming the same node (RFC 9535 Appendix C). */
      public toPointer(): JsonPointer {
        new JsonPointer(elements.map { element =>
          when (element) {
            is NameElement -> element.name;
            is IndexElement -> element.index.toString();
            else -> "";
          }
        })
      }
    }

    let appendNormalName(name: String, out: StringBuilder): Void {
      for (var i = String.begin; name.hasIndex(i); i = name.next(i)) {
        let c = name[i];
        if (c == char'\'') {
          out.append("\\'");
        } else if (c == char'\\') {
          out.append("\\\\");
        } else if (c >= 0x20) {
          out.appendCodePoint(c) orelse panic();
        } else if (c == 0x08) {
          out.append("\\b");
        } else if (c == 0x0C) {
          out.append("\\f");
        } else if (c == 0x0A) {
          out.append("\\n");
        } else if (c == 0x0D) {
          out.append("\\r");
        } else if (c == 0x09) {
          out.append("\\t");
        } else {
          out.append("\\u00");
          // Hex digits as strings, rather than toString(16), whose case
          // could differ between languages.
          out.append(if (c < 0x10) { "0" } else { "1" });
          out.append(lowerHexDigits[c & 0xF]);
        }
      }
    }

    let lowerHexDigits = [
      "0", "1", "2", "3", "4", "5", "6", "7",
      "8", "9", "a", "b", "c", "d", "e", "f",
    ];

## Tests

Rootling's own tests are in the files whose code they check, beside
the [compliance suite](cts-tests.temper.md): the API, error offsets,
normalized path escapes, exact number comparison, and choices RFC 9535
leaves open. These helpers serve them all.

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
      do { JsonPath.compile(query); panic() } catch (e) { e.toString() }
    }

### The API

    test("values and text") {
      let path = JsonPath.compile("$.a[*]") orelse panic();
      let document = parseJson("{\"a\": [1, \"x\"]}") orelse panic();
      assert(path.text == "$.a[*]");
      assert(path.values(document).join(",") { v => jsonText(v) } == "1,\"x\"");
      assert(path.nodes(document).join(" ") { n => n.path.toString() } == "$['a'][0] $['a'][1]");
    }

    test("compiling a bad query throws") {
      let offset = do { JsonPath.compile("$.a["); -1 } catch (e) { e.offset };
      assert(offset == 4);
      let message = do { JsonPath.compile("$.a["); "" } catch (e) { e.message };
      assert(message == "unexpected end of query");
    }

### Normalized paths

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

### The README's example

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
      assert(nodes[0].path.toPointer().toString() == "/store/book/0/title");
      let price = JsonPointer.parse("/store/book/1/price") orelse panic();
      assert(jsonText(price.resolve(document) ?? panic()) == "21");
      assert(price.toFragment() == "#/store/book/1/price");
      assert(errorOf("$.store.book[?length(@.*) > 1]") == "length() needs a value here, so a singular query at 21");
      let moby = JsonPath.compile("$.store.book[?search(@.title, '[Dd]ick')].price") orelse panic();
      assert(moby.values(document).join(",") { v => jsonText(v) } == "8.99");
    }
