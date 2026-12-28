using System.Buffers.Binary;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;

var options = new JsonSerializerOptions
{
    WriteIndented = true,
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    NumberHandling = JsonNumberHandling.AllowNamedFloatingPointLiterals,
};

var inputPath = GetOption(args, "--input");
var outputPath = GetOption(args, "--output");
var summaryPath = GetOption(args, "--summary");
if (inputPath is null || outputPath is null || summaryPath is null)
{
    Console.Error.WriteLine("usage: ScoProbe --input <file.sco> --output <roundtrip.sco> --summary <summary.json>");
    return 2;
}

var inputBytes = File.ReadAllBytes(inputPath);
var inputSha256 = Sha256(inputBytes);
ScoFile file;
byte[] outputBytes;
try
{
    file = ScoFormat.Parse(inputBytes);
    outputBytes = ScoFormat.Serialize(file);
}
catch (Exception ex) when (ex is InvalidDataException or EndOfStreamException or OverflowException)
{
    Console.Error.WriteLine($"SCO parse/serialize failed: {ex.Message}");
    return 1;
}

var outputSha256 = Sha256(outputBytes);
var byteIdentical = inputBytes.AsSpan().SequenceEqual(outputBytes);
var outputDirectory = Path.GetDirectoryName(Path.GetFullPath(outputPath));
if (!string.IsNullOrEmpty(outputDirectory))
{
    Directory.CreateDirectory(outputDirectory);
}

File.WriteAllBytes(outputPath, outputBytes);

var evidence = BuildEvidence(file, Path.GetFileName(inputPath), inputBytes.LongLength, inputSha256, outputBytes.LongLength, outputSha256, byteIdentical);
var summaryDirectory = Path.GetDirectoryName(Path.GetFullPath(summaryPath));
if (!string.IsNullOrEmpty(summaryDirectory))
{
    Directory.CreateDirectory(summaryDirectory);
}

File.WriteAllText(summaryPath, JsonSerializer.Serialize(evidence, options) + Environment.NewLine);
Console.WriteLine($"SCO input {inputBytes.Length} {inputSha256}");
Console.WriteLine($"SCO output {outputBytes.Length} {outputSha256}");
Console.WriteLine($"SCO roundtrip {(byteIdentical ? "identical" : "DIFFERENT")}");
Console.WriteLine($"SCO summary {summaryPath}");
return byteIdentical ? 0 : 2;

static string? GetOption(string[] args, string name)
{
    for (var index = 0; index + 1 < args.Length; index++)
    {
        if (args[index] == name)
        {
            return Path.GetFullPath(args[index + 1]);
        }
    }

    return null;
}

static string Sha256(byte[] data) => Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();

