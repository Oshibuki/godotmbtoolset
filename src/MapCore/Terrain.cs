using System.Buffers.Binary;
using System.Collections.Immutable;

namespace GodotMBToolset.MapCore;

public sealed record TerrainLayer(int Index, string Name, bool Enabled, string Kind);
public sealed record TerrainElevation(double Min, double Max, int NonZeroCount);
public sealed record TerrainMaterial(int Index, int Weight);
public sealed record TerrainCell(double Elevation, uint Leveling, ImmutableArray<TerrainMaterial> Materials);

public sealed class TerrainModel
{
    private const int MaxDimension = 512;
    private const int MaxCells = 262144;
    private const int MaxLayers = 64;
    private const int ElevationIndex = -7793;
    private const int LevelingIndex = -12565;

    public bool Available { get; }
    public string Status { get; }
    public string? Diagnostic { get; }
    public int? Width { get; }
    public int? Height { get; }
    public ImmutableArray<TerrainLayer> Layers { get; }
    public TerrainElevation? Elevation { get; }
    public ImmutableArray<TerrainCell> Cells { get; }

    public int TotalCells => Available && Width is int width && Height is int height
        ? checked(width * height)
        : 0;

    private TerrainModel(
        bool available, string status, string? diagnostic, int? width, int? height,
        ImmutableArray<TerrainLayer> layers, TerrainElevation? elevation, ImmutableArray<TerrainCell> cells)
    {
        Available = available;
        Status = status;
        Diagnostic = diagnostic;
        Width = width;
        Height = height;
        Layers = layers;
        Elevation = elevation;
        Cells = cells;
    }

    internal static TerrainModel From(TerrainSection? section)
    {
        if (section is null)
            return Unavailable("missing", "Scene has no SCO terrain section; no terrain mesh is available.");

        int? reportedWidth = section.Width <= int.MaxValue ? (int)section.Width : null;
        int? reportedHeight = section.Height <= int.MaxValue ? (int)section.Height : null;
        if (section.Width < 2 || section.Height < 2 || section.Width > MaxDimension || section.Height > MaxDimension ||
            (ulong)section.Width * section.Height > MaxCells)
        {
            return Unavailable("incompatible",
                $"Terrain grid {section.Width}x{section.Height} is outside the supported 2..{MaxDimension} per-axis range or the {MaxCells}-cell cap.",
                reportedWidth, reportedHeight);
        }

        if (section.Layers.Count > MaxLayers)
        {
            return Unavailable("incompatible",
                $"Terrain section declares {section.Layers.Count} layers; at most {MaxLayers} are supported.",
                reportedWidth, reportedHeight);
        }

        var layers = section.Layers.Select(layer => new TerrainLayer(
            layer.Index, layer.Name, layer.Enabled == 1, KindOf(layer))).ToImmutableArray();

        var unsupported = section.Layers.FirstOrDefault(layer => layer.Enabled > 1);
        if (unsupported is not null)
        {
            return Unavailable("incompatible",
                $"Terrain layer {unsupported.Index} has unsupported enabled flag {unsupported.Enabled}.",
                reportedWidth, reportedHeight, layers);
        }

        var elevationLayers = section.Layers.Where(layer => KindOf(layer) == "elevation").ToArray();
        if (elevationLayers.Length != 1)
        {
            return Unavailable("incompatible",
                "Terrain section must contain exactly one ground_elevation layer.",
                reportedWidth, reportedHeight, layers);
        }

        var elevationLayer = elevationLayers[0];
        if (elevationLayer.Index != ElevationIndex)
        {
            return Unavailable("incompatible",
                $"Terrain ground_elevation layer has unexpected index {elevationLayer.Index}.",
                reportedWidth, reportedHeight, layers);
        }

        if (elevationLayer.Enabled != 1)
        {
            return Unavailable("incompatible",
                "Terrain section has no enabled ground_elevation layer.",
                reportedWidth, reportedHeight, layers);
        }

        var levelingLayers = section.Layers.Where(layer => KindOf(layer) == "leveling").ToArray();
        if (levelingLayers.Length > 1)
        {
            return Unavailable("incompatible",
                "Terrain section contains more than one ground_leveling layer.",
                reportedWidth, reportedHeight, layers);
        }

        var levelingLayer = levelingLayers.FirstOrDefault();
        if (levelingLayer is not null && levelingLayer.Index != LevelingIndex)
        {
            return Unavailable("incompatible",
                $"Terrain ground_leveling layer has unexpected index {levelingLayer.Index}.",
                reportedWidth, reportedHeight, layers);
        }

        var width = (int)section.Width;
        var height = (int)section.Height;
        var cellsCount = width * height;
        var elevationValues = DecodeFloats(elevationLayer, cellsCount);
        if (elevationValues.Any(value => !float.IsFinite(value)))
        {
            return Unavailable("incompatible",
                "Terrain ground_elevation contains non-finite values.",
                reportedWidth, reportedHeight, layers);
        }

        var levelingValues = levelingLayer is { Enabled: 1 }
            ? DecodeUInt32s(levelingLayer, cellsCount)
            : null;
        var materialValues = section.Layers
            .Where(layer => KindOf(layer) == "material" && layer.Enabled == 1)
            .Select(layer => (layer.Index, Values: DecodeBytes(layer, cellsCount)))
            .ToArray();

        double minimum = double.MaxValue;
        double maximum = double.MinValue;
        var nonZeroCount = 0;
        foreach (var value in elevationValues)
        {
            if (value < minimum) minimum = value;
            if (value > maximum) maximum = value;
            if (value != 0f) nonZeroCount++;
        }

        var cells = ImmutableArray.CreateBuilder<TerrainCell>(cellsCount);
        for (var index = 0; index < cellsCount; index++)
        {
            var materials = ImmutableArray.CreateBuilder<TerrainMaterial>();
            foreach (var (layerIndex, values) in materialValues)
                if (values[index] != 0)
                    materials.Add(new TerrainMaterial(layerIndex, values[index]));
            cells.Add(new TerrainCell(
                elevationValues[index], levelingValues?[index] ?? 0u, materials.ToImmutable()));
        }

        return new TerrainModel(
            true, "available", null, width, height, layers,
            new TerrainElevation(minimum, maximum, nonZeroCount), cells.MoveToImmutable());
    }

