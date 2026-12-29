# Segments and selectors

A query is a list of segments, applied in turn: each takes the nodes
the last one gave, and gives the nodes its selectors pick from each
(RFC 9535 §2.1.2). A query starts at the root, `$`, or in a filter
also at the current node, `@`.

A run of a query has its navigator and its document's root. Nothing,
a singular query that selects no node, is `nothing`, never null, since
a navigator's nodes may be null.

    class Run(public navigator: JsonNavigator, public root: LocatedNode) {}

    class Nothing extends HeldValue {}

C++ can't yet hold a class without an interface as an `AnyValue`, so
`Nothing`, and nodes of tests' own, have one.

    interface HeldValue {}

    let nothing: AnyValue = new Nothing();

    class PathQuery(
      public absolute: Boolean,
      public segments: List<Segment>,
    ) {

A singular query, which compiles only from the singular forms
`.name`, `['name']`, and `[index]`, selects at most one node, and can
be compared (§2.3.5.1).

      public get singular(): Boolean {
        for (let segment of segments) {
          if (!segment.singular) { return false; }
        }
        true
      }

      public select(run: Run, current: LocatedNode): List<LocatedNode> {
        var nodes: List<LocatedNode> = [if (absolute) { run.root } else { current }];
        for (let segment of segments) {
          let out = new ListBuilder<LocatedNode>();
          for (let node of nodes) { segment.select(node, run, out); }
          nodes = out.toList();
          if (nodes.isEmpty) { break; }
        }
        nodes
      }

A singular query's value, or `nothing`, walked without building
nodes, for comparisons and function arguments.

      public singularValue(run: Run, current: LocatedNode): AnyValue {
        let navigator = run.navigator;
        var value = if (absolute) { run.root.hostValue } else { current.hostValue };
        for (let segment of segments) {
          value = segment.selectors[0].child(navigator, value);
          if (value is Nothing) { break; }
        }
        value
      }
    }

A child segment applies its selectors to each node; a descendant
segment (`..`) to the node and each of its descendants, parents
before children and in document order (§2.5.2.2). `singular` says
whether it was written in a singular form, with no blanks in brackets.

    class Segment(
      public descendant: Boolean,
      public selectors: List<Selector>,
      public singular: Boolean,
    ) {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        for (let selector of selectors) { selector.select(node, run, out); }
        if (descendant) {
          let navigator = run.navigator;
          navigator.forEachChild(node.hostValue) { name: String?, i: Int, child: AnyValue =>
            select(new LocatedNode(child, navigator, node, name, i), run, out);
          }
        }
      }
    }

Objects may repeat a member name, which RFC 9535 doesn't expect (it
takes JSON as RFC 8259 describes it, where names should be unique).
Rootling sees only the last member of each name, as `std/json`'s
`propertyValueOrNull` does, and as most JSON parsers keep; navigators
give each name once.

## Selectors

Each selector adds the nodes it picks from one node to `out`. `child`
is the one node a name or index selector picks from a value, or `nothing`,
for singular queries; other selectors never get asked.

    interface Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void;
      public child(navigator: JsonNavigator, value: AnyValue): AnyValue { nothing }
    }

A name selector, `['name']` or `.name`, picks an object's member of
that name (§2.3.1).

    class NameSelector(public name: String) extends Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        let navigator = run.navigator;
        navigator.forMember(node.hostValue, name) { name: String?, i: Int, member: AnyValue =>
          out.add(new LocatedNode(member, navigator, node, name, i));
        }
      }

      public child(navigator: JsonNavigator, value: AnyValue): AnyValue {
        navigator.memberOr(value, name, nothing)
      }
    }

A wildcard, `*`, picks every member or element (§2.3.2).

    class WildcardSelector extends Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        let navigator = run.navigator;
        navigator.forEachChild(node.hostValue) { name: String?, i: Int, child: AnyValue =>
          out.add(new LocatedNode(child, navigator, node, name, i));
        }
      }
    }

