using System;
using System.Buffers;
using System.Collections.Generic;
using System.Text.Json;
using TemperLang.Core;
using TemperLang.Std.Json;
using ChildVisitor = System.Action<string?, int, object>;

namespace Rootling;

/// <summary>
/// Rootling's JsonValueNavigator for C#: walks System.Text.Json's
/// <see cref="JsonElement"/>s, as <see cref="JsonDocument"/> gives them,
/// boxed. The document must stay undisposed while a query runs and while
/// its results are read.
/// </summary>
public class JsonValueNavigator : IJsonNavigator
{
    public int Kind(object node)
    {
        if (node is not JsonElement element)
        {
            throw NotJson(node is IJsonSyntaxTree ? "a std/json tree? use JsonTreeNavigator" : node?.GetType().Name ?? "null");
        }
        switch (element.ValueKind)
        {
            case JsonValueKind.String:
                return RootlingGlobal.KindString;
            case JsonValueKind.Number:
                return NumberKind(element);
            case JsonValueKind.True:
                return RootlingGlobal.KindTrue;
            case JsonValueKind.False:
                return RootlingGlobal.KindFalse;
            case JsonValueKind.Object:
                return RootlingGlobal.KindObject;
            case JsonValueKind.Array:
                return RootlingGlobal.KindArray;
            case JsonValueKind.Null:
                return RootlingGlobal.KindNull;
            default:
                throw NotJson("an undefined JsonElement");
        }
    }

    /// <summary>A panic for a node that isn't a <see cref="JsonElement"/>.</summary>
    static Panic NotJson(string what)
    {
        return new Panic($"JsonValueNavigator: not a JsonElement, as JsonDocument gives ({what})");
    }

    /// <summary>
    /// A number's kind, as std/json's parseJson gives it, from its text:
    /// an integer if it has no fraction or exponent and fits in 64 bits, a
    /// double if it has either and is finite, and number text otherwise.
    /// </summary>
    static int NumberKind(JsonElement element)
    {
        // TryGetInt64 takes only integer text that fits.
        if (element.TryGetInt64(out _))
        {
            return RootlingGlobal.KindInteger;
        }
        // Integer text that didn't fit is at least 2^63, so smaller
        // doubles had a fraction or exponent. TryGetDouble can give
        // infinity, as for 1e400, which parseJson keeps as text.
        if (element.TryGetDouble(out var value) && double.IsFinite(value)
            && (Math.Abs(value) < 9.2e18 || IsFloatText(element.GetRawText())))
        {
            return RootlingGlobal.KindFloat;
        }
        return RootlingGlobal.KindNumberText;
    }

    static bool IsFloatText(string text)
    {
        return text.IndexOfAny(FloatMarks) >= 0;
    }

    static readonly char[] FloatMarks = { '.', 'e', 'E' };

    public object MemberOr(object node, string name, object missing)
    {
        // TryGetProperty finds a repeated name's last value.
        if (node is JsonElement element && element.ValueKind == JsonValueKind.Object
            && element.TryGetProperty(name, out var value))
        {
            return value;
        }
        return missing;
    }

    public void ForMember(object node, string name, ChildVisitor visit)
    {
        if (node is JsonElement element && element.ValueKind == JsonValueKind.Object
            && element.TryGetProperty(name, out var value))
        {
            visit(name, 0, value);
        }
    }

    public void ForEachChild(object node, ChildVisitor visit)
    {
        if (node is not JsonElement element)
        {
            return;
        }
        if (element.ValueKind == JsonValueKind.Array)
        {
            var i = 0;
            foreach (var item in element.EnumerateArray())
            {
                visit(null, i, item);
                i += 1;
            }
        }
        else if (element.ValueKind == JsonValueKind.Object)
        {
            using var members = new Members(element);
            for (var i = 0; i < members.Count; i += 1)
            {
                if (members.IsFirst(i))
                {
                    visit(members.Names[i], 0, members.Values[members.Last(i)]);
                }
            }
        }
    }

    public int ArrayLength(object node)
    {
        return node is JsonElement element && element.ValueKind == JsonValueKind.Array
            ? element.GetArrayLength()
            : -1;
    }

    public object Element(object node, int index)
    {
        return ((JsonElement)node)[index];
    }

    public int MemberCount(object node)
    {
        using var members = new Members((JsonElement)node);
        return members.Distinct;
    }

    public string StringOf(object node)
    {
        return ((JsonElement)node).GetString()!;
    }

    public long IntegerOf(object node)
    {
        return ((JsonElement)node).GetInt64();
    }

    public double FloatOf(object node)
    {
        return ((JsonElement)node).GetDouble();
    }

    public string NumberTextOf(object node)
    {
        return ((JsonElement)node).GetRawText();
    }

    public IJsonSyntaxTree ToTree(object node)
    {
        return RootlingGlobal.TreeOf(this, node);
    }

    /// <summary>
    /// An object's members, in pooled arrays. JsonElement keeps repeated
    /// names, so each name counts once, at its first place, with its last
    /// value, as std/json's trees have it. Few objects repeat a name, so
    /// they're checked for repeats first, then visited in order.
    /// </summary>
    struct Members : IDisposable
    {
        public string[] Names;
        public JsonElement[] Values;
        public int Count;
        // Each name's first and last index; null if no name repeats.
        Dictionary<string, (int First, int Last)>? places;

        public Members(JsonElement element)
        {
            Names = ArrayPool<string>.Shared.Rent(16);
            Values = ArrayPool<JsonElement>.Shared.Rent(16);
            Count = 0;
            places = null;
            foreach (var member in element.EnumerateObject())
            {
                if (Count == Names.Length)
                {
                    Grow();
                }
                Names[Count] = member.Name;
                Values[Count] = member.Value;
                Count += 1;
            }
            if (Repeats())
            {
                places = new Dictionary<string, (int First, int Last)>(Count);
                for (var i = 0; i < Count; i += 1)
                {
                    places[Names[i]] = places.TryGetValue(Names[i], out var place) ? (place.First, i) : (i, i);
                }
            }
        }

        readonly bool Repeats()
        {
            if (Count <= 16)
            {
                for (var i = 1; i < Count; i += 1)
                {
                    for (var j = 0; j < i; j += 1)
                    {
                        if (Names[i] == Names[j])
                        {
                            return true;
                        }
                    }
                }
                return false;
            }
            var seen = new HashSet<string>();
            for (var i = 0; i < Count; i += 1)
            {
                if (!seen.Add(Names[i]))
                {
                    return true;
                }
            }
            return false;
        }

        void Grow()
        {
            var names = ArrayPool<string>.Shared.Rent(Count * 2);
            var values = ArrayPool<JsonElement>.Shared.Rent(Count * 2);
            Array.Copy(Names, names, Count);
            Array.Copy(Values, values, Count);
            Release();
            Names = names;
            Values = values;
        }

        /// <summary>Whether member i is its name's first.</summary>
        public readonly bool IsFirst(int i)
        {
            return places is null || places[Names[i]].First == i;
        }

        /// <summary>The index of member i's name's last value.</summary>
        public readonly int Last(int i)
        {
            return places is null ? i : places[Names[i]].Last;
        }

        /// <summary>How many names, each counted once.</summary>
        public readonly int Distinct => places?.Count ?? Count;

        void Release()
        {
            // Cleared, so the pool doesn't keep documents alive.
            Array.Clear(Names, 0, Count);
            Array.Clear(Values, 0, Count);
            ArrayPool<string>.Shared.Return(Names);
            ArrayPool<JsonElement>.Shared.Return(Values);
        }

        public void Dispose()
        {
            Release();
        }
    }
}