    private static TerrainModel Unavailable(
        string status, string diagnostic, int? width = null, int? height = null,
        ImmutableArray<TerrainLayer> layers = default)
    {
        if (layers.IsDefault) layers = ImmutableArray<TerrainLayer>.Empty;
        return new TerrainModel(false, status, diagnostic, width, height, layers, null,
            ImmutableArray<TerrainCell>.Empty);
    }

    private static string KindOf(GroundLayer layer)
    {
        if (layer.NameBytes.AsSpan().SequenceEqual("ground_elevation"u8)) return "elevation";
        if (layer.NameBytes.AsSpan().SequenceEqual("ground_leveling"u8)) return "leveling";
        return "material";
    }

    private delegate T ElementReader<T>(ReadOnlySpan<byte> bytes);

    private static T[] Decode<T>(GroundLayer layer, int cells, int elementSize, ElementReader<T> read)
    {
        var values = new T[cells];
        var position = 0;
        foreach (var block in layer.Blocks)
        {
            position = checked(position + (int)block.ZeroRunLength);
            if (position > cells)
                throw new InvalidDataException($"Terrain layer {layer.Index} RLE zero run exceeds the grid.");
            if (!block.HasElements) continue;
            var elementCount = checked((int)block.ElementCount);
            if (position + elementCount > cells)
                throw new InvalidDataException($"Terrain layer {layer.Index} RLE elements exceed the grid.");
            if (block.ElementBytes.Length != checked(elementCount * elementSize))
                throw new InvalidDataException($"Terrain layer {layer.Index} RLE element byte count is inconsistent.");
            for (var index = 0; index < elementCount; index++)
                values[position + index] = read(block.ElementBytes.AsSpan(index * elementSize, elementSize));
            position += elementCount;
        }
        if (position != cells)
            throw new InvalidDataException($"Terrain layer {layer.Index} covers {position} cells, expected {cells}.");
        return values;
    }

    private static float[] DecodeFloats(GroundLayer layer, int cells) =>
        Decode(layer, cells, 4, span => BinaryPrimitives.ReadSingleLittleEndian(span));

    private static uint[] DecodeUInt32s(GroundLayer layer, int cells) =>
        Decode(layer, cells, 4, span => BinaryPrimitives.ReadUInt32LittleEndian(span));

    private static byte[] DecodeBytes(GroundLayer layer, int cells) =>
        Decode(layer, cells, 1, span => span[0]);
}