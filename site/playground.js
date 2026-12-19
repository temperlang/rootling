// @ts-check
// Runs JSONPath queries on a JSON document with Rootling, for the page's
// playground (app.js) and, the same way, in Node for the build
// (playground-node.mjs), which checks what it gives against the tour's
// transcript in every language.

/**
 * A query's result: every node it selects, with its normalized path and
 * its value as JSON text, or, for a query that isn't valid RFC 9535, the
 * error, with its offset in code points from the query's start.
 *
 * @typedef {{ query: string, ok: true, nodes: { path: string, json: string }[] }
 *   | { query: string, ok: false, message: string, offset: number }} Result
 */

/**
 * The modules the playground needs, by what the page's import map calls
 * them.
 *
 * @typedef {{ rootling: Record<string, any>, json: Record<string, any> }} Modules
 */

/**
 * Compiles a query, as `JsonPath.compile` does, giving the compiled query,
 * or the error as a result.
 *
 * @param {Modules} modules
 * @param {string} text
 * @returns {{ query: any } | { error: Result }}
 */
export function compile(modules, text) {
  const { JsonPath, JsonPathError } = modules.rootling;
  try {
    return { query: JsonPath.compile(text) };
  } catch (error) {
    if (!(error instanceof JsonPathError)) throw error;
    const { message, offset } = /** @type {{ message: string, offset: number }} */ (error);
    return { error: { query: text, ok: false, message, offset } };
  }
}

/**
 * Parses a JSON document with std/json, as the tour does, giving the
 * tree, or what's wrong with the text.
 *
 * @param {Modules} modules
 * @param {string} text
 * @returns {{ document: any } | { problem: string }}
 */
export function parse(modules, text) {
  const { JsonSyntaxError, parseJson } = modules.json;
  try {
    return { document: parseJson(text) };
  } catch (error) {
    if (!(error instanceof JsonSyntaxError)) throw error;
    return { problem: /** @type {{ problem: string }} */ (error).problem };
  }
}

/**
 * Runs a compiled query on a parsed document.
 *
 * @param {Modules} modules
 * @param {any} query
 * @param {any} document
 * @returns {Result}
 */
export function select(modules, query, document) {
  const { JsonTextProducer } = modules.json;
  /** @type {{ path: string, json: string }[]} */
  const nodes = [];
  for (const node of query.nodes(document)) {
    const out = new JsonTextProducer();
    node.value.produce(out);
    nodes.push({ path: node.path.toString(), json: out.toJsonString() });
  }
  return { query: query.text, ok: true, nodes };
}

/**
 * The line under a query that points at an offset, in code points, as the
 * tour prints it.
 *
 * @param {number} offset
 */
export function caret(offset) {
  return `${" ".repeat(offset)}^`;
}
