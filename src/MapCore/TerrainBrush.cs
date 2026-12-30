using System.Collections.Immutable;

namespace GodotMBToolset.MapCore;

// Terrain brush request. The terrain code is the scenes.txt confirmation used to
// prove the requested grid agrees with the committed SCO ground grid before a write.
public sealed record TerrainBrushRequest(string Code, int LayerIndex, ImmutableArray<TerrainCellEdit> Cells);

// Canonical journal form of a terrain brush edit (the terrain code guard is a
// request-time check and does not need to be replayed).
public sealed record TerrainBrushEdit(int LayerIndex, ImmutableArray<TerrainCellEdit> Cells);

public sealed record TerrainCellEdit(int X, int Y, double Value);

public sealed class TerrainBrushException(string code) : Exception(code)
{
    public string Code { get; } = code;
}