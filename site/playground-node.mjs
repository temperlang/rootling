// Runs the playground's queries in Node, as the page does (playground.js),
// on runs given as JSON on standard input, and prints what each gave, as
// JSON. build.py runs it on the built site for the tour's command lines,
// and checks the results against the tour's transcript.
//
//     echo '[{"document": "[1]", "queries": ["$[0]"]}]' | node site/playground-node.mjs site/build
//
// Each run compiles every query first, then, if all compile, parses the
// document and runs them, as the tour's `jpath` does. Loads Rootling from
// the built site's `lib/`, the files the page loads, resolving the page's
// import map names the same way.

import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { pathToFileURL } from "node:url";
import { compile, parse, select } from "./playground.js";

const build = pathToFileURL(`${process.argv[2] ?? "site/build"}/`);
// The page's import map, from its index.html, so Node loads what the page
// loads, the same way.
const page = readFileSync(new URL("index.html", build), "utf8");
const map = JSON.parse(/<script type="importmap">([\s\S]*?)<\/script>/.exec(page)?.[1] ?? "{}").imports ?? {};
registerHooks({
  resolve: (specifier, context, next) => {
    if (Object.hasOwn(map, specifier)) return { url: new URL(map[specifier], build).href, shortCircuit: true };
    const prefix = Object.keys(map).find((key) => key.endsWith("/") && specifier.startsWith(key));
    if (prefix) return { url: new URL(map[prefix] + specifier.slice(prefix.length), build).href, shortCircuit: true };
    return next(specifier, context);
  },
});

const modules = { rootling: await import("rootling"), json: await import("@temperlang/std/json") };
const runs = JSON.parse(readFileSync(0, "utf8"));
const out = [];
for (const { document, queries } of runs) {
  const compiled = queries.map((/** @type {string} */ text) => compile(modules, text));
  const errors = compiled.flatMap((c) => ("error" in c ? [c.error] : []));
  if (errors.length) {
    out.push({ errors });
    continue;
  }
  const parsed = parse(modules, document);
  if ("problem" in parsed) {
    out.push({ problem: parsed.problem });
    continue;
  }
  out.push({ results: compiled.map((c) => select(modules, /** @type {any} */ (c).query, parsed.document)) });
}
process.stdout.write(JSON.stringify(out, null, 1));
