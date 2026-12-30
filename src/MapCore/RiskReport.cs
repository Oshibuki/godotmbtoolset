using ProbeTerrainCompatibility = GodotMBToolset.MapCore.TerrainCodeCompatibility;

namespace GodotMBToolset.MapCore;

// Offline advisory risk findings over the committed scene revision.
// Uses HeightProbe as the single surface-availability seam and never substitutes
// zero heights or zero model bounds. Findings are advisory evidence only; they
// cannot satisfy G2-G5 in place of a live Warband load or human review.
public static class RiskReport
{
    private const string NotesSection = "docs/design/warband-map-making-notes.md section 7";
    private const string WaterNote = "docs/design/warband-map-making-notes.md section 5";
    private const string OfflineProxies = "src/MapCore/RiskReport.cs";
    private const string Calibration =
        "Offline estimate only; unconfirmed on the target Warband build and subject to G4 calibration; not a game fact.";
    private const string AdvisoryScope =
        "Offline advisory evidence only; findings are estimates subject to G4 calibration and cannot satisfy G2-G5 "
        + "in place of a live Warband load or human review.";

    private const double WaterTolerance = 0.05;
    private const double SlopeLimitDeg = 25.0;
    private const double PossibleOverlapRadius = 0.5;
    private const double SpawnOverlapRadius = 2.0;
    private const double EntryClearance = 0.8;
    private const double IdenticalOriginEpsilon = 1e-6;

    public static readonly string[] Codes =
    [
        "underwater", "on_nav", "steep", "outside", "missing_bounds",
        "overlap", "possible_overlap", "spawn_overlap", "blocked_entry"
    ];

    private static readonly Dictionary<string, string> CodeThresholds = new()
    {
        ["underwater"] = "water_tolerance_m",
        ["steep"] = "slope_limit_deg",
        ["possible_overlap"] = "possible_overlap_radius_m",
        ["spawn_overlap"] = "spawn_overlap_radius_m",
        ["blocked_entry"] = "entry_clearance_m"
    };

    public sealed record RiskFinding(
        long Revision, string ContentHash, Guid ObjectId, string Code, string Category,
        string Status, bool Advisory, string Reason, Dictionary<string, object?> Evidence);

    public sealed record Result(
        long Revision, string ContentHash, bool Advisory, string AdvisoryScope, bool PreviewOnly,
        string[] FindingCodes, Dictionary<string, object> Thresholds,
        Dictionary<string, Dictionary<string, object?>> Sources,
        Dictionary<string, object?>? TerrainCodeCompatibility,
        Dictionary<string, int> Summary,
        RiskFinding[] Findings,
        RiskFinding[] ConfirmedIntersections,
        RiskFinding[] SuspectedIntersections,
        RouteCheck.Result RouteCheck);

