using System.Buffers.Binary;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

var options = new JsonSerializerOptions
{
    WriteIndented = true,
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    NumberHandling = JsonNumberHandling.AllowNamedFloatingPointLiterals,
};

var inputDirectory = GetOption(args, "--input-dir");
var outputDirectory = GetOption(args, "--output-dir");
var summaryPath = GetOption(args, "--summary");
if (inputDirectory is null || outputDirectory is null || summaryPath is null)
{
    Console.Error.WriteLine("usage: ScoBatchProbe --input-dir <SceneObj-dir> --output-dir <roundtrip-dir> --summary <batch.json>");
    return 2;
}

if (!Directory.Exists(inputDirectory))
{
    Console.Error.WriteLine($"SCO batch input directory not found: {inputDirectory}");
    return 2;
}

var scenePattern = new Regex(@"^scn_multi_scene_(\d+)\.sco$", RegexOptions.CultureInvariant);
var scenes = Directory.EnumerateFiles(inputDirectory, "scn_multi_scene_*.sco")
    .Select(path => (Path: path, Match: scenePattern.Match(Path.GetFileName(path))))
    .Where(item => item.Match.Success)
    .OrderBy(item => int.Parse(item.Match.Groups[1].Value, CultureInfo.InvariantCulture))
    .ThenBy(item => item.Path, StringComparer.Ordinal)
    .Select(item => item.Path)
    .ToArray();
if (scenes.Length == 0)
{
    Console.Error.WriteLine($"SCO batch found no scn_multi_scene_*.sco files in {inputDirectory}");
    return 2;
}

Directory.CreateDirectory(outputDirectory);
var entries = new List<BatchSceneEvidence>(scenes.Length);
foreach (var path in scenes)
{
    entries.Add(RunScene(path, outputDirectory));
}

var passed = entries.Count(entry => entry.Passed);
var failed = entries.Count - passed;
var evidence = new BatchEvidence(
    SchemaVersion: 1,
    Format: "warband-sco-batch",
    Generator: "tools/sco/sco_batch_probe.cs",
    Selection: new BatchSelection("scn_multi_scene_*.sco", entries.Count),
    Summary: new BatchTotals(entries.Count, passed, failed, entries.Count(entry => entry.ByteIdentical)),
    Scenes: entries);

var summaryDirectory = Path.GetDirectoryName(Path.GetFullPath(summaryPath));
if (!string.IsNullOrEmpty(summaryDirectory))
{
    Directory.CreateDirectory(summaryDirectory);
}

File.WriteAllText(summaryPath, JsonSerializer.Serialize(evidence, options) + Environment.NewLine);
Console.WriteLine($"SCO batch scenes {entries.Count} passed {passed} failed {failed}");
Console.WriteLine($"SCO batch summary {summaryPath}");
return failed == 0 ? 0 : 1;

static BatchSceneEvidence RunScene(string path, string outputDirectory)
{
    var fileName = Path.GetFileName(path);
    var inputBytes = File.ReadAllBytes(path);
    var inputSha256 = Sha256(inputBytes);
    uint? rawVersion = inputBytes.Length >= 12 ? BinaryPrimitives.ReadUInt32LittleEndian(inputBytes.AsSpan(4, 4)) : null;
    uint? rawObjectCount = inputBytes.Length >= 12 ? BinaryPrimitives.ReadUInt32LittleEndian(inputBytes.AsSpan(8, 4)) : null;

    ScoFile? file = null;
    byte[]? outputBytes = null;
    string? error = null;
    try
    {
        file = ScoFormat.Parse(inputBytes);
        outputBytes = ScoFormat.Serialize(file);
    }
    catch (Exception ex) when (ex is InvalidDataException or EndOfStreamException or OverflowException)
    {
        error = ex.Message;
    }

    long? outputSize = null;
    string? outputSha256 = null;
    var byteIdentical = false;
    if (outputBytes is not null)
    {
        outputSize = outputBytes.LongLength;
        outputSha256 = Sha256(outputBytes);
        byteIdentical = inputBytes.AsSpan().SequenceEqual(outputBytes);
        File.WriteAllBytes(Path.Combine(outputDirectory, fileName), outputBytes);
    }

    string[] sections = file is null
        ? []
        : BuildSections(file);
    var missionObjects = file is null ? null : SummarizeMissionObjects(file);
    var aiMesh = file?.AiMesh is null ? null : SummarizeAiMesh(file.AiMesh);
    var terrain = file?.Terrain is null ? null : SummarizeTerrain(file.Terrain);
    var passed = error is null && byteIdentical;

    return new BatchSceneEvidence(
        FileName: fileName,
        SizeBytes: inputBytes.LongLength,
        Sha256: inputSha256,
        Version: file?.Version ?? rawVersion,
        MissionObjectCount: file is null ? rawObjectCount : (uint)file.MissionObjects.Count,
        Sections: sections,
        Layout: file?.Layout,
        ByteIdentical: byteIdentical,
        OutputSizeBytes: outputSize,
        OutputSha256: outputSha256,
        Passed: passed,
        Error: error,
        MissionObjects: missionObjects,
        AiMesh: aiMesh,
        Terrain: terrain);
}

