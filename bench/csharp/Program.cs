// Times JSONPath libraries in C#, for scripts/bench.py.
//
//     dotnet bin/Release/net6.0/Bench.dll check PLAN
//     dotnet bin/Release/net6.0/Bench.dll time PLAN
//     dotnet bin/Release/net6.0/Bench.dll cts LIBRARY FILE SKIP
//     dotnet bin/Release/net6.0/Bench.dll mem LIBRARY TASK FILE QUERY
//
// See ../README.md for the plans and what each task does.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using TemperLang.Std.Json;
using JsonValueNavigator = Rootling.JsonValueNavigator;
using NetPath = Json.Path.JsonPath;
using RootlingPath = Rootling.JsonPath;

var stdout = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = false };
var mode = args[0];
if (mode == "mem")
{
    var text = File.ReadAllText(args[3]);
    if (args[1] == "none")
    {
        stdout.WriteLine(text.Length);
    }
    else
    {
        var lib = Make(args[1]);
        var doc = lib.Load(text);
        if (args[2] == "query") stdout.WriteLine(lib.Run(lib.Compile(args[4]), doc).Count);
    }
    stdout.Flush();
    return;
}
if (mode == "cts")
{
    var lib = Make(args[1]);
    var lines = File.ReadAllText(args[2]).Split('\n');
    for (var i = int.Parse(args[3]); i < lines.Length / 2; i += 1)
    {
        string line;
        try
        {
            var selector = JsonSerializer.Deserialize<string>(lines[2 * i])!;
            line = Once(lib, selector, lib.Load(lines[2 * i + 1]));
        }
        catch (Exception error)
        {
            line = "error\t" + OneLine(error);
        }
        stdout.WriteLine(line);
        stdout.Flush();
    }
    return;
}
var jobs = File.ReadAllText(args[1]).Split('\n').Where(line => line.Length > 0).Select(line => line.Split('\t')).ToList();
var made = new Dictionary<string, Library>();
var docs = new Dictionary<string, object?>();
Library Lib(string name) => made.TryGetValue(name, out var lib) ? lib : made[name] = Make(name);
object? Doc(string name, string path)
{
    var key = name + "\t" + path;
    return docs.TryGetValue(key, out var doc) ? doc : docs[key] = Lib(name).Load(File.ReadAllText(path));
}
if (mode == "check")
{
    foreach (var job in jobs)
    {
        stdout.WriteLine(Once(Lib(job[0]), job[2], Doc(job[0], job[3])));
        stdout.Flush();
    }
    return;
}
var head = jobs[0][0].Split(' ').Select(x => double.Parse(x, CultureInfo.InvariantCulture)).ToArray();
foreach (var job in jobs.Skip(1))
{
    var lib = Lib(job[0]);
    string task = job[1], text = job[3], path = job[4];
    Func<long> op;
    if (task == "load")
    {
        var source = File.ReadAllText(path);
        op = () => lib.Load(source) is null ? 0 : 1;
    }
    else if (task == "compile")
    {
        op = () => lib.Compile(text) is null ? 0 : 1;
    }
    else
    {
        var query = lib.Compile(text);
        var doc = Doc(job[0], path);
        op = () => lib.Count(query, doc);
    }
    stdout.WriteLine(Measure(op, head[0], head[1], (int)head[2], head[3]));
    stdout.Flush();
}

static Library Make(string name) => name switch
{
    "rootling" => new RootlingLibrary(),
    "rootling-values" => new RootlingValuesLibrary(),
    "JsonPath.Net" => new NetLibrary(),
    _ => throw new ArgumentException(name),
};

static string OneLine(Exception error)
{
    var text = (error.GetType().Name + ": " + error.Message).Replace('\n', ' ').Replace('\t', ' ');
    return text.Length > 300 ? text[..300] : text;
}

static string Once(Library lib, string text, object? doc)
{
    try
    {
        return "ok\t" + lib.Dump(lib.Run(lib.Compile(text), doc));
    }
    catch (Exception error)
    {
        return "error\t" + OneLine(error);
    }
}

