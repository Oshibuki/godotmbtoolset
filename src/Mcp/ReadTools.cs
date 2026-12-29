using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

// Shared dispatch for side-effect-free reads. These tools never claim session
// ownership and never touch the journal, savepoints, previews, or staged exports.
internal static class ReadTools
{
    public static bool Handles(string name) => name is "read" or "inspect" or "catalog";

    public static object Dispatch(string name, JsonElement args, MapProject project, Guid owner)
    {
        var expected = args.OptionalRevision();
        var scene = expected is long revision ? project.Read(revision) : project.Read();
        return name switch
        {
            "read" => Read(scene, owner),
            "inspect" => Inspect(scene, args),
            "catalog" => Catalog(scene),
            _ => throw RpcError.InvalidParams()
        };
    }

    private static object Read(SceneSnapshot scene, Guid owner) => new
    {
        session_id = owner, scene.Revision, scene.ContentHash, scene.ScoVersion,
        scene.Terrain, scene.AiMesh, scene.Validation,
        objects = scene.Objects.Select(o => new { o.Id, kind = o.Kind.ToString(), o.Position })
    };

    private static object Inspect(SceneSnapshot scene, JsonElement args)
    {
        var selection = scene.Objects;
        var detailed = false;
        if (args.TryGetProperty("object_id", out _))
        {
            var id = args.Identifier("object_id");
            var match = selection.FirstOrDefault(o => o.Id == id);
            if (match is null) throw new KeyNotFoundException("Unknown scene object.");
            selection = [match];
            detailed = true;
        }

        return new
        {
            scene.Revision, scene.ContentHash, scene.ScoVersion,
            scene.Terrain, scene.AiMesh,
            validation = scene.Validation, object_count = scene.Objects.Length,
            objects = selection.Select(o => Describe(o, detailed))
        };
    }

    private static object Describe(SceneObject obj, bool detailed)
    {
        if (!detailed) return new
        {
            obj.Id, kind = obj.Kind.ToString(), obj.NativeId, obj.Name,
            obj.EntryNo, obj.MenuEntryNo, obj.Position
        };
        return new
        {
            obj.Id, kind = obj.Kind.ToString(), obj.NativeId, obj.Name,
            obj.EntryNo, obj.MenuEntryNo, obj.Position,
            rotation = obj.Rotation, scale = obj.Scale
        };
    }

    private static object Catalog(SceneSnapshot scene)
    {
        var kinds = scene.Objects.GroupBy(o => o.Kind.ToString()).OrderBy(g => g.Key, StringComparer.Ordinal)
            .ToDictionary(g => g.Key, g => g.Count());
        var resources = scene.Objects.Where(o => o.Name.Length > 0)
            .GroupBy(o => o.Name, StringComparer.Ordinal).OrderBy(g => g.Key, StringComparer.Ordinal)
            .Select(g => new
            {
                name = g.Key,
                count = g.Count(),
                kinds = g.Select(o => o.Kind.ToString()).Distinct().OrderBy(k => k, StringComparer.Ordinal).ToArray(),
                native_ids = g.Select(o => o.NativeId).Distinct().OrderBy(id => id).ToArray()
            }).ToArray();

        return new
        {
            scene.Revision, scene.ContentHash, kinds, resources,
            modules = Array.Empty<object>(),
            module_source = new
            {
                available = false, status = "missing_source",
                reason = "Committed SCO state records resource names and native IDs only; module and BRF references are outside this state."
            },
            advisory = true
        };
    }
}