    public static Result Build(SceneSnapshot scene, SceneGeometry geometry, string? terrainCode = null)
    {
        var ground = HeightProbe.Probe(scene, geometry, new ProbeRequest(0, 0, ProbeSurface.Ground, terrainCode));
        var water = HeightProbe.Probe(scene, geometry, new ProbeRequest(0, 0, ProbeSurface.Water, terrainCode));
        var navState = HeightProbe.Probe(scene, geometry, new ProbeRequest(0, 0, ProbeSurface.Nav, terrainCode));
        var model = HeightProbe.Probe(scene, geometry, new ProbeRequest(0, 0, ProbeSurface.Model, terrainCode));

        var groundUsable = ground.Available && !ground.PreviewOnly;
        var waterUsable = water.Available && water.Height is double;
        var navUsable = geometry.AiMesh is not null;
        var thresholds = Thresholds();
        var summary = Codes.ToDictionary(code => code, _ => 0);
        var findings = new List<RiskFinding>();

        var groundElevationBounds = ground.Bounds;
        var meshBounds = MeshBounds(geometry.AiMesh);
        var bounds = UnionBounds(groundElevationBounds, meshBounds);
        var boundsSource = groundElevationBounds is not null && meshBounds is not null
            ? "union_sco_ground_elevation_sco_ai_mesh_bounds"
            : groundElevationBounds is not null ? "sco_ground_elevation" : "sco_ai_mesh_bounds";
        var sources = new Dictionary<string, Dictionary<string, object?>>
        {
            ["ground"] = ground.Describe(),
            ["water"] = water.Describe(),
            ["nav"] = navState.MissingSource is not null
                ? navState.Describe()
                : new()
                {
                    ["kind"] = "nav", ["available"] = true, ["preview_only"] = false, ["estimated"] = false,
                    ["status"] = "ok", ["source"] = "sco_ai_mesh", ["missing_source"] = null,
                    ["reason"] = "Committed SCO AI mesh is available; per-object face coverage is reported in on_nav findings.",
                    ["sampling"] = null
                },
            ["model"] = model.Describe(),
            ["bounds"] = bounds is not null
                ? new() { ["status"] = "ok", ["source"] = boundsSource, ["bounds"] = bounds }
                : new()
                {
                    ["status"] = "missing_source", ["missing_source"] = "scene_bounds",
                    ["reason"] = "No committed ground grid or AI mesh vertex bounds are available; no zero bounds are substituted."
                }
        };

        void Add(SceneObject obj, string code, string category, string status, string reason,
            Dictionary<string, object?> evidence)
        {
            if (CodeThresholds.TryGetValue(code, out var thresholdKey))
                evidence["threshold"] = thresholds[thresholdKey];
            findings.Add(new RiskFinding(scene.Revision, scene.ContentHash, obj.Id, code, category,
                status, true, reason, evidence));
            summary[code]++;
        }

        void AddPair(SceneObject first, SceneObject second, string code, string category, string status,
            string reason, double distance, double dz, string otherKey, Dictionary<string, object?> extra)
        {
            Add(first, code, category, status, reason, PairEvidence(second, distance, dz, otherKey, extra));
            Add(second, code, category, status, reason, PairEvidence(first, distance, dz, otherKey, extra));
        }

        var objects = scene.Objects;
        foreach (var obj in objects)
        {
            var x = obj.Position.X;
            var y = obj.Position.Y;
            var z = obj.Position.Z;

            Add(obj, "missing_bounds", "missing_source", model.Status,
                "Model bounds are required to confirm geometric extent but are outside committed SCO state. "
                + model.Reason,
                new() { ["missing_source"] = model.MissingSource, ["brf_bounds_available"] = false });

            if (bounds is not null && (x < bounds.MinX || x > bounds.MaxX || y < bounds.MinY || y > bounds.MaxY))
                Add(obj, "outside", "bounds", "outside",
                    "The committed object origin lies outside the available scene bounds.",
                    new()
                    {
                        ["position"] = obj.Position, ["bounds"] = bounds, ["bounds_source"] = boundsSource
                    });

            if (groundUsable && waterUsable)
            {
                var localGround = HeightProbe.Probe(scene, geometry,
                    new ProbeRequest(x, y, ProbeSurface.Ground, terrainCode));
                var waterZ = water.Height!.Value;
                if (z < waterZ + WaterTolerance)
                {
                    var underwaterEvidence = new Dictionary<string, object?>
                    {
                        ["bottom_z"] = z, ["bottom_reference"] = "committed_origin_z_proxy",
                        ["brf_bounds_available"] = false, ["water_z"] = waterZ,
                        ["water_tolerance_m"] = WaterTolerance, ["water_source"] = water.Source,
                        ["ground_status"] = localGround.Status, ["ground_sampling"] = localGround.Sampling
                    };
                    if (localGround.Height is double groundZ) underwaterEvidence["ground_z"] = groundZ;
                    Add(obj, "underwater", "surface", "estimated",
                        "Committed origin Z is below the estimated water surface within the documented tolerance; "
                        + "model bounds are missing, so origin Z is an explicit bottom proxy.",
                        underwaterEvidence);
                }

                if (localGround.Available && localGround.Height is double localZ
                    && groundElevationBounds is not null)
                {
                    var slope = SlopeDegrees(scene, geometry, groundElevationBounds, x, y, terrainCode);
                    if (slope is double degrees && degrees > SlopeLimitDeg)
                        Add(obj, "steep", "surface", "estimated",
                            "Committed ground elevation exceeds the documented offline slope limit.",
                            new()
                            {
                                ["slope_deg"] = degrees, ["slope_limit_deg"] = SlopeLimitDeg,
                                ["ground_z"] = localZ, ["ground_sampling"] = localGround.Sampling,
                                ["source"] = localGround.Source
                            });
                }
            }

            if (navUsable && obj.Kind == ObjectKind.Prop)
            {
                var nav = HeightProbe.Probe(scene, geometry,
                    new ProbeRequest(x, y, ProbeSurface.Nav, terrainCode));
                if (nav.Available || nav.Status == "multiple_faces")
                {
                    var evidence = new Dictionary<string, object?>
                    {
                        ["nav_status"] = nav.Status, ["source"] = nav.Source,
                        ["reason"] = nav.Reason
                    };
                    if (nav.Height is double navZ) evidence["nav_z"] = navZ;
                    if (nav.Face is int face) evidence["face"] = face;
                    if (nav.FaceCandidates is not null) evidence["face_candidates"] = nav.FaceCandidates;
                    Add(obj, "on_nav", "surface", nav.Status,
                        "Prop origin lies on a committed AI mesh face; check passage width before editing.",
                        evidence);
                }
            }
        }

        for (var i = 0; i < objects.Length; i++)
        {
            for (var j = i + 1; j < objects.Length; j++)
            {
                var first = objects[i];
                var second = objects[j];
                var (_, _, dz, distance) = Delta(first, second);

                if (distance <= IdenticalOriginEpsilon && dz <= IdenticalOriginEpsilon)
                    AddPair(first, second, "overlap", "confirmed_intersection", "confirmed_origin",
                        "Two objects share an identical committed origin; static geometry intersection is confirmed "
                        + "at that point even though BRF bounds cannot quantify full extent.",
                        distance, dz, "related_object_id", new());
                else if (distance <= PossibleOverlapRadius && dz <= PossibleOverlapRadius)
                    AddPair(first, second, "possible_overlap", "suspected_intersection", "suspected_proximity",
                        "Committed origins are within the offline proximity radius; BRF model bounds are unavailable, "
                        + "so a static geometry intersection is suspected rather than confirmed.",
                        distance, dz, "related_object_id",
                        new() { ["possible_overlap_radius_m"] = PossibleOverlapRadius });
            }
        }

        foreach (var entry in objects.Where(o => o.Kind == ObjectKind.Entry))
        {
            foreach (var obj in objects)
            {
                if (obj.Kind == ObjectKind.Entry) continue;
                var (_, _, dz, distance) = Delta(obj, entry);

                if (distance <= SpawnOverlapRadius && dz <= SpawnOverlapRadius)
                    Add(obj, "spawn_overlap", "clearance", "suspected_spawn_area",
                        "Object lies within the estimated spawn/entry area around a committed entry.",
                        new()
                        {
                            ["related_entry_id"] = entry.Id, ["entry_no"] = entry.EntryNo,
                            ["distance_xy"] = distance, ["distance_z"] = dz,
                            ["spawn_overlap_radius_m"] = SpawnOverlapRadius
                        });

                if (distance <= EntryClearance && dz <= EntryClearance)
                    Add(entry, "blocked_entry", "clearance", "suspected_blockage",
                        "An object lies inside the estimated entry clearance radius; live passage remains unverified.",
                        new()
                        {
                            ["blocking_object_id"] = obj.Id, ["distance_xy"] = distance, ["distance_z"] = dz,
                            ["entry_clearance_m"] = EntryClearance
                        });
            }
        }

        var ordered = findings.ToArray();
        var confirmed = ordered.Where(f => f.Code == "overlap").ToArray();
        var suspected = ordered.Where(f => f.Code == "possible_overlap").ToArray();
        summary["total"] = ordered.Length;
        summary["confirmed_intersections"] = confirmed.Length;
        summary["suspected_intersections"] = suspected.Length;

        return new Result(scene.Revision, scene.ContentHash, true, AdvisoryScope,
            ground.PreviewOnly, Codes, thresholds, sources, ground.DescribeCompatibility(),
            summary, ordered, confirmed, suspected, RouteCheck.Build(scene, geometry, terrainCode));
    }

