using ProbeTerrainCompatibility = GodotMBToolset.MapCore.TerrainCodeCompatibility;

namespace GodotMBToolset.MapCore;

// Offline advisory connectivity findings keyed to the committed revision and
// stable object IDs. Route checks use committed AI mesh topology plus terrain
// bounds/heights, are advisory estimates only, and never mutate canonical state.
public static class RouteCheck
{
    public const double MaxSlopeDegrees = 45.0;
    public const double EntryClearance = 0.8;

    public const string AdvisoryScope =
        "Offline advisory route estimate only; connectivity from committed AI mesh topology and terrain data "
        + "is not canonical truth, does not enter SCO object numbering or placement, and cannot satisfy G3-G5.";

    public static readonly string[] Codes = ["blocked_entry", "outside_bounds", "unreachable_spawn"];

    public sealed record RouteFinding(
        long Revision, string ContentHash, Guid ObjectId, string Code, string Category,
        string Status, bool Advisory, bool Estimated, string Reason, Dictionary<string, object?> Evidence);

    public sealed record Result(
        long Revision, string ContentHash, bool Advisory, bool Estimated, string AdvisoryScope,
        string[] FindingCodes, Dictionary<string, object> Thresholds,
        Dictionary<string, Dictionary<string, object?>> Sources,
        Dictionary<string, object?>? TerrainCodeCompatibility,
        Dictionary<string, int> Summary,
        RouteFinding[] Findings);

