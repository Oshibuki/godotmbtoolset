using System.Collections.Immutable;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace GodotMBToolset.MapCore;

public sealed record Checkpoint(
    Guid Id, Guid Owner, long Revision, string ContentHash, ImmutableArray<PropMove> Moves,
    ImmutableArray<TerrainBrushEdit>? TerrainEdits = null,
    ImmutableArray<NavMeshEdit>? NavMeshEdits = null,
    ImmutableArray<OrientEdit>? OrientEdits = null,
    ImmutableArray<FieldEdit>? FieldEdits = null,
    ImmutableArray<ReindexEdit>? ReindexEdits = null);

internal sealed record Journal(
    string ProjectHash, ImmutableArray<JournalEntry> Entries, ImmutableArray<Checkpoint> Savepoints);

internal sealed class ProjectStore
{
    private const int Version = 1;
    private sealed record Metadata(int SchemaVersion, string SourceHash, Guid[] ObjectIds);
    private static readonly JsonSerializerOptions Json = new()
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    private readonly string directory;
    private readonly string projectHash;
    internal SceneModel Model { get; }

    internal ProjectStore(string directory)
    {
        this.directory = Path.GetFullPath(directory);
        var metadata = File.ReadAllBytes(Path.Combine(this.directory, "project.json"));
        projectHash = Digest(metadata);
        var project = JsonSerializer.Deserialize<Metadata>(metadata, Json);
        var source = File.ReadAllBytes(Path.Combine(this.directory, "source.sco"));
        if (project?.SchemaVersion != Version || project.ObjectIds is null || project.SourceHash != Digest(source))
            throw new InvalidDataException("Invalid project version, identity map or source checksum.");
        Model = new SceneModel(source, project.ObjectIds);
    }

    internal static void Create(string directory, string sourcePath)
    {
        var source = File.ReadAllBytes(sourcePath);
        var count = ScoFormat.Parse(source).MissionObjects.Count;
        var ids = Enumerable.Range(0, count).Select(_ => Guid.NewGuid()).ToArray();
        _ = new SceneModel(source, ids);
        var metadata = JsonSerializer.SerializeToUtf8Bytes(new Metadata(Version, Digest(source), ids), Json);
        var journal = new Journal(Digest(metadata), [], []);

        var destination = Path.TrimEndingDirectorySeparator(Path.GetFullPath(directory));
        var staging = destination + ".import-" + Guid.NewGuid().ToString("N");
        if (OperatingSystem.IsWindows())
            Directory.CreateDirectory(staging);
        else
            Directory.CreateDirectory(staging, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
        var copy = Path.Combine(staging, "source.sco");
        try
        {
            WriteNew(copy, source);
            File.SetAttributes(copy, FileAttributes.ReadOnly);
            WriteNew(Path.Combine(staging, "project.json"), metadata);
            WriteNew(Path.Combine(staging, "journal.json"), JsonSerializer.SerializeToUtf8Bytes(journal, Json));
            Directory.Move(staging, destination);
        }
        catch
        {
            if (File.Exists(copy))
                File.SetAttributes(copy, FileAttributes.Normal);
            Directory.Delete(staging, true);
            throw;
        }
    }

    internal Journal Read()
    {
        using var file = new FileStream(Path.Combine(directory, "journal.json"), FileMode.Open,
            FileAccess.Read, FileShare.Read | FileShare.Delete);
        var journal = JsonSerializer.Deserialize<Journal>(file, Json);
        if (journal?.ProjectHash != projectHash || journal.Entries.IsDefault || journal.Savepoints.IsDefault
            || journal.Savepoints.Any(p => p is null || p.Id == Guid.Empty || p.Owner == Guid.Empty
                || p.Moves.IsDefault || p.Revision != journal.Entries.Length))
            throw new InvalidDataException("Journal does not match the project.");
        return journal;
    }

    internal FileStream LockWriter() => new(Path.Combine(directory, ".writer"),
        FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);

    internal void Publish(Journal next)
    {
        // Only the writer holds this name. A crash can leave an unpublished file here.
        var temp = Path.Combine(directory, "journal.next");
        File.Delete(temp);
        WriteNew(temp, JsonSerializer.SerializeToUtf8Bytes(next, Json));
        File.Move(temp, Path.Combine(directory, "journal.json"), overwrite: true);
    }

    private static void WriteNew(string path, byte[] bytes)
    {
        using var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        file.Write(bytes);
        file.Flush(flushToDisk: true);
    }

    private static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes));
}
