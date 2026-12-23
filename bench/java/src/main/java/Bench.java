// Times JSONPath libraries in Java, for scripts/bench.py.
//
//     build/install/rootling-bench/bin/rootling-bench check PLAN
//     build/install/rootling-bench/bin/rootling-bench time PLAN
//     build/install/rootling-bench/bin/rootling-bench cts LIBRARY FILE SKIP
//     build/install/rootling-bench/bin/rootling-bench mem LIBRARY TASK FILE QUERY
//
// See ../README.md for the plans and what each task does.

import com.jayway.jsonpath.Configuration;
import com.jayway.jsonpath.Option;
import com.jayway.jsonpath.spi.json.JsonProvider;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.LongSupplier;
import temper.std.json.JsonGlobal;
import temper.std.json.JsonSyntaxTree;
import temper.std.json.JsonTextProducer;

public final class Bench {
    /** One library: load (JSON text to its document), compile, run, and dump. */
    interface Library {
        Object load(String text);

        Object compile(String text);

        List<?> run(Object query, Object doc);

        String dump(List<?> values);
    }

    static final class Rootling implements Library {
        public Object load(String text) {
            return JsonGlobal.parseJson(text);
        }

        public Object compile(String text) {
            return rootling.JsonPath.compile(text);
        }

        public List<?> run(Object query, Object doc) {
            return ((rootling.JsonPath) query).values((JsonSyntaxTree) doc);
        }

        public String dump(List<?> values) {
            var out = new StringBuilder("[");
            for (Object value : values) {
                if (out.length() > 1) out.append(',');
                var producer = new JsonTextProducer();
                ((JsonSyntaxTree) value).produce(producer);
                out.append(producer.toJsonString());
            }
            return out.append(']').toString();
        }
    }

    /**
     * Jayway JsonPath with its default JSON (json-smart), always giving a
     * list, and an empty one, not an error, for a path that's missing, as
     * RFC 9535 has it.
     */
    static final class Jayway implements Library {
        final Configuration conf = Configuration.defaultConfiguration()
                .addOptions(Option.ALWAYS_RETURN_LIST, Option.SUPPRESS_EXCEPTIONS);
        final JsonProvider json = conf.jsonProvider();

        public Object load(String text) {
            return json.parse(text);
        }

        public Object compile(String text) {
            return com.jayway.jsonpath.JsonPath.compile(text);
        }

        public List<?> run(Object query, Object doc) {
            Object found = ((com.jayway.jsonpath.JsonPath) query).read(doc, conf);
            return found == null ? List.of() : (List<?>) found;
        }

        public String dump(List<?> values) {
            return json.toJson(values);
        }
    }

    static Library library(String name) {
        return switch (name) {
            case "rootling" -> new Rootling();
            case "jayway" -> new Jayway();
            default -> throw new IllegalArgumentException(name);
        };
    }

    static String read(String path) throws IOException {
        return Files.readString(Path.of(path), StandardCharsets.UTF_8);
    }

    static String oneLine(Throwable error) {
        String text = (error.getClass().getSimpleName() + ": " + error.getMessage()).replaceAll("[\n\t]", " ");
        return text.length() > 300 ? text.substring(0, 300) : text;
    }

    static String once(Library lib, String text, Object doc) {
        try {
            return "ok\t" + lib.dump(lib.run(lib.compile(text), doc));
        } catch (Exception | StackOverflowError error) {
            return "error\t" + oneLine(error);
        }
    }

    static String measure(LongSupplier op, double warmupMs, double sampleMs, int maxSamples, double budgetMs) {
        long count = 0;
        long check;
        long start = System.nanoTime();
        double elapsed;
        for (;;) {
            check = op.getAsLong();
            count += 1;
            elapsed = (System.nanoTime() - start) / 1e9;
            if (elapsed * 1000 >= warmupMs && count >= 2) break;
        }
        double perOp = elapsed / count;
        long inner = Math.max(1, Math.round(sampleMs / 1000 / perOp));
        int samples = (int) Math.max(3, Math.min(maxSamples, (long) (budgetMs / 1000 / (perOp * inner))));
        var times = new ArrayList<String>();
        long sink = 0;
        for (int s = 0; s < samples; s += 1) {
            System.gc();
            long begin = System.nanoTime();
            for (long i = 0; i < inner; i += 1) sink += op.getAsLong();
            times.add(String.format("%.9e", (System.nanoTime() - begin) / 1e9 / inner));
        }
        if (sink == -1) System.err.println();
        return inner + "\t" + check + "\t" + String.join(" ", times);
    }

    public static void main(String[] args) throws IOException {
        var out = new PrintStream(System.out, false, StandardCharsets.UTF_8);
        String mode = args[0];
        if (mode.equals("mem")) {
            String text = read(args[3]);
            if (args[1].equals("none")) {
                out.println(text.length());
            } else {
                var lib = library(args[1]);
                Object doc = lib.load(text);
                if (args[2].equals("query")) out.println(lib.run(lib.compile(args[4]), doc).size());
            }
            out.flush();
            return;
        }
        if (mode.equals("cts")) {
            var lib = library(args[1]);
            String[] lines = read(args[2]).split("\n", -1);
            var selectors = new Jayway().json;
            for (int i = Integer.parseInt(args[3]); i < lines.length / 2; i += 1) {
                String line;
                try {
                    String selector = (String) selectors.parse(lines[2 * i]);
                    line = once(lib, selector, lib.load(lines[2 * i + 1]));
                } catch (Exception | StackOverflowError error) {
                    line = "error\t" + oneLine(error);
                }
                out.println(line);
                out.flush();
            }
            return;
        }
        var lines = new ArrayList<String[]>();
        for (String line : read(args[1]).split("\n")) {
            if (!line.isEmpty()) lines.add(line.split("\t", -1));
        }
        Map<String, Library> libraries = new HashMap<>();
        Map<String, Object> docs = new HashMap<>();
        if (mode.equals("check")) {
            for (String[] job : lines) {
                var lib = libraries.computeIfAbsent(job[0], Bench::library);
                Object doc = docs.get(job[0] + "\t" + job[3]);
                if (doc == null) docs.put(job[0] + "\t" + job[3], doc = lib.load(read(job[3])));
                out.println(once(lib, job[2], doc));
                out.flush();
            }
            return;
        }
        String[] head = lines.get(0)[0].split(" ");
        double warmupMs = Double.parseDouble(head[0]), sampleMs = Double.parseDouble(head[1]);
        int samples = Integer.parseInt(head[2]);
        double budgetMs = Double.parseDouble(head[3]);
        for (String[] job : lines.subList(1, lines.size())) {
            var lib = libraries.computeIfAbsent(job[0], Bench::library);
            String task = job[1], text = job[3], path = job[4];
            LongSupplier op;
            if (task.equals("load")) {
                String source = read(path);
                op = () -> lib.load(source) != null ? 1 : 0;
            } else if (task.equals("compile")) {
                op = () -> lib.compile(text) != null ? 1 : 0;
            } else {
                Object query = lib.compile(text);
                Object doc = docs.get(job[0] + "\t" + path);
                if (doc == null) docs.put(job[0] + "\t" + path, doc = lib.load(read(path)));
                Object document = doc;
                op = () -> lib.run(query, document).size();
            }
            out.println(measure(op, warmupMs, sampleMs, samples, budgetMs));
            out.flush();
        }
    }
}