    public static Result Build(SceneSnapshot scene, SceneGeometry geometry, string? terrainCode = null)
    {
        ProbeTerrainCompatibility? compatibility = null;
        if (terrainCode is not null)
            compatibility = TerrainCode.Decode(terrainCode, scene.Terrain).Compatibility;

        var mesh = geometry.AiMesh;
        var navUsable = mesh is not null && mesh.Vertices.Length > 0 && mesh.Faces.Length > 0;
        var groundBounds = scene.Terrain is { } terrain && terrain.Width >= 2 && terrain.Height >= 2
            ? new ProbeBounds(0, 0, (int)terrain.Width - 1, (int)terrain.Height - 1)
            : null;
        var meshBounds = MeshBounds(mesh);
        var bounds = UnionBounds(groundBounds, meshBounds);
        var boundsSource = groundBounds is not null && meshBounds is not null
            ? "union_sco_ground_bounds_sco_ai_mesh_bounds"
            : groundBounds is not null ? "sco_ground_bounds"
            : meshBounds is not null ? "sco_ai_mesh_bounds" : "missing_source";

        var summary = Codes.ToDictionary(code => code, _ => 0);
        var findings = new List<RouteFinding>();

        // Build passable face components from shared-edge adjacency and face slopes.
        var faceComponent = new int?[mesh?.Faces.Length ?? 0];
        var faceSlopes = new double[mesh?.Faces.Length ?? 0];
        var componentCount = 0;
        if (navUsable)
        {
            var edgeFaces = new Dictionary<(uint, uint), List<int>>();
            for (var faceIndex = 0; faceIndex < mesh!.Faces.Length; faceIndex++)
            {
                var face = mesh.Faces[faceIndex];
                faceSlopes[faceIndex] = FaceSlopeDegrees(mesh, face);
                if (face.Length < 3 || faceSlopes[faceIndex] > MaxSlopeDegrees) continue;
                var valid = face.All(index => index < (uint)mesh.Vertices.Length);
                if (!valid) continue;
                for (var corner = 0; corner < face.Length; corner++)
                {
                    var a = face[corner];
                    var b = face[(corner + 1) % face.Length];
                    if (a == b) continue;
                    var key = a < b ? (a, b) : (b, a);
                    if (!edgeFaces.TryGetValue(key, out var faces)) edgeFaces[key] = faces = [];
                    faces.Add(faceIndex);
                }
            }
            var adjacency = new Dictionary<int, HashSet<int>>();
            foreach (var faces in edgeFaces.Values)
            {
                if (faces.Count < 2) continue;
                for (var i = 0; i < faces.Count; i++)
                {
                    if (!adjacency.TryGetValue(faces[i], out var first)) adjacency[faces[i]] = first = [];
                    for (var j = i + 1; j < faces.Count; j++)
                    {
                        if (!adjacency.TryGetValue(faces[j], out var second)) adjacency[faces[j]] = second = [];
                        first.Add(faces[j]);
                        second.Add(faces[i]);
                    }
                }
            }
            for (var faceIndex = 0; faceIndex < mesh.Faces.Length; faceIndex++)
            {
                if (faceComponent[faceIndex].HasValue || faceSlopes[faceIndex] > MaxSlopeDegrees
                    || mesh.Faces[faceIndex].Length < 3
                    || mesh.Faces[faceIndex].Any(index => index >= (uint)mesh.Vertices.Length))
                    continue;
                var component = componentCount++;
                var queue = new Queue<int>();
                queue.Enqueue(faceIndex);
                faceComponent[faceIndex] = component;
                while (queue.Count > 0)
                {
                    var current = queue.Dequeue();
                    if (!adjacency.TryGetValue(current, out var neighbours)) continue;
                    foreach (var neighbour in neighbours)
                    {
                        if (faceComponent[neighbour].HasValue) continue;
                        faceComponent[neighbour] = component;
                        queue.Enqueue(neighbour);
                    }
                }
            }
        }

        var entries = scene.Objects.Where(o => o.Kind == ObjectKind.Entry).ToArray();
        var entryComponents = new int?[entries.Length];
        if (navUsable)
        {
            for (var index = 0; index < entries.Length; index++)
            {
                var entry = entries[index];
                var bestFace = -1;
                var bestDelta = double.MaxValue;
                for (var faceIndex = 0; faceIndex < mesh!.Faces.Length; faceIndex++)
                {
                    if (!faceComponent[faceIndex].HasValue) continue;
                    var height = FaceHeight(mesh, faceIndex, entry.Position.X, entry.Position.Y);
                    if (height is not double hit) continue;
                    var delta = Math.Abs(hit - entry.Position.Z);
                    if (delta < bestDelta) { bestDelta = delta; bestFace = faceIndex; }
                }
                entryComponents[index] = bestFace >= 0 ? faceComponent[bestFace] : null;
            }
        }

        void Add(SceneObject obj, string code, string category, string status, string reason,
            Dictionary<string, object?> evidence)
        {
            findings.Add(new RouteFinding(scene.Revision, scene.ContentHash, obj.Id, code, category,
                status, true, true, reason, evidence));
            summary[code]++;
        }

        for (var index = 0; index < entries.Length; index++)
        {
            var entry = entries[index];
            var x = entry.Position.X;
            var y = entry.Position.Y;
            if (bounds is not null && (x < bounds.MinX || x > bounds.MaxX || y < bounds.MinY || y > bounds.MaxY))
            {
                Add(entry, "outside_bounds", "bounds", "estimated",
                    "Entry lies outside the available committed terrain/AI mesh bounds; spawn reachability is an offline estimate.",
                    new Dictionary<string, object?>
                    {
                        ["position"] = entry.Position, ["bounds"] = bounds, ["bounds_source"] = boundsSource
                    });
            }

            foreach (var obj in scene.Objects)
            {
                if (obj.Kind == ObjectKind.Entry) continue;
                var dx = obj.Position.X - entry.Position.X;
                var dy = obj.Position.Y - entry.Position.Y;
                var dz = Math.Abs(obj.Position.Z - entry.Position.Z);
                var distance = Math.Sqrt(dx * dx + dy * dy);
                if (distance <= EntryClearance && dz <= EntryClearance)
                {
                    Add(entry, "blocked_entry", "clearance", "estimated",
                        "An object lies within the estimated entry clearance radius; live passage remains unverified.",
                        new Dictionary<string, object?>
                        {
                            ["related_object_id"] = obj.Id, ["distance_xy"] = distance,
                            ["distance_z"] = dz, ["entry_clearance_m"] = EntryClearance
                        });
                }
            }

            if (navUsable)
            {
                var component = entryComponents[index];
                if (component is null)
                {
                    Add(entry, "unreachable_spawn", "connectivity", "no_nav_face",
                        "Entry lies on no passable committed AI mesh face; spawn reachability cannot be established offline.",
                        new Dictionary<string, object?>
                        {
                            ["component"] = null, ["nav_faces"] = mesh!.Faces.Length,
                            ["passable_components"] = componentCount, ["max_slope_deg"] = MaxSlopeDegrees
                        });
                }
                else
                {
                    var otherIndex = -1;
                    for (var candidate = 0; candidate < entries.Length; candidate++)
                    {
                        if (candidate == index) continue;
                        if (entryComponents[candidate] is int other && other != component.Value)
                        {
                            otherIndex = candidate;
                            break;
                        }
                    }
                    if (otherIndex >= 0)
                    {
                        Add(entry, "unreachable_spawn", "connectivity", "estimated",
                            "Entry sits on an AI mesh component disconnected from another committed entry; passage is an offline estimate.",
                            new Dictionary<string, object?>
                            {
                                ["component"] = component.Value,
                                ["related_object_id"] = entries[otherIndex].Id,
                                ["related_component"] = entryComponents[otherIndex],
                                ["passable_components"] = componentCount,
                                ["max_slope_deg"] = MaxSlopeDegrees
                            });
                    }
                }
            }
        }

        var ordered = findings.ToArray();
        summary["total"] = ordered.Length;
        var sources = new Dictionary<string, Dictionary<string, object?>>
        {
            ["nav"] = navUsable
                ? new()
                {
                    ["available"] = true, ["status"] = "ok", ["source"] = "sco_ai_mesh",
                    ["vertices"] = mesh!.Vertices.Length, ["faces"] = mesh.Faces.Length,
                    ["passable_components"] = componentCount, ["max_slope_deg"] = MaxSlopeDegrees,
                    ["reason"] = "Committed AI mesh topology and vertex heights are available; connectivity is advisory."
                }
                : new()
                {
                    ["available"] = false, ["status"] = "missing_source", ["source"] = null,
                    ["missing_source"] = "sco_ai_mesh",
                    ["reason"] = "The committed SCO has no usable AI mesh; route connectivity is not estimated."
                },
            ["ground"] = new()
            {
                ["available"] = scene.Terrain is not null,
                ["status"] = scene.Terrain is null ? "missing_source" : "available",
                ["source"] = scene.Terrain is null ? null : "sco_terrain_summary",
                ["bounds"] = groundBounds
            },
            ["bounds"] = bounds is not null
                ? new() { ["status"] = "ok", ["source"] = boundsSource, ["bounds"] = bounds }
                : new() { ["status"] = "missing_source", ["missing_source"] = "scene_bounds" }
        };

        return new Result(
            scene.Revision, scene.ContentHash, true, true, AdvisoryScope, Codes,
            new Dictionary<string, object>
            {
                ["advisory"] = true,
                ["estimated"] = true,
                ["source"] = "src/MapCore/RouteCheck.cs",
                ["max_slope_deg"] = MaxSlopeDegrees,
                ["entry_clearance_m"] = EntryClearance,
                ["calibration"] = "Offline estimate only; calibrate at G4; not a game fact."
            },
            sources, compatibility is null ? null : new Dictionary<string, object?>
            {
                ["code"] = compatibility.Code, ["grids_agree"] = compatibility.GridsAgree,
                ["step_agreement"] = compatibility.StepAgreement,
                ["preview_only"] = compatibility.PreviewOnly, ["reason"] = compatibility.Reason
            },
            summary, ordered);
    }

