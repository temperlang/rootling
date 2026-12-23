// The site's section examples, from C#.
//
// Each `snippet:` block is shown on the site under its section, beside the
// same example in every other language; demos/run.py runs this program in
// each language and checks it prints demos/tour/examples.txt.

using System;
using System.Text;
using Rootling;
using TemperLang.Std.Json;

// snippet: check
// Check queries people type, say in a settings form, before saving them.
// Compiling is the check: a query that compiles is ready to run.
foreach (var query in new[]
{
    "$.store.book[0].title",
    "$.store.book[01]",
    "$['store'",
    "$..book[?length(@.*) > 1]",
    "$..book[?match(@.title, 'M.*') == true]",
})
{
    Console.WriteLine(query);
    try
    {
        JsonPath.Compile(query);
        Console.WriteLine("  ok");
    }
    catch (JsonPathException error)
    {
        Console.WriteLine($"  error at {error.Offset}: {error.Message}");
    }
}
// end snippet
Console.WriteLine();

// snippet: paths
// Each node knows its normalized path, as text or as names and indexes,
// here made into a JSON Pointer (RFC 6901).
var notes = JsonGlobal.ParseJson(@"{""it's"": {""a/b"": [10, 20]}, ""~ok"": true}");
foreach (var node in JsonPath.Compile("$..*").Nodes(notes))
{
    var pointer = new StringBuilder();
    foreach (var element in node.Path.Elements)
    {
        switch (element)
        {
            case NameElement name:
                pointer.Append('/').Append(name.Name.Replace("~", "~0").Replace("/", "~1"));
                break;
            case IndexElement index:
                pointer.Append('/').Append(index.Index);
                break;
        }
    }
    Console.WriteLine($"{node.Path} {pointer}");
}
// end snippet
Console.WriteLine();

// snippet: regex
// match() matches a whole string and search() any part, with I-Regexps
// (RFC 9485), the same everywhere: `.` is any character but a line
// break. A pattern that isn't an I-Regexp matches nothing.
var titles = JsonGlobal.ParseJson(@"[""Moby-Dick"", ""moby dick"", ""Dick Tracy"", ""Moby\nDick""]");
Show("$[?match(@, '[Mm]oby.Dick')]", titles);
Show("$[?search(@, 'Dick')]", titles);
Show("$[?match(@, 'Dick')]", titles);
Show("$[?search(@, 'Dick(')]", titles);
// end snippet
Console.WriteLine();

// snippet: numbers
// Numbers compare by value, exactly, with no rounding through doubles.
var numbers = JsonGlobal.ParseJson("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]");
Show("$[?@ == 1]", numbers);
Show("$[?@ == 100]", numbers);
Show("$[?@ == 9007199254740993]", numbers);
// end snippet

// A std/json tree as JSON text.
static string Json(IJsonSyntaxTree value)
{
    var output = new JsonTextProducer();
    value.Produce(output);
    return output.ToJsonString();
}

// Runs a query on a document, printing each node's path and value.
static void Show(string query, IJsonSyntaxTree document)
{
    Console.WriteLine(query);
    foreach (var node in JsonPath.Compile(query).Nodes(document))
    {
        Console.WriteLine($"  {node.Path} = {Json(node.Value)}");
    }
}
