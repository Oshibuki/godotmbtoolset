using ProbeTerrainCompatibility = GodotMBToolset.MapCore.TerrainCodeCompatibility;

namespace GodotMBToolset.MapCore;

public enum ProbeSurface { Ground, Water, Nav, Model }

public sealed record AiMeshGeometry(AiVertex[] Vertices, uint[][] Faces);

// Read-only geometry extracted once from the committed SCO source.
// It never replaces canonical state and is never serialized back to disk.
public sealed record SceneGeometry(
    float[]? GroundElevation, uint GroundWidth, uint GroundHeight, AiMeshGeometry? AiMesh);

public sealed record ProbeRequest(
    double X, double Y, ProbeSurface Surface, string? TerrainCode = null, int? Face = null);

public sealed record ProbeBounds(int MinX, int MinY, int MaxX, int MaxY);
public sealed record ProbeFaceCandidate(int Face, double Height);

public sealed record ProbeResult(
    string Kind, bool Available, bool PreviewOnly, bool Estimated, string Status,
    double? Height, string? Source, string? MissingSource, string Reason,
    string? Sampling, ProbeBounds? Bounds, int? Face, ProbeFaceCandidate[]? FaceCandidates,
    ProbeTerrainCompatibility? TerrainCodeCompatibility)
{
    public Dictionary<string, object?> Describe()
    {
        var described = new Dictionary<string, object?>
        {
            ["kind"] = Kind, ["available"] = Available, ["preview_only"] = PreviewOnly,
            ["estimated"] = Estimated, ["status"] = Status, ["source"] = Source,
            ["missing_source"] = MissingSource, ["reason"] = Reason, ["sampling"] = Sampling
        };
        if (Height is double height) described["height"] = height;
        if (Bounds is not null) described["bounds"] = Bounds;
        if (Face is int face) described["face"] = face;
        if (FaceCandidates is not null) described["face_candidates"] = FaceCandidates;
        return described;
    }

    public Dictionary<string, object?>? DescribeCompatibility() =>
        TerrainCodeCompatibility is { } compatibility
            ? new()
            {
                ["code"] = compatibility.Code, ["grids_agree"] = compatibility.GridsAgree,
                ["step_agreement"] = compatibility.StepAgreement,
                ["preview_only"] = compatibility.PreviewOnly, ["reason"] = compatibility.Reason
            }
            : null;
}

// Side-effect-free surface probing over the committed SCO geometry.
// Shared by the MCP read tools and the offline risk report so an unknown or
// unavailable source can never be mistaken for a zero height.
public static class HeightProbe
{
    // Offline estimate from warband-map-making-notes.md section 5 (macOS reference
    // observation); unconfirmed on Windows/WSE2, never a game fact.
    public const double EstimatedWaterZ = -0.30;
    private const double BarycentricTolerance = 1e-6;

    public static ProbeResult Probe(SceneSnapshot scene, SceneGeometry geometry, ProbeRequest request)
    {
        ProbeTerrainCompatibility? compatibility = null;
        if (request.TerrainCode is not null)
        {
            var decoded = TerrainCode.Decode(request.TerrainCode, scene.Terrain);
            compatibility = decoded.Compatibility;
        }

        return request.Surface switch
        {
            ProbeSurface.Ground => Ground(scene, geometry, request, compatibility),
            ProbeSurface.Water => Water(compatibility),
            ProbeSurface.Nav => Nav(geometry, request, compatibility),
            ProbeSurface.Model => Model(compatibility),
            _ => throw new ArgumentOutOfRangeException(nameof(request))
        };
    }

    private static ProbeResult Ground(SceneSnapshot scene, SceneGeometry geometry, ProbeRequest request,
        ProbeTerrainCompatibility? compatibility)
    {
        if (scene.Terrain is null || geometry.GroundElevation is null)
        {
            return Unavailable("ground", "missing_source",
                missingSource: scene.Terrain is null ? "terrain_section" : "ground_elevation",
                reason: "The committed SCO has no ground elevation source; no height is substituted.",
                compatibility: compatibility);
        }

        var bounds = new ProbeBounds(0, 0, (int)scene.Terrain.Width - 1, (int)scene.Terrain.Height - 1);
        var usableGrid = scene.Terrain.Width >= 2 && scene.Terrain.Height >= 2;
        if (compatibility is not null && usableGrid && (!compatibility.GridsAgree || compatibility.PreviewOnly))
        {
            return Unavailable("ground", "preview_only", previewOnly: true,
                reason: "The valid terrain-code grid disagrees with the committed SCO ground grid; the ground surface is preview-only. "
                    + compatibility.Reason,
                compatibility: compatibility, bounds: bounds);
        }

        if (request.X < 0 || request.Y < 0 || request.X > bounds.MaxX || request.Y > bounds.MaxY)
        {
            return Unavailable("ground", "out_of_range",
                reason: "The requested XY lies outside the committed SCO ground grid; no height is substituted.",
                compatibility: compatibility, bounds: bounds);
        }

        var elevation = geometry.GroundElevation;
        var width = (int)scene.Terrain.Width;
        var x0 = (int)Math.Floor(request.X);
        var y0 = (int)Math.Floor(request.Y);
        var x1 = Math.Min(x0 + 1, bounds.MaxX);
        var y1 = Math.Min(y0 + 1, bounds.MaxY);
        var fx = request.X - x0;
        var fy = request.Y - y0;
        var z00 = elevation[y0 * width + x0];
        var z10 = elevation[y0 * width + x1];
        var z01 = elevation[y1 * width + x0];
        var z11 = elevation[y1 * width + x1];
        if (!float.IsFinite(z00) || !float.IsFinite(z10) || !float.IsFinite(z01) || !float.IsFinite(z11))
        {
            return Unavailable("ground", "missing_source", missingSource: "ground_elevation",
                reason: "The committed ground elevation cells are not finite; no height is substituted.",
                compatibility: compatibility, bounds: bounds);
        }

        var height = (1 - fx) * (1 - fy) * z00 + fx * (1 - fy) * z10 + (1 - fx) * fy * z01 + fx * fy * z11;
        return new ProbeResult("ground", true, false, false, "ok", height, "sco_ground_elevation",
            null, "Bilinear sample of committed SCO ground_elevation on origin-aligned 1 m cells; "
                + "the SCO section does not record a terrain step.",
            "sco_ground_grid_bilinear_1m", bounds, null, null, compatibility);
    }

