// The site's section examples, from JavaScript.
//
// Each `snippet:` block is shown on the site under its section, beside the
// same example in every other language; demos/run.py runs this program in
// each language and checks it prints demos/tour/examples.txt.

import { IndexElement, JsonPath, JsonPathError, NameElement } from "rootling";
import { JsonTextProducer, parseJson } from "@temperlang/std/json";

// A std/json tree as JSON text.
function json(value) {
  const out = new JsonTextProducer();
  value.produce(out);
  return out.toJsonString();
}

// Runs a query on a document, printing each node's path and value.
function show(query, document) {
  console.log(query);
  for (const node of JsonPath.compile(query).nodes(document)) {
    console.log(`  ${node.path} = ${json(node.value)}`);
  }
}

// snippet: check
// Check queries people type, say in a settings form, before saving them.
// Compiling is the check: a query that compiles is ready to run.
for (const query of [
  "$.store.book[0].title",
  "$.store.book[01]",
  "$['store'",
  "$..book[?length(@.*) > 1]",
  "$..book[?match(@.title, 'M.*') == true]",
]) {
  console.log(query);
  try {
    JsonPath.compile(query);
    console.log("  ok");
  } catch (error) {
    if (!(error instanceof JsonPathError)) throw error;
    console.log(`  error at ${error.offset}: ${error.message}`);
  }
}
// end snippet
console.log();

// snippet: paths
// Each node knows its normalized path, as text or as names and indexes,
// here made into a JSON Pointer (RFC 6901).
const notes = parseJson(`{"it's": {"a/b": [10, 20]}, "~ok": true}`);
for (const node of JsonPath.compile("$..*").nodes(notes)) {
  let pointer = "";
  for (const element of node.path.elements) {
    if (element instanceof NameElement) {
      pointer += "/" + element.name.replaceAll("~", "~0").replaceAll("/", "~1");
    } else if (element instanceof IndexElement) {
      pointer += `/${element.index}`;
    }
  }
  console.log(`${node.path} ${pointer}`);
}
// end snippet
console.log();

// snippet: regex
// match() matches a whole string and search() any part, with I-Regexps
// (RFC 9485), the same everywhere: `.` is any character but a line
// break. A pattern that isn't an I-Regexp matches nothing.
const titles = parseJson(`["Moby-Dick", "moby dick", "Dick Tracy", "Moby\\nDick"]`);
show("$[?match(@, '[Mm]oby.Dick')]", titles);
show("$[?search(@, 'Dick')]", titles);
show("$[?match(@, 'Dick')]", titles);
show("$[?search(@, 'Dick(')]", titles);
// end snippet
console.log();

// snippet: numbers
// Numbers compare by value, exactly, with no rounding through doubles.
const numbers = parseJson("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]");
show("$[?@ == 1]", numbers);
show("$[?@ == 100]", numbers);
show("$[?@ == 9007199254740993]", numbers);
// end snippet
