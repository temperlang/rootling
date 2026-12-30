// A tour of Rootling, from JavaScript: `jpath`, a small `jq`-like
// command that queries JSON with JSONPath.
//
// The same program exists for each language Rootling supports, and they
// all print the same text for the same arguments. See demos/README.md for
// how to run them.

import { readFileSync } from "node:fs";
import process from "node:process";
import { JsonPath, JsonPathError } from "rootling";
import { JsonSyntaxError, JsonTextProducer, parseJson } from "@temperlang/std/json";

const usage = "usage: jpath [--values | --first] [-f FILE] QUERY...\n";

// Prints a mistake in how jpath was run, and exits.
function fail(message, status) {
  process.stderr.write(`jpath: ${message}\n`);
  process.exit(status);
}

// A std/json tree as JSON text.
function json(value) {
  const out = new JsonTextProducer();
  value.produce(out);
  return out.toJsonString();
}

// Options first or anywhere: a query always starts with `$`.
let mode = "nodes";
let file = null;
const texts = [];
const args = process.argv.slice(2);
for (let i = 0; i < args.length; i += 1) {
  const arg = args[i];
  if (arg === "--values" || arg === "--first") {
    mode = arg.slice(2);
  } else if (arg === "-f" && i + 1 < args.length) {
    i += 1;
    file = args[i];
  } else if (arg.startsWith("-")) {
    process.stderr.write(`jpath: unknown option ${arg}\n${usage}`);
    process.exit(2);
  } else {
    texts.push(arg);
  }
}
if (texts.length === 0) {
  process.stderr.write(usage);
  process.exit(2);
}

// snippet: compile
// Compile every query first, so a mistake costs no output. Each error
// says why and where, in code points from the query's start.
const queries = [];
let invalid = false;
for (const text of texts) {
  try {
    queries.push(JsonPath.compile(text));
  } catch (error) {
    if (!(error instanceof JsonPathError)) throw error;
    process.stderr.write(`jpath: ${error.message}\n  ${text}\n  ${" ".repeat(error.offset)}^\n`);
    invalid = true;
  }
}
if (invalid) {
  process.exit(2);
}
// end snippet

let source;
try {
  source = readFileSync(file ?? 0, "utf8");
} catch {
  fail(`can't read ${file}`, 1);
}
let document;
try {
  document = parseJson(source);
} catch (error) {
  if (!(error instanceof JsonSyntaxError)) throw error;
  fail(`not JSON: ${error.problem}`, 1);
}

// snippet: run
// Run each query on the document: every node with its normalized path,
// only the values, or only the first node.
for (const query of queries) {
  console.log(`# ${query.text}`);
  if (mode === "values") {
    for (const value of query.values(document)) {
      console.log(json(value));
    }
  } else if (mode === "first") {
    const [node] = query.nodes(document);
    if (node !== undefined) {
      console.log(`${node.path} = ${json(node.value)}`);
    }
  } else {
    for (const node of query.nodes(document)) {
      console.log(`${node.path} = ${json(node.value)}`);
    }
  }
}
// end snippet
