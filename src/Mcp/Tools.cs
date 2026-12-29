using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal static class Tools
{
    private sealed record Tool(string Name, string Description, string[] Required, string[] Optional);

    private static readonly Tool[] Catalog =
    [
        new("read", "Read a bounded scene summary with stable object and kind counts.", [], []),
        new("read_objects", "Read a bounded, filtered object page in stable source order.", [],
            ["limit", "offset", "expected_revision", "kind", "region", "object_ids",
             "name", "id_prefix", "entry_no", "menu_entry_no"]),
        new("read_delta", "Read current-state object upserts folded from commits after a revision.",
            ["since_revision"], ["limit", "offset", "expected_revision"]),
        new("history", "Read a bounded, revision-aware change list per journal entry with moved stable IDs and before/after positions.",
            [], ["expected_revision", "revision", "limit"]),
        new("savepoints", "List persistent savepoints recorded in the journal (read-only).",
            [], ["expected_revision"]),
        new("terrain", "Read a bounded, revision-keyed page of SCO terrain elevation and surface layers.",
            [], ["expected_revision", "limit", "offset"]),
        new("resources", "Resolve bounded object IDs to read-only module BRF meshes and diagnostics.",
            ["object_ids"], ["expected_revision"]),
        new("mesh", "Read one resolved BRF mesh group with bounded geometry and texture metadata.",
            ["group"], ["expected_revision"]),
        new("inspect", "Read committed scene objects and stable IDs without session ownership.",
            [], ["expected_revision", "object_id"]),
        new("catalog", "Read the resource catalog of referenced kinds and modules without session ownership.",
            [], ["expected_revision"]),
        new("decode_terrain", "Decode a Terrain code into its packed words, named fields and SCO ground grid compatibility.",
            ["code"], ["expected_revision"]),
        new("probe", "Probe a ground, water, nav or model surface at an XY coordinate with surface availability and missing-source reporting.",
            ["x", "y", "surface"], ["expected_revision", "code", "face"]),
        new("risk_report", "Read an offline advisory risk report with all nine documented finding codes bound to the committed revision and stable object IDs.",
            [], ["expected_revision", "code"]),
        new("preview", "Preview one absolute prop move. Replaces this session's previous preview.",
            ["session_id", "expected_revision", "object_id", "position"], []),
        new("commit", "Commit this session's current preview.",
            ["session_id", "expected_revision", "preview_id"], []),
        new("undo", "Undo the latest remaining commit.", ["session_id", "expected_revision"], []),
        new("redo", "Redo the latest undone commit as a new monotonic commit.", ["session_id", "expected_revision"], []),
        new("savepoint", "Create a persistent savepoint from a previewed transaction.", ["session_id", "expected_revision", "object_id", "position"], []),
        new("resume", "Resume a persistent savepoint as a new transaction candidate.", ["expected_revision", "savepoint_id"], []),
        new("duplicate", "Duplicate a Prop object with an offset, creating a new stable ID.", ["session_id", "expected_revision", "object_id", "position"], []),
        new("delete", "Delete a Prop object from the scene.", ["session_id", "expected_revision", "object_id"], []),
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
                properties = tool.Required.Concat(tool.Optional).ToDictionary(key => key, key => Schema(tool.Name, key))
            }
        })
    };

    private static object Schema(string tool, string key) => key switch
    {
        "expected_revision" or "since_revision" => new { type = "integer", minimum = 0 },
        "revision" => new { type = "integer", minimum = 0 },
        "code" => new { type = "string" },
        "x" or "y" => new { type = "number" },
        "surface" => new { type = "string", @enum = new[] { "ground", "water", "nav", "model" } },
        "face" => new { type = "integer", minimum = 0 },
        "limit" when tool == "terrain" => new { type = "integer", minimum = 1, maximum = 2048, @default = 512 },
        "limit" => new { type = "integer", minimum = 1, maximum = 200, @default = 100 },
        "offset" => new { type = "integer", minimum = 0, @default = 0 },
        "kind" => new { type = "string", @enum = Enum.GetNames<ObjectKind>() },
        "name" => new { type = "string", minLength = 1, maxLength = 128 },
        "id_prefix" => new
        {
            type = "string", minLength = 1, maxLength = 36,
            pattern = "^[0-9a-fA-F-]+$"
        },
        "entry_no" or "menu_entry_no" => new { type = "integer", minimum = 0, maximum = 4294967295L },
        "object_ids" => new
        {
            type = "array", minItems = 1, maxItems = 200, uniqueItems = true,
            items = new { type = "string", format = "uuid" }
        },
        "group" => new
        {
            type = "string", minLength = 1, maxLength = 128,
            pattern = "^[A-Za-z0-9_.-]+$"
        },
        "region" => new
        {
            type = "object", additionalProperties = false, required = new[] { "min", "max" },
            properties = new Dictionary<string, object>
            {
                ["min"] = CoordinateSchema(), ["max"] = CoordinateSchema()
            }
        },
        "position" => CoordinateSchema(),
        _ => new { type = "string", format = "uuid" }
    };

    private static object CoordinateSchema() => new
    {
        type = "object", additionalProperties = false, required = Axes,
        properties = Axes.ToDictionary(axis => axis, _ => new { type = "number" })
    };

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

    public static int? OptionalFace(this JsonElement args)
    {
        if (!args.TryGetProperty("face", out _)) return null;
        var field = args.GetProperty("face");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt32(out var face) || face < 0)
            throw RpcError.InvalidParams();
        return face;
    }

    public static ProbeRequest ProbeRequest(this JsonElement args) =>
        new(args.Number("x"), args.Number("y"), args.Surface(),
            args.TryGetProperty("code", out _) ? args.TerrainCode() : null,
            args.OptionalFace());

    public static long Revision(this JsonElement args) => Integer(args, "expected_revision", 0, long.MaxValue);

    public static long? ExpectedRevision(this JsonElement args) =>
        args.TryGetProperty("expected_revision", out _) ? args.Revision() : null;

    public static long? OptionalRevision(this JsonElement args) => args.ExpectedRevision();

    public static long SinceRevision(this JsonElement args) => Integer(args, "since_revision", 0, long.MaxValue);

    public static int Limit(this JsonElement args) =>
        args.TryGetProperty("limit", out var field) ? checked((int)Integer(field, 1, 200)) : 100;

    public static int TerrainLimit(this JsonElement args) =>
        args.TryGetProperty("limit", out var field) ? checked((int)Integer(field, 1, 2048)) : 512;

    public static long Offset(this JsonElement args) =>
        args.TryGetProperty("offset", out var field) ? Integer(field, 0, long.MaxValue) : 0;

    public static ObjectKind? Kind(this JsonElement args)
    {
        if (!args.TryGetProperty("kind", out var field)) return null;
        if (field.ValueKind != JsonValueKind.String || field.GetString() is not string kind ||
            !Enum.GetNames<ObjectKind>().Contains(kind))
            throw RpcError.InvalidParams();
        return Enum.Parse<ObjectKind>(kind);
    }

    public static string Group(this JsonElement args)
    {
        var field = args.GetProperty("group");
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var group = field.GetString();
        if (string.IsNullOrEmpty(group) || group.Length > 128 ||
            !group.All(c => char.IsAsciiLetterOrDigit(c) || c is '_' or '.' or '-'))
            throw RpcError.InvalidParams();
        return group;
    }

    public static string? NameQuery(this JsonElement args)
    {
        if (!args.TryGetProperty("name", out var field)) return null;
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var value = field.GetString()?.Trim();
        if (string.IsNullOrEmpty(value) || value.Length > 128) throw RpcError.InvalidParams();
        return value;
    }

    public static string? IdPrefix(this JsonElement args)
    {
        if (!args.TryGetProperty("id_prefix", out var field)) return null;
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var value = field.GetString();
        if (string.IsNullOrEmpty(value) || value.Length > 36 ||
            !value.All(c => char.IsAsciiHexDigit(c) || c == '-'))
            throw RpcError.InvalidParams();
        return value;
    }

    public static uint? OptionalUInt32(this JsonElement args, string name)
    {
        if (!args.TryGetProperty(name, out var field)) return null;
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var value) ||
            value < 0 || value > uint.MaxValue)
            throw RpcError.InvalidParams();
        return (uint)value;
    }

    public static HashSet<Guid>? ObjectIds(this JsonElement args)
    {
        if (!args.TryGetProperty("object_ids", out var field)) return null;
        if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() is < 1 or > 200)
            throw RpcError.InvalidParams();
        var ids = new HashSet<Guid>();
        foreach (var item in field.EnumerateArray())
            if (item.ValueKind != JsonValueKind.String || !item.TryGetGuid(out var id) ||
                id == Guid.Empty || !ids.Add(id))
                throw RpcError.InvalidParams();
        return ids;
    }

    public static (NativePosition Min, NativePosition Max)? Region(this JsonElement args)
    {
        if (!args.TryGetProperty("region", out var field)) return null;
        field.CheckFields(["min", "max"]);
        var min = RegionPoint(field.GetProperty("min"));
        var max = RegionPoint(field.GetProperty("max"));
        if (min.X > max.X || min.Y > max.Y || min.Z > max.Z) throw RpcError.InvalidParams();
        return (min, max);
    }

    private static NativePosition RegionPoint(JsonElement point)
    {
        point.CheckFields(Axes);
        double Axis(string key)
        {
            var field = point.GetProperty(key);
            if (field.ValueKind != JsonValueKind.Number || !field.TryGetDouble(out var value) ||
                !double.IsFinite(value))
                throw RpcError.InvalidParams();
            return value;
        }
        return new(Axis("x"), Axis("y"), Axis("z"));
    }

    private static long Integer(JsonElement args, string name, long minimum, long maximum)
    {
        if (!args.TryGetProperty(name, out var field)) throw RpcError.InvalidParams();
        return Integer(field, minimum, maximum);
    }

    private static long Integer(JsonElement field, long minimum, long maximum)
    {
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var value) ||
            value < minimum || value > maximum)
            throw RpcError.InvalidParams();
        return value;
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