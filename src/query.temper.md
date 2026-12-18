# Queries

A JSONPath query, compiled once and run on any number of documents.
Documents are `std/json` trees, as `parseJson` gives them.

    let { JsonSyntaxTree } = import("std/json");

Rootling's errors share one root, `RootlingError`. A `JsonPathError`
says why a query isn't valid, and where: its offset counts code points
from the query's start, so it's the same in every language.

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
never fails. `JsonPath.check` gives the error compiling would throw,
or null when the query is valid.

A compiled query gives the nodes it selects, in the order RFC 9535
gives them, duplicates kept: `$[0,0]` selects the same node twice.
Each node knows where it is, as a normalized path; `values` leaves the
paths out.

The compiled query is a private field, so its internal types stay out
of the public API. The constructor is private too, and takes only the
text, since C# makes Temper's private constructors public.

    export class JsonPath {
      /** The query's text, as compiled. */
      public text: String;
      private query: PathQuery;

      private constructor(text: String): Void throws JsonPathError {
        this.text = text;
        this.query = try new Parser(text, standardFunctions).parseQuery();
      }

      /** Compiles `query`, or throws why and where it isn't valid. */
      public static compile(query: String): JsonPath throws JsonPathError {
        try new JsonPath(query)
      }

      /** The error compiling `query` would throw, or null if it's valid. */
      public static check(query: String): JsonPathError? {
        do {
          JsonPath.compile(query);
          null
        } catch (e) { e }
      }

      /** The nodes the query selects from `document`. */
      public nodes(document: JsonSyntaxTree): List<LocatedNode> {
        let root = new LocatedNode(document, null, null, 0);
        query.select(root, root)
      }

      /** The values of the nodes the query selects from `document`. */
      public values(document: JsonSyntaxTree): List<JsonSyntaxTree> {
        let out = new ListBuilder<JsonSyntaxTree>();
        for (let node of nodes(document)) { out.add(node.value); }
        out.toList()
      }

      /** The first node the query selects, or null if it selects none. */
      public first(document: JsonSyntaxTree): LocatedNode? {
        let found = nodes(document);
        if (found.isEmpty) { null } else { found[0] }
      }
    }

A node is a value and where it is in its document: the node it's a
member or element of, and its name there or its index. Paths are built
from those links only when asked for.

    export class LocatedNode(
      public value: JsonSyntaxTree,
      private parent: LocatedNode?,
      private name: String?,
      private index: Int,
    ) {
      /** Where the node is, from the document's root. */
      public get path(): NormalizedPath {
        let elements = new ListBuilder<PathElement>();
        var node = this;
        while (true) {
          let up = node.parent;
          if (up == null) { break; }
          let name = node.name;
          elements.add(if (name != null) { new NameElement(name) } else { new IndexElement(node.index) });
          node = up;
        }
        elements.reverse();
        new NormalizedPath(elements.toList())
      }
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
