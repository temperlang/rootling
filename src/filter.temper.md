# Filter expressions

A filter's expression is true or false for each node it looks at
(RFC 9535 §2.3.5). It's built when the query compiles, already
checked, so evaluating it never fails.

    let { JsonSyntaxTree } = import("std/json");

    interface LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean;
    }

`||`, `&&`, and `!`, with the usual short cuts.

    class OrExpr(private left: LogicalExpr, private right: LogicalExpr) extends LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean {
        left.test(run, current) || right.test(run, current)
      }
    }

    class AndExpr(private left: LogicalExpr, private right: LogicalExpr) extends LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean {
        left.test(run, current) && right.test(run, current)
      }
    }

    class NotExpr(private operand: LogicalExpr) extends LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean {
        !operand.test(run, current)
      }
    }

A query as a test is true when it selects anything (§2.3.5.2).

    class ExistsExpr(private query: PathQuery) extends LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean {
        if (query.singular) {
          !(query.singularValue(run, current) is Nothing)
        } else {
          !query.select(run, current).isEmpty
        }
      }
    }

A function as a test gives a logical result, or nodes, which are true
when there are any (§2.4.2). A result of another type than declared,
which only an extension could give, is false.

    class FunctionTest(private call: FunctionCall, private nodes: Boolean) extends LogicalExpr {
      public test(run: Run, current: LocatedNode): Boolean {
        let result = call.evaluate(run, current);
        if (nodes) {
          result is NodesArg && !result.nodes.isEmpty
        } else {
          result is LogicalArg && result.value
        }
      }
    }

## Comparisons

Each side of a comparison is a value, or Nothing when a
singular query selects no node or a function gives none (§2.3.5.2.2).
Two Nothings are equal; Nothing equals no value. Nothing is `nothing`
here, not null, since a navigator's nodes may be null.

    let opEq = 0;
    let opNe = 1;
    let opLt = 2;
    let opLe = 3;
    let opGt = 4;
    let opGe = 5;

    class CompareExpr extends LogicalExpr {
      private op: Int;
      private left: ValueExpr;
      private right: ValueExpr;
      private leftCall: FunctionCall?;
      private rightCall: FunctionCall?;

      public constructor(op: Int, left: ValueExpr, right: ValueExpr) {
        this.op = op;
        this.left = left;
        this.right = right;
        this.leftCall = left.call;
        this.rightCall = right.call;
      }

A function's value brings its own navigator, so it's read apart.

      public test(run: Run, current: LocatedNode): Boolean {
        let lc = leftCall;
        let la = if (lc == null) { null } else { lc.valueOf(run, current) };
        let a = if (la == null) { left.valueOf(run, current) } else { la.hostValue };
        let na = if (la == null) { left.navigatorOf(run) } else { la.navigator };
        let ka = if (la == null) { left.kindOf(na, a) } else { la.kind };
        let rc = rightCall;
        let rb = if (rc == null) { null } else { rc.valueOf(run, current) };
        let b = if (rb == null) { right.valueOf(run, current) } else { rb.hostValue };
        let nb = if (rb == null) { right.navigatorOf(run) } else { rb.navigator };
        let kb = if (rb == null) { right.kindOf(nb, b) } else { rb.kind };
        when (op) {
          opEq -> sameValue(na, ka, a, nb, kb, b);
          opNe -> !sameValue(na, ka, a, nb, kb, b);
          opLt -> lessValue(na, ka, a, nb, kb, b);
          opLe -> lessValue(na, ka, a, nb, kb, b) || sameValue(na, ka, a, nb, kb, b);
          opGt -> lessValue(nb, kb, b, na, ka, a);
          else -> lessValue(nb, kb, b, na, ka, a) || sameValue(na, ka, a, nb, kb, b);
        }
      }
    }

Each side is read by its own navigator: the run's for a query,
`std/json`'s for a literal, and a function's result's own. A literal's
kind is known when the query compiles.

A comparable is a literal, a singular query, or a function that gives
a value, which is read through its `call`, not `valueOf`.

    interface ValueExpr {
      public valueOf(run: Run, current: LocatedNode): AnyValue;
      public navigatorOf(run: Run): JsonNavigator { jsonTreeNavigator }
      public kindOf(navigator: JsonNavigator, value: AnyValue): Int {
        if (value is Nothing) { kindNothing } else { navigator.kind(value) }
      }
      public get call(): FunctionCall? { null }
    }

    class LiteralValue extends ValueExpr {
      private value: JsonSyntaxTree;
      private kind: Int;

      public constructor(value: JsonSyntaxTree) {
        this.value = value;
        this.kind = jsonTreeNavigator.kind(value);
      }

      public valueOf(run: Run, current: LocatedNode): AnyValue { value }
      public kindOf(navigator: JsonNavigator, value: AnyValue): Int { kind }
    }

    class QueryValue(private query: PathQuery) extends ValueExpr {
      public valueOf(run: Run, current: LocatedNode): AnyValue {
        query.singularValue(run, current)
      }

      public navigatorOf(run: Run): JsonNavigator { run.navigator }
    }

    class FunctionValue(private function: FunctionCall) extends ValueExpr {
      // Never called: comparisons and arguments read `call`.
      public valueOf(run: Run, current: LocatedNode): AnyValue { panic() }
      public get call(): FunctionCall? { function }
    }

## Function calls

A call evaluates its arguments, each already converted to its
parameter's type when the query compiled (§2.4.3), then the function.
Its name and result type are as the query compiled them.

    class FunctionCall(
      private function: JsonPathFunction,
      public name: String,
      public result: FunctionType,
      private arguments: List<ArgumentExpr>,
    ) {
      public evaluate(run: Run, current: LocatedNode): FunctionArg {
        let values = new ListBuilder<FunctionArg>();
        for (let argument of arguments) { values.add(argument.evaluate(run, current)); }
        function.call(values.toList())
      }

A value function's result, or Nothing if it gave something else.

      public valueOf(run: Run, current: LocatedNode): ValueArg {
        let result = evaluate(run, current);
        if (result is ValueArg) { result } else { ValueArg.ofTree(null) }
      }
    }

    interface ArgumentExpr {
      public evaluate(run: Run, current: LocatedNode): FunctionArg;
    }

A value is passed as its navigator has it, uncopied.

    class ValueArgument(private value: ValueExpr) extends ArgumentExpr {
      public evaluate(run: Run, current: LocatedNode): FunctionArg {
        let call = value.call;
        if (call != null) { return call.valueOf(run, current); }
        new ValueArg(value.valueOf(run, current), value.navigatorOf(run))
      }
    }

    class LogicalArgument(private logical: LogicalExpr) extends ArgumentExpr {
      public evaluate(run: Run, current: LocatedNode): FunctionArg {
        new LogicalArg(logical.test(run, current))
      }
    }

    class NodesArgument(private query: PathQuery) extends ArgumentExpr {
      public evaluate(run: Run, current: LocatedNode): FunctionArg {
        new NodesArg(query.select(run, current))
      }
    }

A function's nodes as an argument, or none if it gave something else.

    class CallArgument(private call: FunctionCall) extends ArgumentExpr {
      public evaluate(run: Run, current: LocatedNode): FunctionArg {
        let result = call.evaluate(run, current);
        if (result is NodesArg) { result } else { new NodesArg([]) }
      }
    }
