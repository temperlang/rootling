// A tour of Rootling, from C#: `jpath`, a small `jq`-like command that
// queries JSON with JSONPath.
//
// The same program exists for each language Rootling supports, and they
// all print the same text for the same arguments. See demos/README.md for
// how to run them.

using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using Rootling;
using TemperLang.Std.Json;

const string usage = "usage: jpath [--values | --first] [-f FILE] QUERY...\n";

// Options first or anywhere: a query always starts with `$`.
var mode = "nodes";
string? file = null;
var texts = new List<string>();
for (var i = 0; i < args.Length; i += 1)
{
    var arg = args[i];
    if (arg == "--values" || arg == "--first")
    {
        mode = arg.Substring(2);
    }
    else if (arg == "-f" && i + 1 < args.Length)
    {
        i += 1;
        file = args[i];
    }
    else if (arg.StartsWith("-"))
    {
        Console.Error.Write($"jpath: unknown option {arg}\n{usage}");
        return 2;
    }
    else
    {
        texts.Add(arg);
    }
}
if (texts.Count == 0)
{
    Console.Error.Write(usage);
    return 2;
}

// snippet: compile
// Compile every query first, so a mistake costs no output. Each error
// says why and where, in code points from the query's start.
var queries = new List<JsonPath>();
var invalid = false;
foreach (var text in texts)
{
    try
    {
        queries.Add(JsonPath.Compile(text));
    }
    catch (JsonPathException error)
    {
        Console.Error.Write($"jpath: {error.Message}\n  {text}\n  {new string(' ', error.Offset)}^\n");
        invalid = true;
    }
}
if (invalid)
{
    return 2;
}
// end snippet

string source;
try
{
    source = file == null
        ? new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false)).ReadToEnd()
        : File.ReadAllText(file);
}
catch (IOException)
{
    Console.Error.Write($"jpath: can't read {file}\n");
    return 1;
}
IJsonSyntaxTree document;
try
{
    document = JsonGlobal.ParseJson(source);
}
catch (JsonSyntaxException error)
{
    Console.Error.Write($"jpath: not JSON: {error.Problem}\n");
    return 1;
}

// snippet: run
// Run each query on the document: every node with its normalized path,
// only the values, or only the first node.
foreach (var query in queries)
{
    Console.WriteLine($"# {query.Text}");
    if (mode == "values")
    {
        foreach (var value in query.Values(document))
        {
            Console.WriteLine(Json(value));
        }
    }
    else if (mode == "first")
    {
        var nodes = query.Nodes(document);
        if (nodes.Count > 0)
        {
            Console.WriteLine($"{nodes[0].Path} = {Json(nodes[0].Value)}");
        }
    }
    else
    {
        foreach (var node in query.Nodes(document))
        {
            Console.WriteLine($"{node.Path} = {Json(node.Value)}");
        }
    }
}
return 0;
// end snippet

// A std/json tree as JSON text.
static string Json(IJsonSyntaxTree value)
{
    var output = new JsonTextProducer();
    value.Produce(output);
    return output.ToJsonString();
}