static string[] BuildSections(ScoFile file)
{
    var sections = new List<string> { "header", "missionObjects" };
    if (file.AiMesh is not null)
    {
        sections.Add("aiMesh");
    }

    if (file.Terrain is not null)
    {
        sections.Add("terrain");
    }

    return sections.ToArray();
}

static BatchMissionObjects SummarizeMissionObjects(ScoFile file)
{
    var objects = file.MissionObjects;
    var countsByType = new SortedDictionary<string, int>(StringComparer.Ordinal);
    foreach (var group in objects.GroupBy(item => MissionObject.TypeName(item.Type)))
    {
        countsByType[group.Key] = group.Count();
    }

    return new BatchMissionObjects(
        Total: objects.Count,
        CountsByType: countsByType,
        UniqueNameCount: objects.Select(item => item.Name).Distinct(StringComparer.Ordinal).Count(),
        EmptyNameCount: objects.Count(item => item.NameBytes.Length == 0),
        EntryPointCount: objects.Count(item => item.Type == 1),
        NonUnitScaleCount: objects.Count(item => !(item.Scale[0] == 1f && item.Scale[1] == 1f && item.Scale[2] == 1f)),
        GarbageValues: objects.Select(item => item.Garbage).Distinct().OrderBy(value => value).ToArray());
}

static BatchAiMesh SummarizeAiMesh(AiMeshSection mesh)
{
    var faceVertexCounts = mesh.Faces
        .GroupBy(face => face.VertexIndices.Length)
        .OrderBy(group => group.Key)
        .ToDictionary(group => group.Key.ToString(CultureInfo.InvariantCulture), group => group.Count());
    return new BatchAiMesh(
        DeclaredSectionSize: mesh.DeclaredSectionSize,
        Vertices: mesh.Vertices.Count,
        Edges: mesh.Edges.Count,
        Faces: mesh.Faces.Count,
        FaceVertexCounts: faceVertexCounts,
        EdgeField0Values: mesh.Edges.Select(edge => edge.Fields[0]).Distinct().OrderBy(value => value).ToArray(),
        EdgeField3Values: mesh.Edges.Select(edge => edge.Fields[3]).Distinct().OrderBy(value => value).ToArray(),
        EdgeField4Values: mesh.Edges.Select(edge => edge.Fields[4]).Distinct().OrderBy(value => value).ToArray(),
        FaceHasMoreValues: mesh.Faces.Select(face => face.HasMore).Distinct().OrderBy(value => value).ToArray(),
        FaceAiMeshIdValues: mesh.Faces.Select(face => face.AiMeshId).Distinct().OrderBy(value => value).ToArray());
}

static BatchTerrain SummarizeTerrain(TerrainSection section)
{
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

    return new BatchTerrain(
        DeclaredSectionSize: section.DeclaredSectionSize,
        DeclaredLayerCount: section.DeclaredLayerCount,
        LayerCount: section.Layers.Count,
        Width: section.Width,
        Height: section.Height,
        Layers: layers);
}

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

public sealed record BatchEvidence(
    int SchemaVersion,
    string Format,
    string Generator,
    BatchSelection Selection,
    BatchTotals Summary,
    IReadOnlyList<BatchSceneEvidence> Scenes);

public sealed record BatchSelection(string Pattern, int SceneCount);
public sealed record BatchTotals(int Total, int Passed, int Failed, int ByteIdentical);
public sealed record BatchSceneEvidence(
    string FileName,
    long SizeBytes,
    string Sha256,
    uint? Version,
    uint? MissionObjectCount,
    string[] Sections,
    ScoLayout? Layout,
    bool ByteIdentical,
    long? OutputSizeBytes,
    string? OutputSha256,
    bool Passed,
    string? Error,
    BatchMissionObjects? MissionObjects,
    BatchAiMesh? AiMesh,
    BatchTerrain? Terrain);
public sealed record BatchMissionObjects(
    int Total,
    SortedDictionary<string, int> CountsByType,
    int UniqueNameCount,
    int EmptyNameCount,
    int EntryPointCount,
    int NonUnitScaleCount,
    uint[] GarbageValues);
public sealed record BatchAiMesh(
    uint DeclaredSectionSize,
    int Vertices,
    int Edges,
    int Faces,
    Dictionary<string, int> FaceVertexCounts,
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
public sealed record BatchTerrain(
    uint DeclaredSectionSize,
    uint DeclaredLayerCount,
    int LayerCount,
    uint Width,
    uint Height,
    List<GroundLayerSummary> Layers);
