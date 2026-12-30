using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

// Shared dispatch for side-effect-free reads. These tools never claim session
// ownership and never touch the journal, savepoints, previews, or staged exports.
internal static class ReadTools
{
    public static bool Handles(string name) =>
        name is "inspect" or "catalog" or "decode_terrain" or "lookup_terrain_code"
            or "height_baseline" or "probe" or "route_check" or "risk_report";

    public static object Dispatch(string name, JsonElement args, MapProject project, string? moduleRoot)
    {
        var expected = args.OptionalRevision();
        var scene = expected is long revision ? project.Read(revision) : project.Read();
        return name switch
        {
            "inspect" => Inspect(scene, args),
            "catalog" => Catalog(scene),
            "decode_terrain" => DecodeTerrain(scene, args),
            "lookup_terrain_code" => LookupTerrainCode(scene, args, moduleRoot),
            "height_baseline" => HeightBaselineResult(scene, args, moduleRoot),
            "probe" => Probe(scene, project, args),
            "route_check" => RouteCheckResult(scene, project, args),
            "risk_report" => RiskReport(scene, project, args),
            _ => throw RpcError.InvalidParams()
        };
    }

    private static object LookupTerrainCode(SceneSnapshot scene, JsonElement args, string? moduleRoot)
    {
        var lookup = ScenesTxt.Lookup(moduleRoot, args.SceneName());
        if (!lookup.Found) throw new ToolFailure(lookup.Status);
        return new
        {
            scene.Revision, scene.ContentHash, scene_name = lookup.Scene, lookup.Code,
            lookup.Source, lookup.Status, lookup.Reason, advisory = true
        };
    }

    private static object HeightBaselineResult(SceneSnapshot scene, JsonElement args, string? moduleRoot)
    {
        var hasCode = args.TryGetProperty("code", out _);
        var hasScene = args.TryGetProperty("scene", out _);
        if (hasCode == hasScene) throw RpcError.InvalidParams();
        var offset = args.Offset();
        if (offset > 0 && args.ExpectedRevision() is null) throw RpcError.InvalidParams();
        string code;
        string source;
        if (hasScene)
        {
            var lookup = ScenesTxt.Lookup(moduleRoot, args.SceneName());
            if (!lookup.Found) throw new ToolFailure(lookup.Status);
            code = lookup.Code!;
            source = lookup.Source;
        }
        else
        {
            code = args.TerrainCode();
            source = "request_terrain_code";
        }
        var confirmed = args.ConfirmedCode();
        if (confirmed is null) throw new ToolFailure("confirmation_required");
        var baseline = HeightBaseline.GenerateConfirmed(code, confirmed, scene.Terrain);
        var compatibility = TerrainCode.Decode(code, scene.Terrain).Compatibility;
        var limit = args.HeightBaselineLimit();
        var total = baseline.Heights.Length;
        var start = (int)Math.Min(offset, total);
        var count = Math.Min(limit, total - start);
        var cells = new List<object>(count);
        for (var index = start; index < start + count; index++)
            cells.Add(new
            {
                x = index % baseline.Width, y = index / baseline.Width, height = baseline.Heights[index]
            });
        var hasMore = start + count < total;
        return new
        {
            scene.Revision, scene.ContentHash, baseline.Code,
            source,
            grid = new { baseline.Step, samples_x = baseline.Width, samples_y = baseline.Height },
            compatibility = new
            {
                sco_ground_grid = compatibility.ScoGroundGrid is { } ground
                    ? new { ground.Width, ground.Height, ground.Layers } : null,
                compatibility.GridsAgree, compatibility.StepAgreement,
                compatibility.PreviewOnly, compatibility.Reason
            },
            baseline = new
            {
                baseline.Summary.Min, baseline.Summary.Max, baseline.Summary.Mean,
                baseline.Summary.NonZeroCells, baseline.Summary.Fingerprint
            },
            confirmation = new
            {
                required = true, confirmed = true, confirmed_code = baseline.Code
            },
            advisory = true,
            estimated = true,
            deterministic = baseline.Deterministic,
            canonical = false,
            isolated_from_canonical_state = true,
            status = "advisory_estimate",
            advisory_scope = baseline.AdvisoryScope,
            total, offset, limit, cells,
            has_more = hasMore,
            next_offset = hasMore ? offset + count : (long?)null
        };
    }

    private static object RouteCheckResult(SceneSnapshot scene, MapProject project, JsonElement args) =>
        GodotMBToolset.MapCore.RouteCheck.Build(scene, project.GeometryAt(scene),
            args.TryGetProperty("code", out _) ? args.TerrainCode() : null);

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
        var result = HeightProbe.Probe(scene, project.GeometryAt(scene), request);
        var requestBinding = new Dictionary<string, object?>
        {
            ["x"] = request.X, ["y"] = request.Y, ["surface"] = result.Kind
        };
        if (request.TerrainCode is not null)
            requestBinding["code"] = result.TerrainCodeCompatibility?.Code ?? request.TerrainCode;
        if (request.Face is int requestedFace) requestBinding["face"] = requestedFace;

        return new
        {
            scene.Revision, scene.ContentHash,
            request = requestBinding,
            surface = result.Describe(),
            preview_only = result.PreviewOnly,
            terrain_code_compatibility = result.DescribeCompatibility(),
            advisory = true
        };
    }

    private static object RiskReport(SceneSnapshot scene, MapProject project, JsonElement args) =>
        GodotMBToolset.MapCore.RiskReport.Build(scene, project.GeometryAt(scene),
            args.TryGetProperty("code", out _) ? args.TerrainCode() : null);
}
