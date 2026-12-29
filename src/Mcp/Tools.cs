using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal static class Tools
{
    private sealed record Tool(string Name, string Description, string[] Required, string[] Optional);

    private static readonly Tool[] Catalog =
    [
        new("read", "Read committed objects, stable IDs, native positions and the session ID.", [], []),
        new("inspect", "Read committed scene objects and stable IDs without session ownership.",
            [], ["expected_revision", "object_id"]),
        new("catalog", "Read the resource catalog of referenced kinds and modules without session ownership.",
            [], ["expected_revision"]),
        new("decode_terrain", "Decode a Terrain code into its packed words, named fields and SCO ground grid compatibility.",
            ["code"], ["expected_revision"]),
        new("probe", "Probe a ground, water, nav or model surface at an XY coordinate with surface availability and missing-source reporting.",
            ["x", "y", "surface"], ["expected_revision", "code", "face", "model", "near_z"]),
        new("risk_report", "Read an offline advisory risk report with all nine documented finding codes bound to the committed revision and stable object IDs.",
            [], ["expected_revision", "code"]),
        new("preview", "Preview one absolute prop move. Replaces this session's previous preview.",
            ["session_id", "expected_revision", "object_id", "position"], []),
        new("commit", "Commit this session's current preview.",
            ["session_id", "expected_revision", "preview_id"], []),
        new("undo", "Undo the latest remaining commit.", ["session_id", "expected_revision"], []),
        new("validate", "Check export safety or reparse a staged run at this revision.",
            ["expected_revision"], ["run_id"]),
        new("export", "Validate and stage the committed revision in a new private directory.",
            ["session_id", "expected_revision"], [])
    ];

    private static readonly string[] Axes = ["x", "y", "z"];

    public static object List() => new
    {
        tools = Catalog.Select(tool => new
        {
            name = tool.Name,
            description = tool.Description,
            inputSchema = new
            {
                type = "object", additionalProperties = false, required = tool.Required,
                properties = tool.Required.Concat(tool.Optional).ToDictionary(key => key, Schema)
            }
        })
    };

    private static object Schema(string key) => key switch
    {
        "expected_revision" => new { type = "integer", minimum = 0 },
        "code" => new { type = "string" },
        "x" or "y" or "near_z" => new { type = "number" },
        "surface" => new { type = "string", @enum = new[] { "ground", "water", "nav", "model" } },
        "face" => new { type = "integer", minimum = 0 },
        "model" => new { type = new[] { "integer", "string" } },
        "position" => new
        {
            type = "object", additionalProperties = false, required = Axes,
            properties = Axes.ToDictionary(axis => axis, _ => new { type = "number" })
        },
        _ => new { type = "string", format = "uuid" }
    };

    public static long? OptionalRevision(this JsonElement args)
    {
        if (!args.TryGetProperty("expected_revision", out _)) return null;
        return args.Revision();
    }

    public static void CheckArguments(string name, JsonElement args)
    {
        var tool = Catalog.FirstOrDefault(t => t.Name == name) ?? throw RpcError.InvalidParams();
        args.CheckFields(tool.Required, tool.Optional);
    }

    public static void CheckFields(this JsonElement value, string[] required, params string[] optional)
    {
        if (!value.HasFields(required, optional)) throw RpcError.InvalidParams();
    }

    public static bool HasFields(this JsonElement value, string[] required, params string[] optional)
    {
        if (value.ValueKind != JsonValueKind.Object) return false;
        var seen = new HashSet<string>();
        foreach (var item in value.EnumerateObject())
            if (!seen.Add(item.Name) || !(required.Contains(item.Name) || optional.Contains(item.Name)))
                return false;
        return seen.IsSupersetOf(required);
    }

    public static Guid Identifier(this JsonElement args, string name)
    {
        var field = args.GetProperty(name);
        if (field.ValueKind != JsonValueKind.String || !field.TryGetGuid(out var id) || id == Guid.Empty)
            throw RpcError.InvalidParams();
        return id;
    }

    public static string TerrainCode(this JsonElement args)
    {
        var field = args.GetProperty("code");
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        return field.GetString()!;
    }

    public static ProbeSurface Surface(this JsonElement args)
    {
        var field = args.GetProperty("surface");
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        return field.GetString() switch
        {
            "ground" => ProbeSurface.Ground,
            "water" => ProbeSurface.Water,
            "nav" => ProbeSurface.Nav,
            "model" => ProbeSurface.Model,
            _ => throw RpcError.InvalidParams()
        };
    }

    public static double Number(this JsonElement args, string name)
    {
        var field = args.GetProperty(name);
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetDouble(out var value)
            || !double.IsFinite(value))
            throw RpcError.InvalidParams();
        return value;
    }

    public static double? OptionalNumber(this JsonElement args, string name)
    {
        if (!args.TryGetProperty(name, out _)) return null;
        return args.Number(name);
    }

    public static int? OptionalFace(this JsonElement args)
    {
        if (!args.TryGetProperty("face", out _)) return null;
        var field = args.GetProperty("face");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt32(out var face) || face < 0)
            throw RpcError.InvalidParams();
        return face;
    }

    public static (uint? NativeId, bool Interior) OptionalModel(this JsonElement args)
    {
        if (!args.TryGetProperty("model", out _)) return (null, false);
        var field = args.GetProperty("model");
        if (field.ValueKind == JsonValueKind.String && field.GetString() == "interior")
            return (null, true);
        if (field.ValueKind == JsonValueKind.Number && field.TryGetUInt32(out var nativeId))
            return (nativeId, false);
        throw RpcError.InvalidParams();
    }

    public static ProbeRequest ProbeRequest(this JsonElement args)
    {
        var (model, interior) = args.OptionalModel();
        return new(args.Number("x"), args.Number("y"), args.Surface(),
            args.TryGetProperty("code", out _) ? args.TerrainCode() : null,
            args.OptionalFace(), model, interior, args.OptionalNumber("near_z"));
    }

    public static long Revision(this JsonElement args)
    {
        var field = args.GetProperty("expected_revision");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var revision) || revision < 0)
            throw RpcError.InvalidParams();
        return revision;
    }

    public static NativePosition Position(this JsonElement args)
    {
        var position = args.GetProperty("position");
        position.CheckFields(Axes);
        double Axis(string key)
        {
            var field = position.GetProperty(key);
            if (field.ValueKind != JsonValueKind.Number || !field.TryGetDouble(out var value))
                throw RpcError.InvalidParams();
            return value;
        }
        return new(Axis("x"), Axis("y"), Axis("z"));
    }
}