static string Measure(Func<long> op, double warmupMs, double sampleMs, int maxSamples, double budgetMs)
{
    long count = 0, check;
    var clock = Stopwatch.StartNew();
    double elapsed;
    for (;;)
    {
        check = op();
        count += 1;
        elapsed = clock.Elapsed.TotalSeconds;
        if (elapsed * 1000 >= warmupMs && count >= 2) break;
    }
    var perOp = elapsed / count;
    var inner = Math.Max(1L, (long)Math.Round(sampleMs / 1000 / perOp));
    var samples = (int)Math.Max(3, Math.Min(maxSamples, (long)(budgetMs / 1000 / (perOp * inner))));
    var times = new List<string>();
    long sink = 0;
    for (var s = 0; s < samples; s += 1)
    {
        GC.Collect();
        var begin = Stopwatch.StartNew();
        for (long i = 0; i < inner; i += 1) sink += op();
        times.Add((begin.Elapsed.TotalSeconds / inner).ToString("e9", CultureInfo.InvariantCulture));
    }
    GC.KeepAlive(sink);
    return $"{inner}\t{check}\t{string.Join(" ", times)}";
}

/// <summary>One library: load (JSON text to its document), compile, run, and dump.</summary>
abstract class Library
{
    public abstract object? Load(string text);
    public abstract object Compile(string text);
    public abstract IReadOnlyList<object?> Run(object query, object? doc);
    public abstract string Dump(IReadOnlyList<object?> values);
    // What's timed: how many values a query selects.
    public virtual long Count(object query, object? doc) => Run(query, doc).Count;
}

sealed class RootlingLibrary : Library
{
    public override object? Load(string text) => JsonGlobal.ParseJson(text);
    public override object Compile(string text) => RootlingPath.Compile(text);
    public override IReadOnlyList<object?> Run(object query, object? doc) =>
        (IReadOnlyList<object?>)((RootlingPath)query).Values((IJsonSyntaxTree)doc!);
    public override string Dump(IReadOnlyList<object?> values)
    {
        var parts = values.Select(value =>
        {
            var output = new JsonTextProducer();
            ((IJsonSyntaxTree)value!).Produce(output);
            return output.ToJsonString();
        });
        return "[" + string.Join(",", parts) + "]";
    }
}

/// <summary>
/// Rootling on System.Text.Json's own values, JsonDocument's JsonElements,
/// through the connected navigator. Documents are left undisposed, as
/// they're kept for the run.
/// </summary>
sealed class RootlingValuesLibrary : Library
{
    static readonly JsonValueNavigator Navigator = new();
    public override object? Load(string text) => JsonDocument.Parse(text).RootElement;
    public override object Compile(string text) => RootlingPath.Compile(text);
    public override IReadOnlyList<object?> Run(object query, object? doc) =>
        (IReadOnlyList<object?>)((RootlingPath)query).ValuesIn(doc!, Navigator);
    public override string Dump(IReadOnlyList<object?> values) =>
        "[" + string.Join(",", values.Select(value => ((JsonElement)value!).GetRawText())) + "]";
}

/// <summary>JsonPath.Net, on System.Text.Json's JsonNode.</summary>
sealed class NetLibrary : Library
{
    public override object? Load(string text) => JsonNode.Parse(text);
    public override object Compile(string text) => NetPath.Parse(text);
    public override IReadOnlyList<object?> Run(object query, object? doc) =>
        ((NetPath)query).Evaluate((JsonNode?)doc!).Matches.Select(match => (object?)match.Value).ToList();
    public override long Count(object query, object? doc) => ((NetPath)query).Evaluate((JsonNode?)doc!).Matches.Count;
    public override string Dump(IReadOnlyList<object?> values) =>
        "[" + string.Join(",", values.Select(value => ((JsonNode?)value)?.ToJsonString() ?? "null")) + "]";
}
