// @ts-check

import {
  kindArray, kindFalse, kindFloat, kindInteger, kindNull, kindNumberText, kindObject, kindString, kindTrue, treeOf,
} from "./rootling.internal.js";

/**
 * @typedef {import("./rootling.internal.js").ChildVisitor} ChildVisitor
 * @typedef {import("@temperlang/std/json").JsonSyntaxTree} JsonSyntaxTree
 */

const hasOwn = Object.prototype.hasOwnProperty;
const int64Min = -(2n ** 63n);
const int64Max = 2n ** 63n - 1n;

/**
 * Whether a node is a JSON object: any object but an array or null.
 * @param {unknown} node
 * @returns {node is Record<string, unknown>}
 */
function isObject(node) {
  return typeof node === "object" && node !== null && !Array.isArray(node);
}

/**
 * JSON text as JavaScript's own values, for tests.
 * @param {string} text
 * @returns {unknown}
 */
export const jsonValueOf = (text) => JSON.parse(text);

/**
 * Rootling's JsonValueNavigator for JavaScript: walks values as
 * `JSON.parse` gives them (plain objects, arrays, strings, numbers,
 * booleans, and null). Not a JsonNavigator subclass: connected code
 * loads before it.
 */
export class JsonValueNavigator {
  /**
   * @param {unknown} node
   * @returns {number}
   */
  kind(node) {
    switch (typeof node) {
      case "string":
        return kindString;
      case "number":
        // JSON.parse makes every number a double; whole ones that are
        // exact are integers, as std/json parses them.
        return Number.isSafeInteger(node) ? kindInteger : kindFloat;
      case "boolean":
        return node ? kindTrue : kindFalse;
      case "object":
        return node === null ? kindNull : Array.isArray(node) ? kindArray : kindObject;
      case "bigint":
        return node >= int64Min && node <= int64Max ? kindInteger : kindNumberText;
      default:
        return kindNull;
    }
  }

  /**
   * @param {unknown} node
   * @param {string} name
   * @param {unknown} missing
   * @returns {unknown}
   */
  memberOr(node, name, missing) {
    // Own members only, so `constructor` isn't found on every object.
    if (isObject(node)) {
      const value = node[name];
      if (value !== undefined && hasOwn.call(node, name)) return value;
    }
    return missing;
  }

  /**
   * @param {unknown} node
   * @param {string} name
   * @param {ChildVisitor} visit
   */
  forMember(node, name, visit) {
    if (isObject(node)) {
      const value = node[name];
      if (value !== undefined && hasOwn.call(node, name)) visit(name, 0, value);
    }
  }

  /**
   * @param {unknown} node
   * @param {ChildVisitor} visit
   */
  forEachChild(node, visit) {
    if (Array.isArray(node)) {
      for (let i = 0; i < node.length; i += 1) visit(null, i, node[i]);
    } else if (isObject(node)) {
      for (const name of Object.keys(node)) visit(name, 0, node[name]);
    }
  }

  /**
   * @param {unknown} node
   * @returns {number}
   */
  arrayLength(node) {
    return Array.isArray(node) ? node.length : -1;
  }

  /**
   * @param {unknown} node
   * @param {number} index
   * @returns {unknown}
   */
  element(node, index) {
    return /** @type {unknown[]} */ (node)[index];
  }

  /**
   * @param {unknown} node
   * @returns {number}
   */
  memberCount(node) {
    return Object.keys(/** @type {object} */ (node)).length;
  }

  /**
   * @param {unknown} node
   * @returns {string}
   */
  stringOf(node) {
    return /** @type {string} */ (node);
  }

  /**
   * @param {unknown} node
   * @returns {bigint}
   */
  integerOf(node) {
    return typeof node === "bigint" ? node : BigInt(/** @type {number} */ (node));
  }

  /**
   * @param {unknown} node
   * @returns {number}
   */
  floatOf(node) {
    return /** @type {number} */ (node);
  }

  /**
   * @param {unknown} node
   * @returns {string}
   */
  numberTextOf(node) {
    return String(node);
  }

  /**
   * @param {unknown} node
   * @returns {JsonSyntaxTree}
   */
  toTree(node) {
    return treeOf(this, node);
  }
}
