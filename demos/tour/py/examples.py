"""The site's section examples, from Python.

Each `snippet:` block is shown on the site under its section, beside the
same example in every other language; demos/run.py runs this program in
each language and checks it prints demos/tour/examples.txt.
"""

from rootling import IndexElement, JsonPath, JsonPathError, NameElement
from temper_std.json import JsonSyntaxTree, JsonTextProducer, parse_json


def json(value: JsonSyntaxTree) -> str:
    """A std/json tree as JSON text."""
    out = JsonTextProducer()
    value.produce(out)
    return out.to_json_string()


def show(query: str, document: JsonSyntaxTree) -> None:
    """Runs a query on a document, printing each node's path and value."""
    print(query)
    for node in JsonPath.compile(query).nodes(document):
        print(f"  {node.path} = {json(node.value)}")


# snippet: check
# Check queries people type, say in a settings form, before saving them.
# Compiling is the check: a query that compiles is ready to run.
for query in [
    "$.store.book[0].title",
    "$.store.book[01]",
    "$['store'",
    "$..book[?length(@.*) > 1]",
    "$..book[?match(@.title, 'M.*') == true]",
]:
    print(query)
    try:
        JsonPath.compile(query)
        print("  ok")
    except JsonPathError as error:
        print(f"  error at {error.offset}: {error.message}")
# end snippet
print()

# snippet: paths
# Each node knows its normalized path, as text or as names and indexes,
# here made into a JSON Pointer (RFC 6901).
notes = parse_json("""{"it's": {"a/b": [10, 20]}, "~ok": true}""")
for node in JsonPath.compile("$..*").nodes(notes):
    pointer = ""
    for element in node.path.elements:
        if isinstance(element, NameElement):
            pointer += "/" + element.name.replace("~", "~0").replace("/", "~1")
        elif isinstance(element, IndexElement):
            pointer += f"/{element.index}"
    print(f"{node.path} {pointer}")
# end snippet
print()

# snippet: regex
# match() matches a whole string and search() any part, with I-Regexps
# (RFC 9485), the same everywhere: `.` is any character but a line
# break. A pattern that isn't an I-Regexp matches nothing.
titles = parse_json(r'["Moby-Dick", "moby dick", "Dick Tracy", "Moby\nDick"]')
show("$[?match(@, '[Mm]oby.Dick')]", titles)
show("$[?search(@, 'Dick')]", titles)
show("$[?match(@, 'Dick')]", titles)
show("$[?search(@, 'Dick(')]", titles)
# end snippet
print()

# snippet: numbers
# Numbers compare by value, exactly, with no rounding through doubles.
numbers = parse_json("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]")
show("$[?@ == 1]", numbers)
show("$[?@ == 100]", numbers)
show("$[?@ == 9007199254740993]", numbers)
# end snippet
