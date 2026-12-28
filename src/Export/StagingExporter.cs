using System.Security.Cryptography;
using System.Text.Json;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Export;

public sealed record ExportReport(
    int SchemaVersion, Guid RunId, string ProjectSha256, string SourceSha256,
    long Revision, string ContentHash, string Artifact, string StagedSha256,
    uint ScoVersion, int ObjectCount, TerrainSummary? Terrain, AiMeshSummary? AiMesh,
    SceneValidation Validation, Dictionary<string, string> Gates);

public sealed class StagedParseException(Exception cause)
    : InvalidOperationException("The staged SCO could not be reparsed.", cause);

public sealed class StagingExporter
{
    // Only the recorded Native golden sample has an established identity in this slice.
    private const string NativeSource = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f";
    private const string Manifest = "validation.json";
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
    private readonly string directory;
    private readonly string sourceHash;
    private readonly string projectHash;
    private string Artifact => sourceHash == NativeSource ? "scn_multi_scene_1.sco" : "scene.sco";

    public StagingExporter(string projectDirectory)
    {
        directory = Path.GetFullPath(projectDirectory);
        projectHash = FileHash(Path.Combine(directory, "project.json"));
        sourceHash = FileHash(Path.Combine(directory, "source.sco"));
    }

    public ExportReport Publish(long expectedRevision)
    {
        var intended = Prepare(expectedRevision);
        var id = Guid.NewGuid();
        var pending = Path.Combine(directory, $".pending-{id:D}");
        if (Path.Exists(pending)) throw new IOException();
        if (OperatingSystem.IsWindows())
            Directory.CreateDirectory(pending);
        else
            Directory.CreateDirectory(pending, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);

        try
        {
            WriteNew(Path.Combine(pending, Artifact), intended.Bytes);
            var report = Inspect(pending, id, intended);
            WriteNew(Path.Combine(pending, Manifest), JsonSerializer.SerializeToUtf8Bytes(report, Json));
            CheckCurrent(intended);
            CheckRun(pending, report);
            Directory.Move(pending, RunDirectory(id));
            return report;
        }
        catch
        {
            Directory.Delete(pending, recursive: true);
            throw;
        }
    }

    public ExportReport Verify(long expectedRevision, Guid runId)
    {
        var intended = Prepare(expectedRevision);
        var run = RunDirectory(runId);
        var report = Inspect(run, runId, intended);
        CheckCurrent(intended);
        CheckRun(run, report);
        return report;
    }

    private sealed record IntendedExport(MapProject Project, SceneSnapshot Scene, byte[] Bytes);

    private IntendedExport Prepare(long revision)
    {
        // Reopen to check the source, project identity and durable journal independently of the session.
        var project = MapProject.Open(directory);
        if (!project.Validate(revision).CanExport) throw new ExportBlockedException();
        var scene = project.Read();
        if (scene.Revision != revision) throw new StaleRevisionException(revision, scene.Revision);
        return new(project, scene, project.Serialize(revision));
    }

    private void CheckCurrent(IntendedExport intended)
    {
        var current = intended.Project.Read();
        if (current.Revision != intended.Scene.Revision)
            throw new StaleRevisionException(intended.Scene.Revision, current.Revision);
        if (current.ContentHash != intended.Scene.ContentHash ||
            projectHash != FileHash(Path.Combine(directory, "project.json")) ||
            sourceHash != FileHash(Path.Combine(directory, "source.sco")))
            throw new InvalidDataException("Project changed during export.");
    }

    private ExportReport Inspect(string run, Guid id, IntendedExport intended)
    {
        RejectLink(run);
        var path = Path.Combine(run, Artifact);
        RejectLink(path);
        if (new FileInfo(path).Length > intended.Bytes.Length)
            throw new InvalidDataException("Staged file exceeds the expected scene size.");
        var disk = File.ReadAllBytes(path);
        ScoFile parsed;
        try { parsed = ScoFormat.Parse(disk); }
        catch (Exception ex) when (ex is InvalidDataException or EndOfStreamException or OverflowException)
        {
            throw new StagedParseException(ex);
        }
        var scene = intended.Scene;
        var terrain = parsed.Terrain is { } t ? new TerrainSummary(t.Width, t.Height, t.Layers.Count) : null;
        var mesh = parsed.AiMesh is { } a ? new AiMeshSummary(a.Vertices.Count, a.Edges.Count, a.Faces.Count) : null;
        if (parsed.Version != scene.ScoVersion || parsed.MissionObjects.Count != scene.Objects.Length ||
            terrain != scene.Terrain || mesh != scene.AiMesh)
            throw new InvalidDataException("Staged structure does not match the scene.");

        for (var i = 0; i < scene.Objects.Length; i++)
        {
            var obj = scene.Objects[i];
            var record = parsed.MissionObjects[i];
            if (record.Type != (uint)obj.Kind || record.Id != obj.NativeId ||
                record.Position[0] != (float)obj.Position.X || record.Position[1] != (float)obj.Position.Y ||
                record.Position[2] != (float)obj.Position.Z)
                throw new InvalidDataException("Staged object does not match the scene.");
        }

        var hash = Digest(disk);
        if (hash != Digest(intended.Bytes) || !ScoFormat.Serialize(parsed).AsSpan().SequenceEqual(disk))
            throw new InvalidDataException("Staged bytes failed verification.");

        return new(1, id, projectHash, sourceHash, scene.Revision, scene.ContentHash, Artifact,
            hash, parsed.Version, parsed.MissionObjects.Count, terrain, mesh, scene.Validation,
            new()
            {
                ["G1"] = sourceHash == NativeSource ? "PASS" : "NOT VERIFIED",
                ["G2"] = "NOT VERIFIED", ["G3"] = "NOT VERIFIED",
                ["G4"] = "NOT VERIFIED", ["G5"] = "NOT VERIFIED"
            });
    }

    private static void CheckRun(string run, ExportReport report)
    {
        RejectLink(run);
        var path = Path.Combine(run, Manifest);
        var artifact = Path.Combine(run, report.Artifact);
        RejectLink(path);
        RejectLink(artifact);
        var manifest = JsonSerializer.SerializeToUtf8Bytes(report, Json);
        if (Directory.EnumerateFileSystemEntries(run).Take(3).Count() != 2 ||
            new FileInfo(path).Length != manifest.Length ||
            !File.ReadAllBytes(path).AsSpan().SequenceEqual(manifest) ||
            FileHash(artifact) != report.StagedSha256)
            throw new InvalidDataException("Manifest does not match the staged scene.");
    }

    private static void RejectLink(string path)
    {
        if (File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            throw new InvalidDataException("Linked staging entries are not supported.");
    }

    private string RunDirectory(Guid id) => Path.Combine(directory, $"staging-{id:D}");
    private static string FileHash(string path)
    {
        using var file = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(file)).ToLowerInvariant();
    }

    private static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();

    private static void WriteNew(string path, byte[] bytes)
    {
        using var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        stream.Write(bytes);
        stream.Flush(flushToDisk: true);
    }
}
