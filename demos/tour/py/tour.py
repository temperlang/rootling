"""A tour of Rootling, from Python: `jpath`, a small `jq`-like command
that queries JSON with JSONPath.

The same program exists for each language Rootling supports, and they
all print the same text for the same arguments. See demos/README.md for
how to run them.
"""

import json
import sys
from typing import NoReturn

from rootling import JsonPath, JsonPathError, JsonValueNavigator

USAGE = "usage: jpath [--values | --first] [-f FILE] QUERY...\n"


def fail(message: str, status: int) -> NoReturn:
    """Prints a mistake in how jpath was run, and exits."""
    sys.stderr.write(f"jpath: {message}\n")
    sys.exit(status)


def compact(value: object) -> str:
    """A JSON value as compact JSON text."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def main() -> None:
    # Options first or anywhere: a query always starts with `$`.
    mode = "nodes"
    file = None
    texts = []
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("--values", "--first"):
            mode = arg[2:]
        elif arg == "-f" and i + 1 < len(args):
            i += 1
            file = args[i]
        elif arg.startswith("-"):
            sys.stderr.write(f"jpath: unknown option {arg}\n{USAGE}")
            sys.exit(2)
        else:
            texts.append(arg)
        i += 1
    if not texts:
        sys.stderr.write(USAGE)
        sys.exit(2)

    # snippet: compile
    # Compile every query first, so a mistake costs no output. Each error
    # says why and where, in code points from the query's start.
    queries = []
    invalid = False
    for text in texts:
        try:
            queries.append(JsonPath.compile(text))
        except JsonPathError as error:
            sys.stderr.write(f"jpath: {error.message}\n  {text}\n  {' ' * error.offset}^\n")
            invalid = True
    if invalid:
        sys.exit(2)
    # end snippet

    try:
        if file is None:
            source = sys.stdin.buffer.read().decode("utf-8")
        else:
            with open(file, encoding="utf-8") as f:
                source = f.read()
    except OSError:
        fail(f"can't read {file}", 1)
    try:
        document = json.loads(source)
    except ValueError:
        fail("not JSON", 1)

    # snippet: run
    # Run each query on the document, as json.loads gives it, which
    # JsonValueNavigator reads in place: every node with its normalized
    # path, only the values, or only the first node.
    navigator = JsonValueNavigator()
    for query in queries:
        print(f"# {query.text}")
        if mode == "values":
            for value in query.values_in(document, navigator):
                print(compact(value))
        elif mode == "first":
            nodes = query.nodes_in(document, navigator)
            if nodes:
                print(f"{nodes[0].path} = {compact(nodes[0].host_value)}")
        else:
            for node in query.nodes_in(document, navigator):
                print(f"{node.path} = {compact(node.host_value)}")
    # end snippet


if __name__ == "__main__":
    main()
