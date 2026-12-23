// The site's section examples, from Java.
//
// Each `snippet:` block is shown on the site under its section, beside the
// same example in every other language; demos/run.py runs this program in
// each language and checks it prints demos/tour/examples.txt.

import java.util.List;
import rootling.IndexElement;
import rootling.JsonPath;
import rootling.JsonPathException;
import rootling.LocatedNode;
import rootling.NameElement;
import rootling.PathElement;
import temper.std.json.JsonGlobal;
import temper.std.json.JsonSyntaxTree;
import temper.std.json.JsonTextProducer;

public class Examples {
    /** A std/json tree as JSON text. */
    static String json(JsonSyntaxTree value) {
        var out = new JsonTextProducer();
        value.produce(out);
        return out.toJsonString();
    }

    /** Runs a query on a document, printing each node's path and value. */
    static void show(String query, JsonSyntaxTree document) {
        System.out.println(query);
        for (LocatedNode node : JsonPath.compile(query).nodes(document)) {
            System.out.println("  " + node.getPath() + " = " + json(node.getValue()));
        }
    }

    public static void main(String[] args) {
        // snippet: check
        // Check queries people type, say in a settings form, before saving
        // them. Compiling is the check: a query that compiles is ready to
        // run.
        for (String query : List.of(
                "$.store.book[0].title",
                "$.store.book[01]",
                "$['store'",
                "$..book[?length(@.*) > 1]",
                "$..book[?match(@.title, 'M.*') == true]")) {
            System.out.println(query);
            try {
                JsonPath.compile(query);
                System.out.println("  ok");
            } catch (JsonPathException error) {
                System.out.println("  error at " + error.getOffset() + ": " + error.getMessage());
            }
        }
        // end snippet
        System.out.println();

        // snippet: paths
        // Each node knows its normalized path, as text or as names and
        // indexes, here made into a JSON Pointer (RFC 6901).
        JsonSyntaxTree notes = JsonGlobal.parseJson("{\"it's\": {\"a/b\": [10, 20]}, \"~ok\": true}");
        for (LocatedNode node : JsonPath.compile("$..*").nodes(notes)) {
            var pointer = new StringBuilder();
            for (PathElement element : node.getPath().getElements()) {
                if (element instanceof NameElement name) {
                    pointer.append('/').append(name.getName().replace("~", "~0").replace("/", "~1"));
                } else if (element instanceof IndexElement index) {
                    pointer.append('/').append(index.getIndex());
                }
            }
            System.out.println(node.getPath() + " " + pointer);
        }
        // end snippet
        System.out.println();

        // snippet: regex
        // match() matches a whole string and search() any part, with
        // I-Regexps (RFC 9485), the same everywhere: `.` is any character
        // but a line break. A pattern that isn't an I-Regexp matches
        // nothing.
        JsonSyntaxTree titles = JsonGlobal.parseJson("[\"Moby-Dick\", \"moby dick\", \"Dick Tracy\", \"Moby\\nDick\"]");
        show("$[?match(@, '[Mm]oby.Dick')]", titles);
        show("$[?search(@, 'Dick')]", titles);
        show("$[?match(@, 'Dick')]", titles);
        show("$[?search(@, 'Dick(')]", titles);
        // end snippet
        System.out.println();

        // snippet: numbers
        // Numbers compare by value, exactly, with no rounding through
        // doubles.
        JsonSyntaxTree numbers = JsonGlobal.parseJson("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]");
        show("$[?@ == 1]", numbers);
        show("$[?@ == 100]", numbers);
        show("$[?@ == 9007199254740993]", numbers);
        // end snippet
    }
}
