using System.Collections.Immutable;
using System.Linq;
using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal static class Tools
{
    private sealed record Tool(string Name, string Description, string[] Required, string[] Optional);

    private static readonly Tool[] Catalog =
    [
        new("ask_question", "Ask the operator a clarification question and return immediately. Wait for an answer via read_questions before dependent edits. Answers do not approve edits. Reuse question_id for safe retries.",
            ["expected_revision", "question"], ["question_id", "context", "options"]),
        new("read_questions", "Read bounded project clarification questions, including answers and revision staleness. Does not wait or modify the scene.",
            [], ["question_id", "status", "limit", "offset"]),
        new("answer_question", "Answer a pending clarification question. Free text is accepted even when options are provided. Does not approve or run edits.",
            ["question_id", "answer"], []),
        new("cancel_question", "Cancel a pending clarification question without changing the scene.",
            ["question_id"], []),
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
        new("terrain_brush", "Preview a terrain elevation or material brush edit. Replaces this session's previous preview. Requires the terrain code from scenes.txt.",
            ["session_id", "expected_revision", "code", "layer_index", "cells"], []),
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
        new("lookup_terrain_code", "Look up a scene's terrain code from the module scenes.txt by scene name (read-only).",
            ["scene"], ["expected_revision"]),
        new("height_baseline", "Decode a terrain code and produce a deterministic advisory numeric height baseline only after explicit terrain-code confirmation.",
            [], ["code", "scene", "confirmed_code", "expected_revision", "limit", "offset"]),
        new("probe", "Probe a ground, water, nav or model surface at an XY coordinate with surface availability and missing-source reporting.",
            ["x", "y", "surface"], ["expected_revision", "code", "face"]),
        new("route_check", "Produce offline advisory connectivity findings between entry points from committed AI mesh and terrain data.",
            [], ["expected_revision", "code"]),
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
        new("place", "Place a new object (Prop/Entry/Passage) by resource name at a position with auto-grounding.", ["session_id", "expected_revision", "resource_name", "position"], ["kind", "anchor", "entry_no", "menu_entry_no"]),
        new("line", "Place multiple objects along a line between two endpoints.", ["session_id", "expected_revision", "resource_name", "start", "end", "count"], ["kind", "anchor", "entry_no", "menu_entry_no"]),
        new("orient", "Set rotation and/or scale for an existing object.", ["session_id", "expected_revision", "object_id"], ["rotation", "scale"]),
        new("entry", "Set entry_no and/or menu_entry_no for an Entry object.", ["session_id", "expected_revision", "object_id"], ["entry_no", "menu_entry_no"]),
        new("passage", "Set entry_no and/or menu_entry_no for a Passage object.", ["session_id", "expected_revision", "object_id"], ["entry_no", "menu_entry_no"]),
        new("reindex", "Batch renumber entry_no for entry/passage objects starting at a value.", ["session_id", "expected_revision", "object_ids", "start_no"], []),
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
        "question" => new { type = "string", minLength = 1, maxLength = 2000 },
        "context" or "answer" => new { type = "string", minLength = 1, maxLength = 4000 },
        "options" => new { type = "array", maxItems = 8, uniqueItems = true,
            items = new { type = "string", minLength = 1, maxLength = 200 } },
        "status" => new { type = "string", @enum = new[] { "pending", "answered", "cancelled" } },
        "code" or "confirmed_code" => new { type = "string" },
        "scene" => new
        {
            type = "string", minLength = 1, maxLength = 128,
            pattern = "^[A-Za-z0-9_.-]+$"
        },
        "x" or "y" => new { type = "number" },
        "surface" => new { type = "string", @enum = new[] { "ground", "water", "nav", "model" } },
        "face" => new { type = "integer", minimum = 0 },
        "limit" when tool == "terrain" => new { type = "integer", minimum = 1, maximum = 2048, @default = 512 },
        "limit" when tool == "height_baseline" => new { type = "integer", minimum = 1, maximum = 256, @default = 64 },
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
        "position" or "start" or "end" => CoordinateSchema(),
        "anchor" => new { type = "string", @enum = new[] { "ground", "water", "nav", "model" } },
        "resource_name" => new { type = "string", minLength = 1, maxLength = 128 },
        "count" => new { type = "integer", minimum = 1, maximum = 100 },
        "start_no" => new { type = "integer", minimum = 0, maximum = 4294967295L },
        "rotation" => new
        {
            type = "array", minItems = 9, maxItems = 9,
            items = new { type = "number" }
        },
        "scale" => new
        {
            type = "array", minItems = 3, maxItems = 3,
            items = new { type = "number" }
        },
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

    public static int HeightBaselineLimit(this JsonElement args) =>
        args.TryGetProperty("limit", out var field) ? checked((int)Integer(field, 1, 256)) : 64;

    public static string SceneName(this JsonElement args)
    {
        var field = args.GetProperty("scene");
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var scene = field.GetString();
        if (string.IsNullOrEmpty(scene) || scene.Length > 128 ||
            !scene.All(c => char.IsAsciiLetterOrDigit(c) || c is '_' or '-' or '.'))
            throw RpcError.InvalidParams();
        return scene;
    }

    public static string? ConfirmedCode(this JsonElement args)
    {
        if (!args.TryGetProperty("confirmed_code", out var field)) return null;
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        return field.GetString();
    }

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

    public static TerrainBrushRequest TerrainBrushRequest(this JsonElement args)
    {
        var code = args.TerrainCode();
        var layerField = args.GetProperty("layer_index");
        if (layerField.ValueKind != JsonValueKind.Number || !layerField.TryGetInt32(out var layerIndex))
            throw RpcError.InvalidParams();
        var cellsField = args.GetProperty("cells");
        if (cellsField.ValueKind != JsonValueKind.Array || cellsField.GetArrayLength() == 0)
            throw RpcError.InvalidParams();
        var cells = new List<TerrainCellEdit>();
        foreach (var cell in cellsField.EnumerateArray())
        {
            if (cell.ValueKind != JsonValueKind.Object) throw RpcError.InvalidParams();
            var xField = cell.GetProperty("x");
            var yField = cell.GetProperty("y");
            var vField = cell.GetProperty("value");
            if (xField.ValueKind != JsonValueKind.Number || !xField.TryGetInt32(out var x) || x < 0 ||
                yField.ValueKind != JsonValueKind.Number || !yField.TryGetInt32(out var y) || y < 0 ||
                vField.ValueKind != JsonValueKind.Number || !vField.TryGetDouble(out var value) || !double.IsFinite(value))
                throw RpcError.InvalidParams();
            cells.Add(new(x, y, value));
        }
        return new(code, layerIndex, cells.ToImmutableArray());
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

    public static uint EntryNo(this JsonElement args)
    {
        var field = args.GetProperty("entry_no");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var value) ||
            value < 0 || value > uint.MaxValue)
            throw RpcError.InvalidParams();
        return (uint)value;
    }

    public static uint? MenuEntryNo(this JsonElement args)
    {
        if (!args.TryGetProperty("menu_entry_no", out var field)) return null;
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var value) ||
            value < 0 || value > uint.MaxValue)
            throw RpcError.InvalidParams();
        return (uint)value;
    }

    public static Guid[] Identifiers(this JsonElement args, string name)
    {
        if (!args.TryGetProperty(name, out var field)) return [];
        if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() is < 1 or > 200)
            throw RpcError.InvalidParams();
        var ids = new List<Guid>();
        foreach (var item in field.EnumerateArray())
            if (item.ValueKind != JsonValueKind.String || !item.TryGetGuid(out var id) ||
                id == Guid.Empty || ids.Contains(id))
                throw RpcError.InvalidParams();
        return ids.ToArray();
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

    public static NativePosition Coordinate(this JsonElement args, string name)
    {
        var point = args.GetProperty(name);
        point.CheckFields(Axes);
        double Axis(string key)
        {
            var field = point.GetProperty(key);
            if (field.ValueKind != JsonValueKind.Number || !field.TryGetDouble(out var value))
                throw RpcError.InvalidParams();
            return value;
        }
        return new(Axis("x"), Axis("y"), Axis("z"));
    }

    public static PlacementAnchor? Anchor(this JsonElement args)
    {
        if (!args.TryGetProperty("anchor", out var field)) return null;
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        return field.GetString() switch
        {
            "ground" => PlacementAnchor.Ground,
            "water" => PlacementAnchor.Water,
            "nav" => PlacementAnchor.Nav,
            "model" => PlacementAnchor.Model,
            _ => throw RpcError.InvalidParams()
        };
    }

    public static string ResourceName(this JsonElement args)
    {
        var field = args.GetProperty("resource_name");
        if (field.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var name = field.GetString();
        if (string.IsNullOrWhiteSpace(name) || name.Length > 128) throw RpcError.InvalidParams();
        return name;
    }

    public static int Count(this JsonElement args)
    {
        var field = args.GetProperty("count");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt32(out var value) || value < 1 || value > 100)
            throw RpcError.InvalidParams();
        return value;
    }

    public static uint StartNo(this JsonElement args)
    {
        var field = args.GetProperty("start_no");
        if (field.ValueKind != JsonValueKind.Number || !field.TryGetInt64(out var value) || value < 0 || value > uint.MaxValue)
            throw RpcError.InvalidParams();
        return (uint)value;
    }

    public static ImmutableArray<double>? Rotation(this JsonElement args)
    {
        if (!args.TryGetProperty("rotation", out var field)) return null;
        if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() != 9)
            throw RpcError.InvalidParams();
        var values = new double[9];
        for (var i = 0; i < 9; i++)
        {
            var item = field[i];
            if (item.ValueKind != JsonValueKind.Number || !item.TryGetDouble(out values[i]) || !double.IsFinite(values[i]))
                throw RpcError.InvalidParams();
        }
        return values.ToImmutableArray();
    }

    public static ImmutableArray<double>? Scale(this JsonElement args)
    {
        if (!args.TryGetProperty("scale", out var field)) return null;
        if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() != 3)
            throw RpcError.InvalidParams();
        var values = new double[3];
        for (var i = 0; i < 3; i++)
        {
            var item = field[i];
            if (item.ValueKind != JsonValueKind.Number || !item.TryGetDouble(out values[i]) || !double.IsFinite(values[i]))
                throw RpcError.InvalidParams();
        }
        return values.ToImmutableArray();
    }
}