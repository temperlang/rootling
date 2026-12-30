// A tour of Rootling, from Java: `jpath`, a small `jq`-like command that
// queries JSON with JSONPath.
//
// The same program exists for each language Rootling supports, and they
// all print the same text for the same arguments. See demos/README.md for
// how to run them.

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import rootling.JsonPath;
import rootling.JsonPathException;
import rootling.LocatedNode;
import temper.std.json.JsonGlobal;
import temper.std.json.JsonSyntaxException;
import temper.std.json.JsonSyntaxTree;
import temper.std.json.JsonTextProducer;

public class Tour {
    static final String USAGE = "usage: jpath [--values | --first] [-f FILE] QUERY...\n";

    /** Prints a mistake in how jpath was run, and exits. */
    static void fail(String message, int status) {
        System.err.print("jpath: " + message + "\n");
        System.exit(status);
    }

    /** A std/json tree as JSON text. */
    static String json(JsonSyntaxTree value) {
        var out = new JsonTextProducer();
        value.produce(out);
        return out.toJsonString();
    }

    public static void main(String[] args) {
        // Options first or anywhere: a query always starts with `$`.
        String mode = "nodes";
        String file = null;
        List<String> texts = new ArrayList<>();
        for (int i = 0; i < args.length; i += 1) {
            String arg = args[i];
            if (arg.equals("--values") || arg.equals("--first")) {
                mode = arg.substring(2);
            } else if (arg.equals("-f") && i + 1 < args.length) {
                i += 1;
                file = args[i];
            } else if (arg.startsWith("-")) {
                System.err.print("jpath: unknown option " + arg + "\n" + USAGE);
                System.exit(2);
            } else {
                texts.add(arg);
            }
        }
        if (texts.isEmpty()) {
            System.err.print(USAGE);
            System.exit(2);
        }

        // snippet: compile
        // Compile every query first, so a mistake costs no output. Each
        // error says why and where, in code points from the query's start.
        // Temper's errors are unchecked exceptions in Java.
        List<JsonPath> queries = new ArrayList<>();
        boolean invalid = false;
        for (String text : texts) {
            try {
                queries.add(JsonPath.compile(text));
            } catch (JsonPathException error) {
                System.err.print("jpath: " + error.getMessage() + "\n  " + text + "\n  " + " ".repeat(error.getOffset()) + "^\n");
                invalid = true;
            }
        }
        if (invalid) {
            System.exit(2);
        }
        // end snippet

        String source = null;
        try {
            source = file == null
                ? new String(System.in.readAllBytes(), StandardCharsets.UTF_8)
                : Files.readString(Path.of(file));
        } catch (IOException e) {
            fail("can't read " + file, 1);
        }
        JsonSyntaxTree document = null;
        try {
            document = JsonGlobal.parseJson(source);
        } catch (JsonSyntaxException error) {
            fail("not JSON: " + error.getProblem(), 1);
        }

        // snippet: run
        // Run each query on the document: every node with its normalized
        // path, only the values, or only the first node.
        for (JsonPath query : queries) {
            System.out.println("# " + query.getText());
            if (mode.equals("values")) {
                for (JsonSyntaxTree value : query.values(document)) {
                    System.out.println(json(value));
                }
            } else if (mode.equals("first")) {
                List<LocatedNode> nodes = query.nodes(document);
                if (!nodes.isEmpty()) {
                    LocatedNode node = nodes.get(0);
                    System.out.println(node.getPath() + " = " + json(node.getValue()));
                }
            } else {
                for (LocatedNode node : query.nodes(document)) {
                    System.out.println(node.getPath() + " = " + json(node.getValue()));
                }
            }
        }
        // end snippet
    }
}