    public static double FaceSlopeDegrees(AiMeshGeometry mesh, uint[] face)
    {
        if (face.Length < 3) return 90.0;
        double nx = 0, ny = 0, nz = 0;
        for (var corner = 0; corner < face.Length; corner++)
        {
            var a = face[corner];
            var b = face[(corner + 1) % face.Length];
            if (a >= (uint)mesh.Vertices.Length || b >= (uint)mesh.Vertices.Length) return 90.0;
            var va = mesh.Vertices[a];
            var vb = mesh.Vertices[b];
            nx += (va.Y - vb.Y) * (va.Z + vb.Z);
            ny += (va.Z - vb.Z) * (va.X + vb.X);
            nz += (va.X - vb.X) * (va.Y + vb.Y);
        }
        var length = Math.Sqrt(nx * nx + ny * ny + nz * nz);
        if (length < 1e-12) return 90.0;
        return Math.Atan2(Math.Sqrt(nx * nx + ny * ny), Math.Abs(nz)) * 180.0 / Math.PI;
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
            if (s >= -1e-6 && t >= -1e-6 && s + t <= 1 + 1e-6)
                return (1 - s - t) * a.Z + s * b.Z + t * c.Z;
        }
        return null;
    }

    private static ProbeBounds? MeshBounds(AiMeshGeometry? mesh)
    {
        if (mesh is null || mesh.Vertices.Length == 0) return null;
        var minX = double.MaxValue;
        var minY = double.MaxValue;
        var maxX = double.MinValue;
        var maxY = double.MinValue;
        foreach (var vertex in mesh.Vertices)
        {
            minX = Math.Min(minX, vertex.X);
            minY = Math.Min(minY, vertex.Y);
            maxX = Math.Max(maxX, vertex.X);
            maxY = Math.Max(maxY, vertex.Y);
        }
        return new ProbeBounds((int)Math.Floor(minX), (int)Math.Floor(minY),
            (int)Math.Ceiling(maxX), (int)Math.Ceiling(maxY));
    }

    private static ProbeBounds? UnionBounds(ProbeBounds? first, ProbeBounds? second)
    {
        if (first is null) return second;
        if (second is null) return first;
        return new ProbeBounds(Math.Min(first.MinX, second.MinX), Math.Min(first.MinY, second.MinY),
            Math.Max(first.MaxX, second.MaxX), Math.Max(first.MaxY, second.MaxY));
    }
}