An index selector, `[i]`, picks an array's element `i`, counting from
the end when it's negative (§2.3.3). Indices are within I-JSON's
±(2^53 − 1), so they're 64-bit, though arrays are shorter.

    class IndexSelector(public index: Int64) extends Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        let navigator = run.navigator;
        let value = node.hostValue;
        let i = arrayIndex(index, navigator.arrayLength(value));
        if (i >= 0) { out.add(new LocatedNode(navigator.element(value, i), navigator, node, null, i)); }
      }

      public child(navigator: JsonNavigator, value: AnyValue): AnyValue {
        let i = arrayIndex(index, navigator.arrayLength(value));
        if (i >= 0) { navigator.element(value, i) } else { nothing }
      }
    }

    /** The index in an array of `length` (-1 for no array) that `index` means, or -1. */
    let arrayIndex(index: Int64, length: Int): Int {
      let n = length.toInt64();
      let i = if (index < 0i64) { index + n } else { index };
      if (0i64 <= i && i < n) { i.toInt32Unsafe() } else { -1 }
    }

An array slice, `[start:end:step]`, picks elements from `start` up to
but not including `end`, `step` apart, backwards when `step` is
negative, and none when it's 0 (§2.3.4). Missing bounds are the
array's ends, and negative ones count from the end.

    class SliceSelector(
      public start: Int64?,
      public end: Int64?,
      public step: Int64,
    ) extends Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        let navigator = run.navigator;
        let value = node.hostValue;
        let length = navigator.arrayLength(value);
        if (length < 0 || step == 0i64) { return; }
        let n = length.toInt64();
        if (step > 0i64) {
          let lower = bound(start ?? 0i64, n, 0i64, n);
          let upper = bound(end ?? n, n, 0i64, n);
          var i = lower;
          while (i < upper) {
            let at = i.toInt32Unsafe();
            out.add(new LocatedNode(navigator.element(value, at), navigator, node, null, at));
            i += step;
          }
        } else {
          let upper = bound(start ?? n - 1i64, n, -1i64, n - 1i64);
          let lower = bound(end ?? -n - 1i64, n, -1i64, n - 1i64);
          var i = upper;
          while (lower < i) {
            let at = i.toInt32Unsafe();
            out.add(new LocatedNode(navigator.element(value, at), navigator, node, null, at));
            i += step;
          }
        }
      }
    }

    /** `index`, counted from the end if negative, within `[least, most]`. */
    let bound(index: Int64, length: Int64, least: Int64, most: Int64): Int64 {
      let i = if (index < 0i64) { length + index } else { index };
      i.max(least).min(most)
    }

A filter, `[?expression]`, picks the members or elements for which
the expression is true, each in turn the current node, `@` (§2.3.5).

    class FilterSelector(public test: LogicalExpr) extends Selector {
      public select(node: LocatedNode, run: Run, out: ListBuilder<LocatedNode>): Void {
        let navigator = run.navigator;
        navigator.forEachChild(node.hostValue) { name: String?, i: Int, child: AnyValue =>
          let candidate = new LocatedNode(child, navigator, node, name, i);
          if (test.test(run, candidate)) { out.add(candidate); }
        }
      }
    }

## Tests

RFC 9535 assumes member names are unique. When they aren't, Rootling
sees only the last of each name, everywhere.

    test("duplicate member names") {
      let doubled = "{\"a\": 1, \"a\": 2}";
      assert(run("$.a", doubled) == "[2] $['a']");
      assert(run("$.*", doubled) == "[2] $['a']");
      assert(run("$..*", doubled) == "[2] $['a']");
      assert(run("$[?length(@) == 1]", "[{\"a\": 1, \"a\": 2}]") == "[{\"a\":1,\"a\":2}] $[0]") {
        run("$[?length(@) == 1]", "[{\"a\": 1, \"a\": 2}]")
      };
      assert(pathsOf("$[?@ == $[1]]", "[{\"a\": 1, \"a\": 2}, {\"a\": 2}]") == "$[0] $[1]");
    }
