using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

// Shared dispatch for side-effect-free reads. These tools never claim session
// ownership and never touch the journal, savepoints, previews, or staged exports.
internal static class ReadTools
{
    public static bool Handles(string name) =>
        name is "read" or "inspect" or "catalog" or "decode_terrain" or "probe" or "risk_report";

    public static object Dispatch(string name, JsonElement args, MapProject project, Guid owner)
    {
        var expected = args.OptionalRevision();
        var scene = expected is long revision ? project.Read(revision) : project.Read();
        return name switch
        {
            "read" => Read(scene, owner),
            "inspect" => Inspect(scene, args),
            "catalog" => Catalog(scene),
            "decode_terrain" => DecodeTerrain(scene, args),
            "probe" => Probe(scene, project, args),
            "risk_report" => RiskReport(scene, project, args),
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

    private static object DecodeTerrain(SceneSnapshot scene, JsonElement args)
    {
        var decoded = TerrainCode.Decode(args.TerrainCode(), scene.Terrain);
        return new
        {
            scene.Revision, scene.ContentHash, decoded.Code,
            words = decoded.Words.Select(word => word.ToString("x8", System.Globalization.CultureInfo.InvariantCulture)).ToArray(),
            fields = new
            {
                decoded.Fields.TerrainSeed, decoded.Fields.RiverSeed, decoded.Fields.FloraSeed,
                decoded.Fields.DeepWater, decoded.Fields.PlaceRiver, decoded.Fields.ShadeOccluded,
                decoded.Fields.DisableGrass, decoded.Fields.SizeX, decoded.Fields.SizeY,
                decoded.Fields.ValleySize, decoded.Fields.HillHeight, decoded.Fields.Ruggedness,
                decoded.Fields.Vegetation, decoded.Fields.RegionType, decoded.Fields.Biome,
                decoded.Fields.RegionDetail
            },
            grid = new
            {
                decoded.Grid.Step, decoded.Grid.SamplesX, decoded.Grid.SamplesY,
                sampling_range = new
                {
                    clamp_min = decoded.Grid.SamplingMin, clamp_max = decoded.Grid.SamplingMax,
                    min_samples = decoded.Grid.SamplingMin + 1, max_samples = decoded.Grid.SamplingMax + 1
                },
                decoded.Grid.PhysicalX, decoded.Grid.PhysicalY
            },
            compatibility = new
            {
                sco_ground_grid = decoded.Compatibility.ScoGroundGrid is { } ground
                    ? new { ground.Width, ground.Height, ground.Layers } : null,
                decoded.Compatibility.GridsAgree, decoded.Compatibility.StepAgreement,
                decoded.Compatibility.PreviewOnly, decoded.Compatibility.Reason
            },
            advisory = true
        };
    }

    private static object Probe(SceneSnapshot scene, MapProject project, JsonElement args)
    {
        var request = args.ProbeRequest();
        var result = HeightProbe.Probe(scene, project.Geometry, request);
        var requestBinding = new Dictionary<string, object?>
        {
            ["x"] = request.X, ["y"] = request.Y, ["surface"] = result.Kind
        };
        if (request.TerrainCode is not null)
            requestBinding["code"] = result.TerrainCodeCompatibility?.Code ?? request.TerrainCode;
        if (request.Face is int requestedFace) requestBinding["face"] = requestedFace;
        if (request.ModelNativeId is uint nativeId) requestBinding["model"] = nativeId;
        if (request.Interior) requestBinding["model"] = "interior";
        if (request.NearZ is double nearZ) requestBinding["near_z"] = nearZ;

        var surface = new Dictionary<string, object?>
        {
            ["kind"] = result.Kind,
            ["available"] = result.Available,
            ["preview_only"] = result.PreviewOnly,
            ["estimated"] = result.Estimated,
            ["status"] = result.Status,
            ["source"] = result.Source,
            ["missing_source"] = result.MissingSource,
            ["reason"] = result.Reason,
            ["sampling"] = result.Sampling
        };
        if (result.Height is double height) surface["height"] = height;
        if (result.Bounds is not null) surface["bounds"] = result.Bounds;
        if (result.Face is int face) surface["face"] = face;
        if (result.FaceCandidates is not null) surface["face_candidates"] = result.FaceCandidates;

        return new
        {
            scene.Revision, scene.ContentHash,
            request = requestBinding,
            surface,
            preview_only = result.PreviewOnly,
            terrain_code_compatibility = result.TerrainCodeCompatibility,
            advisory = true
        };
    }

    private static object RiskReport(SceneSnapshot scene, MapProject project, JsonElement args) =>
        GodotMBToolset.MapCore.RiskReport.Build(scene, project.Geometry,
            args.TryGetProperty("code", out _) ? args.TerrainCode() : null);
}
