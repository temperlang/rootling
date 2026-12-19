// @ts-check
// Rootling's site: the language tabs, and the playground. Everything else
// is built into the page by build.py, so it shows before, and without,
// any script.

import { caret, compile, parse, select } from "./playground.js";

const DEFAULT_LANGUAGE = "py";

// Each row of tabs. Choosing a language in one chooses it in all.
const groups = /** @type {HTMLElement[]} */ ([...document.querySelectorAll('[role="tablist"]')]).map(
  (list) => /** @type {HTMLButtonElement[]} */ ([...list.querySelectorAll('[role="tab"]')]),
);

/**
 * Shows one language's code in every row of tabs.
 *
 * @param {string} lang
 * @param {HTMLButtonElement} [focus] the tab to focus
 */
function choose(lang, focus) {
  for (const tabs of groups) {
    if (!tabs.some((tab) => tab.dataset.lang === lang)) continue;
    for (const tab of tabs) {
      const on = tab.dataset.lang === lang;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      for (const id of (tab.getAttribute("aria-controls") ?? "").split(" ")) {
        const panel = document.getElementById(id);
        if (panel) panel.hidden = !on;
      }
    }
  }
  focus?.focus();
}

for (const tabs of groups) {
  for (const [i, tab] of tabs.entries()) {
    tab.addEventListener("click", () => choose(tab.dataset.lang ?? DEFAULT_LANGUAGE));
    // Arrow keys move along the tabs, and Home and End go to either end, as
    // ARIA's tabs pattern has it.
    tab.addEventListener("keydown", (event) => {
      const last = tabs.length - 1;
      const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: last }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const to = tabs[(next + tabs.length) % tabs.length];
      choose(to.dataset.lang ?? DEFAULT_LANGUAGE, to);
    });
  }
}

// The playground: Rootling and std/json, from the page's import map,
// loaded on first use, run on each edit (playground.js, which the build
// also runs in Node).

const queryInput = /** @type {HTMLInputElement} */ (document.getElementById("play-query"));
const docInput = /** @type {HTMLTextAreaElement} */ (document.getElementById("play-doc"));
const docStatus = /** @type {HTMLElement} */ (document.getElementById("play-doc-status"));
const output = /** @type {HTMLElement} */ (document.getElementById("play-output"));
const count = /** @type {HTMLElement} */ (document.getElementById("play-count"));
const note = /** @type {HTMLElement} */ (document.getElementById("play-note"));

// More than this many matches show only the first ones, to keep typing
// quick on big documents.
const SHOWN = 500;

/** @type {Promise<import("./playground.js").Modules> | undefined} */
let loading;

function load() {
  // Names the import map resolves, kept in variables so TypeScript
  // doesn't look for them.
  const names = ["rootling", "@temperlang/std/json"];
  loading ??= Promise.all(names.map((name) => import(name))).then(([rootling, json]) => ({ rootling, json }));
  return loading;
}

/**
 * A span with a class and text.
 *
 * @param {string} cls
 * @param {string} text
 */
function span(cls, text) {
  const node = document.createElement("span");
  node.className = cls;
  node.textContent = text;
  return node;
}

/**
 * Shows what the playground found, as build.py writes it.
 *
 * @param {(Node | string)[]} body
 * @param {string} label
 * @param {string} counted
 */
function show(body, label, counted) {
  const pre = document.createElement("pre");
  pre.className = "term matches";
  pre.tabIndex = 0;
  pre.setAttribute("aria-label", label);
  pre.append(...body);
  output.replaceChildren(pre);
  count.textContent = counted;
}

// The last document parsed, so typing a query doesn't parse it again.
/** @type {{ text: string, parsed: { document: any } | { problem: string } } | undefined} */
let lastDocument;

// Each run waits for the library, so only the latest one shows.
let runs = 0;

/** Runs the query on the document, and shows the matches or the error. */
async function run() {
  const ticket = ++runs;
  const query = queryInput.value;
  const text = docInput.value;
  try {
    const modules = await load();
    if (ticket !== runs) return;
    if (lastDocument?.text !== text) lastDocument = { text, parsed: parse(modules, text) };
    const parsed = lastDocument.parsed;
    docStatus.textContent = "problem" in parsed ? `Not JSON: ${parsed.problem}` : "";
    docStatus.classList.toggle("bad", "problem" in parsed);
    const compiled = compile(modules, query);
    if ("error" in compiled) {
      const error = compiled.error;
      if (error.ok) return;
      show(
        [span("stderr", `${error.message}\n`), `  ${query}\n`, span("caret", `  ${caret(error.offset)}`)],
        "Why the query isn't valid",
        "",
      );
      queryInput.setAttribute("aria-invalid", "true");
    } else {
      queryInput.removeAttribute("aria-invalid");
      if ("problem" in parsed) {
        show([span("comp-note", "Fix the document to see matches.")], "No matches", "");
        return;
      }
      const result = select(modules, compiled.query, parsed.document);
      if (!result.ok) return;
      /** @type {(Node | string)[]} */
      const body = [];
      for (const { path, json } of result.nodes.slice(0, SHOWN)) {
        body.push(span("path", path), " = ", span("value", json), "\n");
      }
      if (result.nodes.length > SHOWN) body.push(span("comp-note", `and ${result.nodes.length - SHOWN} more\n`));
      if (result.nodes.length === 0) body.push(span("comp-note", "Nothing matches.\n"));
      const n = result.nodes.length;
      show(body, "The matches, each with its normalized path", `${n} ${n === 1 ? "node" : "nodes"}`);
    }
    note.textContent = "Run here, in your browser, by Rootling’s JavaScript build.";
  } catch (error) {
    show([span("stderr", String(error instanceof Error ? error.message : error) + "\n")], "Couldn't run the query", "");
  }
}

queryInput.addEventListener("input", run);
docInput.addEventListener("input", run);
for (const chip of /** @type {HTMLButtonElement[]} */ ([...document.querySelectorAll(".chip")])) {
  chip.addEventListener("click", () => {
    queryInput.value = chip.dataset.query ?? "";
    run();
    queryInput.focus();
  });
}