    private static Dictionary<string, object> Thresholds() => new()
    {
        ["advisory"] = true,
        ["source"] = NotesSection + " (water tolerance and slope limit), " + WaterNote
            + " (water level estimate), and " + OfflineProxies + " (offline proximity and clearance proxies)",
        ["calibration"] = Calibration,
        ["water_tolerance_m"] = Threshold(WaterTolerance, "m", NotesSection + " (underwater tolerance)"),
        ["slope_limit_deg"] = Threshold(SlopeLimitDeg, "deg", NotesSection + " (steep ground limit)"),
        ["water_level_m"] = Threshold(HeightProbe.EstimatedWaterZ, "m",
            WaterNote + " (macOS reference river surface estimate; scenes.txt water level is outside SCO state)"),
        ["possible_overlap_radius_m"] = Threshold(PossibleOverlapRadius, "m",
            OfflineProxies + " (offline possible-overlap proximity proxy defined in RiskReport; "
            + "not a documented Warband threshold; BRF model bounds unavailable)"),
        ["spawn_overlap_radius_m"] = Threshold(SpawnOverlapRadius, "m",
            OfflineProxies + " (offline spawn/entry area proximity proxy defined in RiskReport; "
            + "not a documented Warband threshold)"),
        ["entry_clearance_m"] = Threshold(EntryClearance, "m",
            OfflineProxies + " (offline entry-clearance proxy in RiskReport using the 0.8 m infantry passage width "
            + "estimate from the " + NotesSection + " navigation.validate table; used here only as an offline "
            + "entry-clearance radius, not as a documented entry clearance)")
    };

