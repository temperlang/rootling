// Times JSONPath libraries in JavaScript, for scripts/bench.py.
//
//     node --preserve-symlinks --expose-gc bench.js check PLAN
//     node --preserve-symlinks --expose-gc bench.js time PLAN
//     node --preserve-symlinks bench.js cts LIBRARY FILE SKIP
//     node --preserve-symlinks bench.js mem LIBRARY TASK FILE QUERY
//
// See ../README.md for the plans and what each task does.

import { readFileSync } from "node:fs";
import { JSONPath } from "jsonpath-plus";
import { JsonValueNavigator, JsonPath } from "rootling";
import { JsonTextProducer, parseJson } from "@temperlang/std/json";

function rootlingJson(value) {
  const out = new JsonTextProducer();
  value.produce(out);
  return out.toJsonString();
}

// Each library: load (JSON text to its document), compile (query text to
// a compiled query), run (compiled query and document to an array of
// values), and dump (values to JSON text).
const valueNavigator = new JsonValueNavigator();

const libraries = {
  rootling: {
    load: parseJson,
    compile: (text) => JsonPath.compile(text),
    run: (query, doc) => query.values(doc),
    dump: (values) => `[${values.map(rootlingJson).join(",")}]`,
  },
  // JavaScript's own values, as JSON.parse gives them, through the
  // connected navigator.
  "rootling-values": {
    load: JSON.parse,
    compile: (text) => JsonPath.compile(text),
    run: (query, doc) => query.valuesIn(doc, valueNavigator),
    dump: JSON.stringify,
  },
  // jsonpath-plus has no compiled query: it parses a path on its first
  // use and caches it by its text, so it isn't timed compiling.
  "jsonpath-plus": {
    load: JSON.parse,
    compile: (text) => text,
    run: (path, json) => JSONPath({ path, json, wrap: true }),
    dump: JSON.stringify,
  },
};

const read = (path) => readFileSync(path, "utf8");
const oneLine = (error) => String(error?.message ?? error).replace(/[\n\t]/g, " ").slice(0, 300);

function measure(op, warmupMs, sampleMs, samples, budgetMs) {
  let count = 0;
  let check;
  let elapsed;
  const start = performance.now();
  for (;;) {
    check = op();
    count += 1;
    elapsed = performance.now() - start;
    if (elapsed >= warmupMs && count >= 2) break;
  }
  const perOp = elapsed / count;
  const inner = Math.max(1, Math.round(sampleMs / perOp));
  samples = Math.max(3, Math.min(samples, Math.floor(budgetMs / (perOp * inner))));
  const times = [];
  for (let i = 0; i < samples; i += 1) {
    globalThis.gc?.();
    const begin = performance.now();
    for (let j = 0; j < inner; j += 1) op();
    times.push((performance.now() - begin) / 1000 / inner);
  }
  return { times, inner, check };
}

const docs = new Map();
function doc(library, path) {
  const key = `${library}\t${path}`;
  if (!docs.has(key)) docs.set(key, libraries[library].load(read(path)));
  return docs.get(key);
}

function once(lib, text, document) {
  try {
    return `ok\t${lib.dump(lib.run(lib.compile(text), document))}\n`;
  } catch (error) {
    return `error\t${oneLine(error)}\n`;
  }
}

const [mode, ...args] = process.argv.slice(2);
if (mode === "mem") {
  const [library, task, path, query] = args;
  const text = read(path);
  if (library === "none") {
    console.log(text.length);
  } else {
    const lib = libraries[library];
    const document = lib.load(text);
    if (task === "query") console.log(lib.run(lib.compile(query), document).length);
  }
} else if (mode === "cts") {
  const [library, path, skip] = args;
  const lib = libraries[library];
  const lines = read(path).split("\n");
  for (let i = Number(skip); i < Math.floor(lines.length / 2); i += 1) {
    let line;
    try {
      line = once(lib, JSON.parse(lines[2 * i]), lib.load(lines[2 * i + 1]));
    } catch (error) {
      line = `error\t${oneLine(error)}\n`;
    }
    process.stdout.write(line);
  }
} else {
  const lines = read(args[0]).split("\n").filter((line) => line);
  if (mode === "check") {
    for (const line of lines) {
      const [library, , text, path] = line.split("\t");
      process.stdout.write(once(libraries[library], text, doc(library, path)));
    }
  } else {
    const [warmupMs, sampleMs, samples, budgetMs] = lines[0].split(" ").map(Number);
    for (const line of lines.slice(1)) {
      const [library, task, , text, path] = line.split("\t");
      const lib = libraries[library];
      let op;
      if (task === "load") {
        const source = read(path);
        op = () => (lib.load(source) ? 1 : 0);
      } else if (task === "compile") {
        op = () => (lib.compile(text) ? 1 : 0);
      } else {
        const query = lib.compile(text);
        const document = doc(library, path);
        op = () => lib.run(query, document).length;
      }
      const { times, inner, check } = measure(op, warmupMs, sampleMs, samples, budgetMs);
      process.stdout.write(`${inner}\t${check}\t${times.map((t) => t.toPrecision(9)).join(" ")}\n`);
    }
  }
}