static ScoEvidence BuildEvidence(
    ScoFile file,
    string sourceFileName,
    long inputSize,
    string inputSha256,
    long outputSize,
    string outputSha256,
    bool byteIdentical)
{
    var objects = file.MissionObjects;
    var countsByType = new SortedDictionary<string, int>(StringComparer.Ordinal);
    foreach (var group in objects.GroupBy(item => MissionObject.TypeName(item.Type)))
    {
        countsByType[group.Key] = group.Count();
    }

    var positions = objects.Select(item => item.Position).ToArray();
    var positionBounds = positions.Length == 0
        ? null
        : new BoundsSummary(
            Min: [positions.Min(p => (double)p[0]), positions.Min(p => (double)p[1]), positions.Min(p => (double)p[2])],
            Max: [positions.Max(p => (double)p[0]), positions.Max(p => (double)p[1]), positions.Max(p => (double)p[2])]);

    var orthonormalCount = 0;
    var positiveDeterminantCount = 0;
    var maxOrthogonalityError = 0.0;
    var maxDeterminantError = 0.0;
    foreach (var item in objects)
    {
        var rows = new double[3][];
        for (var row = 0; row < 3; row++)
        {
            rows[row] = [item.RotationMatrix[row * 3], item.RotationMatrix[row * 3 + 1], item.RotationMatrix[row * 3 + 2]];
        }

        var error = 0.0;
        for (var row = 0; row < 3; row++)
        {
            for (var column = 0; column < 3; column++)
            {
                var dot = rows[row][0] * rows[column][0] + rows[row][1] * rows[column][1] + rows[row][2] * rows[column][2];
                var target = row == column ? 1.0 : 0.0;
                error = Math.Max(error, Math.Abs(dot - target));
            }
        }

        var determinant =
            rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1]) -
            rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0]) +
            rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]);
        if (error <= 1e-3)
        {
            orthonormalCount++;
        }

        if (determinant > 0)
        {
            positiveDeterminantCount++;
        }

        maxOrthogonalityError = Math.Max(maxOrthogonalityError, error);
        maxDeterminantError = Math.Max(maxDeterminantError, Math.Abs(determinant - 1.0));
    }

    var entries = objects.Where(item => item.Type == 1).ToArray();
    EntryPointSummary? entryPoints = null;
    if (entries.Length > 0)
    {
        var entryNos = entries.Select(item => item.EntryNo).ToArray();
        var uniqueEntryNos = entryNos.Distinct().OrderBy(value => value).ToArray();
        var duplicateEntryNos = entryNos.GroupBy(value => value).Where(group => group.Count() > 1).Select(group => group.Key).OrderBy(value => value).ToArray();
        var min = uniqueEntryNos[0];
        var max = uniqueEntryNos[^1];
        var missingEntryNos = Enumerable.Range((int)min, (int)(max - min + 1))
            .Where(value => !uniqueEntryNos.Contains((uint)value))
            .Select(value => (uint)value)
            .ToArray();
        entryPoints = new EntryPointSummary(
            Count: entries.Length,
            EntryNoMin: min,
            EntryNoMax: max,
            UniqueEntryNoCount: uniqueEntryNos.Length,
            DuplicateEntryNos: duplicateEntryNos,
            MissingEntryNos: missingEntryNos);
    }

    var missionObjects = new MissionObjectSummary(
        Total: objects.Count,
        CountsByType: countsByType,
        UniqueNameCount: objects.Select(item => item.Name).Distinct(StringComparer.Ordinal).Count(),
        EmptyNameCount: objects.Count(item => item.NameBytes.Length == 0),
        PositionBounds: positionBounds,
        Rotation: new RotationSummary(orthonormalCount, positiveDeterminantCount, maxOrthogonalityError, maxDeterminantError),
        Scale: new ScaleSummary(objects.Count(item => !(item.Scale[0] == 1f && item.Scale[1] == 1f && item.Scale[2] == 1f))),
        EntryPoints: entryPoints,
        GarbageValues: objects.Select(item => item.Garbage).Distinct().OrderBy(value => value).ToArray());

    AiMeshSummary? aiMesh = null;
    if (file.AiMesh is not null)
    {
        var mesh = file.AiMesh;
        var faceVertexCounts = mesh.Faces
            .GroupBy(face => face.VertexIndices.Length)
            .OrderBy(group => group.Key)
            .ToDictionary(group => group.Key.ToString(CultureInfo.InvariantCulture), group => group.Count());
        var referencedVertexIndices = mesh.Faces.SelectMany(face => face.VertexIndices).ToArray();
        var edgeVertices = mesh.Edges.SelectMany(edge => new[] { edge.Fields[1], edge.Fields[2] }).ToArray();
        aiMesh = new AiMeshSummary(
            DeclaredSectionSize: mesh.DeclaredSectionSize,
            ComputedSectionSize: file.Layout.AiMeshSize is null ? null : file.Layout.AiMeshSize.Value - 4,
            Vertices: mesh.Vertices.Count,
            Edges: mesh.Edges.Count,
            Faces: mesh.Faces.Count,
            FaceVertexCounts: faceVertexCounts,
            FaceVertexIndexRange: referencedVertexIndices.Length == 0 ? null : new IntRangeSummary(referencedVertexIndices.Min(), referencedVertexIndices.Max()),
            EdgeVertexIndexRange: edgeVertices.Length == 0 ? null : new IntRangeSummary(edgeVertices.Min(), edgeVertices.Max()),
            EdgeField0Values: mesh.Edges.Select(edge => edge.Fields[0]).Distinct().OrderBy(value => value).ToArray(),
            EdgeField3Values: mesh.Edges.Select(edge => edge.Fields[3]).Distinct().OrderBy(value => value).ToArray(),
            EdgeField4Values: mesh.Edges.Select(edge => edge.Fields[4]).Distinct().OrderBy(value => value).ToArray(),
            FaceHasMoreValues: mesh.Faces.Select(face => face.HasMore).Distinct().OrderBy(value => value).ToArray(),
            FaceAiMeshIdValues: mesh.Faces.Select(face => face.AiMeshId).Distinct().OrderBy(value => value).ToArray());
    }

    TerrainSummary? terrain = null;
    if (file.Terrain is not null)
    {
        var section = file.Terrain;
        var layers = new List<GroundLayerSummary>(section.Layers.Count);
        foreach (var layer in section.Layers)
        {
            ulong zeroRunCells = 0;
            ulong elementCount = 0;
            var distinctValues = new HashSet<uint>();
            double? minValue = null;
            double? maxValue = null;
            foreach (var block in layer.Blocks)
            {
                zeroRunCells += block.ZeroRunLength;
                if (!block.HasElements)
                {
                    continue;
                }

                elementCount += block.ElementCount;
                var kind = layer.ElementKind;
                var elementSize = GroundLayer.ElementSize(layer.NameBytes);
                for (var offset = 0; offset + elementSize <= block.ElementBytes.Length; offset += elementSize)
                {
                    uint raw;
                    double value;
                    switch (kind)
                    {
                        case GroundElementKind.Float32:
                            raw = BinaryPrimitives.ReadUInt32LittleEndian(block.ElementBytes.AsSpan(offset, 4));
                            value = BitConverter.Int32BitsToSingle((int)raw);
                            break;
                        case GroundElementKind.UInt32:
                            raw = BinaryPrimitives.ReadUInt32LittleEndian(block.ElementBytes.AsSpan(offset, 4));
                            value = raw;
                            break;
                        default:
                            raw = block.ElementBytes[offset];
                            value = raw;
                            break;
                    }

                    distinctValues.Add(raw);
                    if (!double.IsNaN(value))
                    {
                        minValue = minValue is null ? value : Math.Min(minValue.Value, value);
                        maxValue = maxValue is null ? value : Math.Max(maxValue.Value, value);
                    }
                }
            }

            layers.Add(new GroundLayerSummary(
                Index: layer.Index,
                Name: layer.Name,
                Enabled: layer.Enabled != 0,
                ElementKind: layer.ElementKind.ToString().ToLowerInvariant(),
                BlockCount: layer.Blocks.Count,
                CellsCovered: zeroRunCells + elementCount,
                ZeroRunCells: zeroRunCells,
                ElementCount: elementCount,
                ValueMin: minValue,
                ValueMax: maxValue,
                DistinctValueCount: distinctValues.Count));
        }

        terrain = new TerrainSummary(
            DeclaredSectionSize: section.DeclaredSectionSize,
            ComputedSectionSize: file.Layout.TerrainSize is null ? null : file.Layout.TerrainSize.Value - 8,
            DeclaredLayerCount: section.DeclaredLayerCount,
            LayerCount: section.Layers.Count,
            Width: section.Width,
            Height: section.Height,
            Layers: layers);
    }

    string[] unknownPreservation =
    [
        "missionObject.garbage: uint32 per object preserved verbatim",
        "aiMesh.edge: all five int32 fields preserved verbatim",
        "aiMesh.face: hasMore and optional aiMeshId preserved verbatim",
        "terrain.layer: signed index and raw name bytes preserved verbatim",
        "terrain.rle: original zero-run splits, element counts, and raw element bytes preserved verbatim; serializer never recompresses",
        "string fields: raw length-prefixed bytes preserved verbatim; UTF-8 is used for display only",
    ];

    return new ScoEvidence(
        SchemaVersion: 1,
        Format: "warband-sco",
        Generator: "tools/sco/sco_probe.cs",
        Source: new SourceInfo(sourceFileName, inputSize, inputSha256),
        RoundTrip: new RoundTripInfo(byteIdentical, outputSize, outputSha256),
        Header: new HeaderInfo($"0x{file.Magic:x8}", file.Version, file.MissionObjects.Count),
        Layout: file.Layout,
        MissionObjects: missionObjects,
        AiMesh: aiMesh,
        Terrain: terrain,
        UnknownPreservation: unknownPreservation);
}