    private static ProbeResult Water(ProbeTerrainCompatibility? compatibility) =>
        new("water", true, false, true, "estimated", EstimatedWaterZ, "documented_water_estimate",
            null, "Offline estimate from Warband map-making notes (macOS reference river surface -0.30 m); "
                + "unconfirmed on other builds and not a game fact. scenes.txt water level is outside committed SCO state.",
            "documented_estimate", null, null, null, compatibility);

    private static ProbeResult Nav(SceneGeometry geometry, ProbeRequest request,
        ProbeTerrainCompatibility? compatibility)
    {
        if (geometry.AiMesh is null)
        {
            return Unavailable("nav", "missing_source", missingSource: "sco_ai_mesh",
                reason: "The committed SCO has no AI mesh section; no navigation height is substituted.",
                compatibility: compatibility);
        }

        var mesh = geometry.AiMesh;
        var hits = new List<ProbeFaceCandidate>();
        if (request.Face is int selected)
        {
            if (selected < mesh.Faces.Length && FaceHeight(mesh, selected, request.X, request.Y) is double z)
                hits.Add(new ProbeFaceCandidate(selected, z));
        }
        else
        {
            for (var i = 0; i < mesh.Faces.Length; i++)
                if (FaceHeight(mesh, i, request.X, request.Y) is double z)
                    hits.Add(new ProbeFaceCandidate(i, z));
        }

        if (hits.Count == 0)
        {
            return Unavailable("nav", "no_face",
                reason: request.Face is int missing
                    ? $"Selected AI mesh face {missing} does not cover the requested XY."
                    : "No committed AI mesh face covers the requested XY.",
                compatibility: compatibility);
        }
        if (hits.Count > 1)
        {
            return Unavailable("nav", "multiple_faces",
                reason: "Multiple committed AI mesh faces cover this XY; select a face explicitly.",
                compatibility: compatibility, faceCandidates: [.. hits]);
        }

        var hit = hits[0];
        return new ProbeResult("nav", true, false, false, "ok", hit.Height, "sco_ai_mesh",
            null, "Barycentric height on the selected committed AI mesh face.",
            "sco_ai_mesh_barycentric", null, hit.Face, null, compatibility);
    }

    private static double? FaceHeight(AiMeshGeometry mesh, int faceIndex, double x, double y)
    {
        var face = mesh.Faces[faceIndex];
        if (face.Length < 3) return null;
        for (var k = 0; k < face.Length - 2; k++)
        {
            if (face[0] >= (uint)mesh.Vertices.Length || face[k + 1] >= (uint)mesh.Vertices.Length
                || face[k + 2] >= (uint)mesh.Vertices.Length)
                continue;
            var a = mesh.Vertices[face[0]];
            var b = mesh.Vertices[face[k + 1]];
            var c = mesh.Vertices[face[k + 2]];
            var det = (b.X - a.X) * (c.Y - a.Y) - (c.X - a.X) * (b.Y - a.Y);
            if (Math.Abs(det) < 1e-9) continue;
            var s = ((x - a.X) * (c.Y - a.Y) - (c.X - a.X) * (y - a.Y)) / det;
            var t = ((b.X - a.X) * (y - a.Y) - (x - a.X) * (b.Y - a.Y)) / det;
            if (s >= -BarycentricTolerance && t >= -BarycentricTolerance
                && s + t <= 1 + BarycentricTolerance)
                return (1 - s - t) * a.Z + s * b.Z + t * c.Z;
        }
        return null;
    }

    private static ProbeResult Model(ProbeTerrainCompatibility? compatibility) =>
        Unavailable("model", "missing_bounds", missingSource: "brf_model_bounds",
            reason: "Committed SCO state records resource names and native IDs only; BRF model bounding boxes "
                + "and model faces are outside this state. No zero height is substituted.",
            compatibility: compatibility);

    private static ProbeResult Unavailable(string kind, string status, bool previewOnly = false,
        string? missingSource = null, string reason = "", ProbeTerrainCompatibility? compatibility = null,
        ProbeBounds? bounds = null, ProbeFaceCandidate[]? faceCandidates = null) =>
        new(kind, false, previewOnly, false, status, null, null, missingSource, reason,
            null, bounds, null, faceCandidates, compatibility);
}
