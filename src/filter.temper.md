# Filter expressions

A filter's expression is true or false for each node it looks at
(RFC 9535 §2.3.5). It's built when the query compiles, already
checked, so evaluating it never fails.

    let { JsonSyntaxTree } = import("std/json");

    interface LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean;
    }

`||`, `&&`, and `!`, with the usual short cuts.

    class OrExpr(private left: LogicalExpr, private right: LogicalExpr) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        left.test(root, current) || right.test(root, current)
      }
    }

    class AndExpr(private left: LogicalExpr, private right: LogicalExpr) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        left.test(root, current) && right.test(root, current)
      }
    }

    class NotExpr(private operand: LogicalExpr) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        !operand.test(root, current)
      }
    }

A query as a test is true when it selects anything (§2.3.5.2).

    class ExistsExpr(private query: PathQuery) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        if (query.singular) {
          query.singularValue(root, current) != null
        } else {
          !query.select(root, current).isEmpty
        }
      }
    }

A function as a test gives a logical result, or nodes, which are true
when there are any (§2.4.2). A result of another type than declared,
which only an extension could give, is false.

    class FunctionTest(private call: FunctionCall, private nodes: Boolean) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        let result = call.evaluate(root, current);
        if (nodes) {
          result is NodesArg && !result.nodes.isEmpty
        } else {
          result is LogicalArg && result.value
        }
      }
    }

## Comparisons

Each side of a comparison is a value, or Nothing (null here) when a
singular query selects no node or a function gives none (§2.3.5.2.2).
Two Nothings are equal; Nothing equals no value.

    let opEq = 0;
    let opNe = 1;
    let opLt = 2;
    let opLe = 3;
    let opGt = 4;
    let opGe = 5;

    class CompareExpr(
      private op: Int,
      private left: ValueExpr,
      private right: ValueExpr,
    ) extends LogicalExpr {
      public test(root: LocatedNode, current: LocatedNode): Boolean {
        let a = left.valueOf(root, current);
        let b = right.valueOf(root, current);
        when (op) {
          opEq -> nothingOrEqual(a, b);
          opNe -> !nothingOrEqual(a, b);
          opLt -> nothingOrLess(a, b);
          opLe -> nothingOrLess(a, b) || nothingOrEqual(a, b);
          opGt -> nothingOrLess(b, a);
          else -> nothingOrLess(b, a) || nothingOrEqual(a, b);
        }
      }
    }

    let nothingOrEqual(a: JsonSyntaxTree?, b: JsonSyntaxTree?): Boolean {
      if (a == null) { b == null } else if (b == null) { false } else { jsonEqual(a, b) }
    }

    let nothingOrLess(a: JsonSyntaxTree?, b: JsonSyntaxTree?): Boolean {
      a != null && b != null && jsonLess(a, b)
    }

A comparable is a literal, a singular query, or a function that gives
a value.

    interface ValueExpr {
      public valueOf(root: LocatedNode, current: LocatedNode): JsonSyntaxTree?;
    }

    class LiteralValue(private value: JsonSyntaxTree) extends ValueExpr {
      public valueOf(root: LocatedNode, current: LocatedNode): JsonSyntaxTree? { value }
    }

    class QueryValue(private query: PathQuery) extends ValueExpr {
      public valueOf(root: LocatedNode, current: LocatedNode): JsonSyntaxTree? {
        query.singularValue(root, current)
      }
    }

    class FunctionValue(private call: FunctionCall) extends ValueExpr {
      public valueOf(root: LocatedNode, current: LocatedNode): JsonSyntaxTree? {
        let result = call.evaluate(root, current);
        if (result is ValueArg) { result.value } else { null }
      }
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
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg {
        let values = new ListBuilder<FunctionArg>();
        for (let argument of arguments) { values.add(argument.evaluate(root, current)); }
        function.call(values.toList())
      }
    }

    interface ArgumentExpr {
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg;
    }

    class ValueArgument(private value: ValueExpr) extends ArgumentExpr {
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg {
        new ValueArg(value.valueOf(root, current))
      }
    }

    class LogicalArgument(private logical: LogicalExpr) extends ArgumentExpr {
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg {
        new LogicalArg(logical.test(root, current))
      }
    }

    class NodesArgument(private query: PathQuery) extends ArgumentExpr {
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg {
        new NodesArg(query.select(root, current))
      }
    }

A function's nodes as an argument, or none if it gave something else.

    class CallArgument(private call: FunctionCall) extends ArgumentExpr {
      public evaluate(root: LocatedNode, current: LocatedNode): FunctionArg {
        let result = call.evaluate(root, current);
        if (result is NodesArg) { result } else { new NodesArg([]) }
      }
    }