public sealed record ScoEvidence(
    int SchemaVersion,
    string Format,
    string Generator,
    SourceInfo Source,
    RoundTripInfo RoundTrip,
    HeaderInfo Header,
    ScoLayout Layout,
    MissionObjectSummary MissionObjects,
    AiMeshSummary? AiMesh,
    TerrainSummary? Terrain,
    IReadOnlyList<string> UnknownPreservation);

public sealed record SourceInfo(string FileName, long SizeBytes, string Sha256);
public sealed record RoundTripInfo(bool ByteIdentical, long OutputSizeBytes, string OutputSha256);
public sealed record HeaderInfo(string MagicHex, uint Version, int MissionObjectCount);
public sealed record BoundsSummary(double[] Min, double[] Max);
public sealed record IntRangeSummary(long Min, long Max);
public sealed record RotationSummary(int OrthonormalCount, int PositiveDeterminantCount, double MaxOrthogonalityError, double MaxDeterminantError);
public sealed record ScaleSummary(int NonUnitCount);
public sealed record EntryPointSummary(int Count, uint EntryNoMin, uint EntryNoMax, int UniqueEntryNoCount, uint[] DuplicateEntryNos, uint[] MissingEntryNos);
public sealed record MissionObjectSummary(
    int Total,
    SortedDictionary<string, int> CountsByType,
    int UniqueNameCount,
    int EmptyNameCount,
    BoundsSummary? PositionBounds,
    RotationSummary Rotation,
    ScaleSummary Scale,
    EntryPointSummary? EntryPoints,
    uint[] GarbageValues);
public sealed record AiMeshSummary(
    uint DeclaredSectionSize,
    long? ComputedSectionSize,
    int Vertices,
    int Edges,
    int Faces,
    Dictionary<string, int> FaceVertexCounts,
    IntRangeSummary? FaceVertexIndexRange,
    IntRangeSummary? EdgeVertexIndexRange,
    int[] EdgeField0Values,
    int[] EdgeField3Values,
    int[] EdgeField4Values,
    uint[] FaceHasMoreValues,
    uint[] FaceAiMeshIdValues);
public sealed record GroundLayerSummary(
    int Index,
    string Name,
    bool Enabled,
    string ElementKind,
    int BlockCount,
    ulong CellsCovered,
    ulong ZeroRunCells,
    ulong ElementCount,
    double? ValueMin,
    double? ValueMax,
    int DistinctValueCount);
public sealed record TerrainSummary(
    uint DeclaredSectionSize,
    long? ComputedSectionSize,
    uint DeclaredLayerCount,
    int LayerCount,
    uint Width,
    uint Height,
    List<GroundLayerSummary> Layers);