    private static Dictionary<string, object> Threshold(double value, string unit, string source) => new()
    {
        ["value"] = value, ["unit"] = unit, ["status"] = "offline_estimate",
        ["source"] = source, ["calibration"] = Calibration
    };

    private static (double Dx, double Dy, double Dz, double DistanceXy) Delta(SceneObject first, SceneObject second)
    {
        var dx = first.Position.X - second.Position.X;
        var dy = first.Position.Y - second.Position.Y;
        var dz = Math.Abs(first.Position.Z - second.Position.Z);
        return (dx, dy, dz, Math.Sqrt(dx * dx + dy * dy));
    }

    private static Dictionary<string, object?> PairEvidence(SceneObject other, double distance, double dz,
        string otherKey, Dictionary<string, object?> extra)
    {
        var evidence = new Dictionary<string, object?>
        {
            [otherKey] = other.Id, ["distance_xy"] = distance, ["distance_z"] = dz
        };
        foreach (var (key, value) in extra) evidence[key] = value;
        return evidence;
    }

    private static ProbeBounds? UnionBounds(ProbeBounds? first, ProbeBounds? second)
    {
        if (first is null) return second;
        if (second is null) return first;
        return new ProbeBounds(Math.Min(first.MinX, second.MinX), Math.Min(first.MinY, second.MinY),
            Math.Max(first.MaxX, second.MaxX), Math.Max(first.MaxY, second.MaxY));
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

    private static double? SlopeDegrees(SceneSnapshot scene, SceneGeometry geometry, ProbeBounds bounds,
        double x, double y, string? terrainCode)
    {
        var x0 = Math.Max(bounds.MinX, x - 1);
        var x1 = Math.Min(bounds.MaxX, x + 1);
        var y0 = Math.Max(bounds.MinY, y - 1);
        var y1 = Math.Min(bounds.MaxY, y + 1);
        if (x1 <= x0 || y1 <= y0) return null;

        double Sample(double sx, double sy) =>
            HeightProbe.Probe(scene, geometry, new ProbeRequest(sx, sy, ProbeSurface.Ground, terrainCode))
                .Height ?? double.NaN;

        var left = Sample(x0, y);
        var right = Sample(x1, y);
        var down = Sample(x, y0);
        var up = Sample(x, y1);
        if (!double.IsFinite(left) || !double.IsFinite(right)
            || !double.IsFinite(down) || !double.IsFinite(up))
            return null;

        var dzdx = (right - left) / (x1 - x0);
        var dzdy = (up - down) / (y1 - y0);
        return Math.Atan(Math.Sqrt(dzdx * dzdx + dzdy * dzdy)) * 180.0 / Math.PI;
    }
}
