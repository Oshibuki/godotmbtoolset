namespace GodotMBToolset.MapCore;

// Placement surface anchor for auto-grounding an object position.
public enum PlacementAnchor { Ground, Water, Nav, Model }

// A placement request specifies an XY coordinate and how to resolve Z.
// If Z is provided it is used directly; otherwise the anchor surface is probed.
public sealed record PlacementRequest(
    double X, double Y, PlacementAnchor Anchor, double? Z = null, int? Face = null, string? TerrainCode = null);

// Result of resolving a placement request to a concrete NativePosition.
public sealed record PlacementResult(
    bool Success, NativePosition Position, string Source, string Reason,
    double? Height, int? Face)
{
    public static PlacementResult Fail(string reason) =>
        new(false, new(0, 0, 0), string.Empty, reason, null, null);
}

// Pure, side-effect-free placement resolver.
// Reuses HeightProbe to resolve the Z coordinate from the committed SCO geometry.
// Never substitutes a zero height for an unavailable source.
public static class PlacementResolver
{
    public static PlacementResult Resolve(SceneSnapshot scene, SceneGeometry geometry, PlacementRequest request)
    {
        // Explicit Z wins — no probing needed.
        if (request.Z is double z)
        {
            var position = new NativePosition(request.X, request.Y, z);
            position.Validate();
            return new(true, position, "explicit_z", "Z was provided explicitly; no surface probing needed.", z, null);
        }

        var probeSurface = request.Anchor switch
        {
            PlacementAnchor.Ground => ProbeSurface.Ground,
            PlacementAnchor.Water => ProbeSurface.Water,
            PlacementAnchor.Nav => ProbeSurface.Nav,
            PlacementAnchor.Model => ProbeSurface.Model,
            _ => throw new ArgumentOutOfRangeException(nameof(request.Anchor))
        };

        var probeRequest = new ProbeRequest(request.X, request.Y, probeSurface,
            request.TerrainCode, request.Face);
        var probe = HeightProbe.Probe(scene, geometry, probeRequest);

        if (!probe.Available || probe.Height is not double height)
            return PlacementResult.Fail(probe.Reason);

        var resolved = new NativePosition(request.X, request.Y, height);
        resolved.Validate();
        return new(true, resolved, probe.Source!, probe.Reason, height, probe.Face);
    }
}
