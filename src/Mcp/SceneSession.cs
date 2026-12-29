using System.Collections.Immutable;
using System.Text.Json;
using GodotMBToolset.Export;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal sealed class ToolFailure(string code) : Exception(code);

internal sealed class SceneSession(MapProject project, string directory, FileStream lease) : IDisposable
{
    private sealed record Preview(Guid Id, SceneTransaction Transaction);
    private readonly Guid owner = Guid.NewGuid();
    private readonly string? lockedPath = LeaseTarget(lease);
    private readonly StagingExporter exporter = new(directory);
    private Preview? pending;

    // Linux keeps the lock on a displaced inode. A new file at the old name can have a different owner.
    private static string? LeaseTarget(FileStream lease)
    {
        if (!OperatingSystem.IsLinux()) return null;
        var descriptor = lease.SafeFileHandle.DangerousGetHandle();
        return new FileInfo($"/proc/self/fd/{descriptor}").LinkTarget ?? throw new IOException();
    }

    public object Call(string name, JsonElement args)
    {
        switch (name)
        {
            case "read":
                return ReadSummary();
            case "read_objects":
                return ReadObjects(args);
            case "read_delta":
                return ReadDelta(args);
            case "terrain":
                return ReadTerrain(args);
        }

        var revision = args.Revision();
        if (name == "validate")
        {
            if (args.TryGetProperty("run_id", out _))
                return exporter.Verify(revision, args.Identifier("run_id"));
            var validation = project.Validate(revision);
            var scene = project.Read();
            if (scene.Revision != revision) throw new StaleRevisionException(revision, scene.Revision);
            return new { revision, scene.ContentHash, validation };
        }

        if (args.Identifier("session_id") != owner || lease.SafeFileHandle.IsClosed ||
            !File.Exists(lease.Name) || LeaseTarget(lease) != lockedPath)
            throw new ToolFailure("not_owner");

        switch (name)
        {
            case "preview":
                return PreviewMove(revision, args.Identifier("object_id"), args.Position());
            case "commit":
                var id = args.Identifier("preview_id");
                if (pending is null || pending.Id != id) throw new ToolFailure("unknown_preview");
                if (pending.Transaction.Candidate.Revision != revision)
                {
                    var current = project.Read().Revision;
                    if (current != revision) throw new StaleRevisionException(revision, current);
                    throw new ToolFailure("stale_preview");
                }
                return Close(pending.Transaction.Commit());
            case "undo":
                return Close(project.Undo(revision));
            case "export":
                return exporter.Publish(revision);
            default:
                throw RpcError.InvalidParams();
        }
    }

    private object ReadSummary()
    {
        var (scene, _) = ReadCommitted();
        return new
        {
            session_id = owner, scene.Revision, scene.ContentHash, scene.ScoVersion,
            scene.Terrain, scene.AiMesh, scene.Validation,
            object_count = scene.Objects.Length,
            kind_counts = scene.Objects.GroupBy(o => o.Kind.ToString()).ToDictionary(g => g.Key, g => g.Count())
        };
    }

    private object ReadObjects(JsonElement args)
    {
        var limit = args.Limit();
        var offset = args.Offset();
        var expected = args.ExpectedRevision();
        if (offset > 0 && expected is null) throw RpcError.InvalidParams();
        var kind = args.Kind();
        var region = args.Region();
        var ids = args.ObjectIds();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);

        IEnumerable<SceneObject> query = scene.Objects;
        if (kind is { } selectedKind) query = query.Where(o => o.Kind == selectedKind);
        if (region is { } bounds)
            query = query.Where(o =>
                o.Position.X >= bounds.Min.X && o.Position.X <= bounds.Max.X &&
                o.Position.Y >= bounds.Min.Y && o.Position.Y <= bounds.Max.Y &&
                o.Position.Z >= bounds.Min.Z && o.Position.Z <= bounds.Max.Z);
        if (ids is not null) query = query.Where(o => ids.Contains(o.Id));
        var objects = query.ToArray();
        var page = Page(objects, offset, limit);
        return new
        {
            scene.Revision, scene.ContentHash, total = objects.Length, offset, limit,
            objects = page.Items, has_more = page.HasMore, next_offset = page.NextOffset
        };
    }

    private object ReadDelta(JsonElement args)
    {
        var since = args.SinceRevision();
        var limit = args.Limit();
        var offset = args.Offset();
        var expected = args.ExpectedRevision();
        var (scene, entries) = ReadCommitted();
        CheckExpected(scene, expected);
        if (since > scene.Revision) throw new StaleRevisionException(since, scene.Revision);

        var touched = new HashSet<Guid>();
        var byRevision = entries.ToDictionary(entry => entry.Revision);
        foreach (var entry in entries)
        {
            if (entry.Revision <= since) continue;
            var source = entry.UndoOf is long target ? byRevision[target] : entry;
            foreach (var move in source.Moves) touched.Add(move.ObjectId);
        }
        var objects = scene.Objects.Where(o => touched.Contains(o.Id)).ToArray();
        var page = Page(objects, offset, limit);
        return new
        {
            since_revision = since, scene.Revision, scene.ContentHash, scene.Validation,
            total = objects.Length, offset, limit, objects = page.Items,
            deleted_object_ids = Array.Empty<Guid>(), has_more = page.HasMore, next_offset = page.NextOffset
        };
    }

    private object ReadTerrain(JsonElement args)
    {
        var limit = args.TerrainLimit();
        var offset = args.Offset();
        var expected = args.ExpectedRevision();
        if (offset > 0 && expected is null) throw RpcError.InvalidParams();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);
        var terrain = project.ReadTerrain(scene.Revision);

        var total = terrain.TotalCells;
        var start = (int)Math.Min(offset, total);
        var count = Math.Min(limit, total - start);
        var cells = terrain.Available
            ? terrain.Cells.Skip(start).Take(count).ToArray()
            : Array.Empty<TerrainCell>();
        var hasMore = start + count < total;
        long? nextOffset = hasMore ? offset + count : null;
        return new
        {
            scene.Revision, scene.ContentHash,
            terrain.Available, terrain.Status, terrain.Diagnostic,
            terrain.Width, terrain.Height, terrain.Layers, terrain.Elevation,
            total, offset, limit, cells, has_more = hasMore, next_offset = nextOffset
        };
    }

    private (SceneSnapshot Scene, ImmutableArray<JournalEntry> Entries) ReadCommitted()
    {
        for (var attempt = 0; attempt < 3; attempt++)
        {
            var scene = project.Read();
            var entries = project.ReadJournal();
            if (scene.Revision == entries.Length &&
                (entries.IsEmpty || entries[entries.Length - 1].AfterHash == scene.ContentHash))
                return (scene, entries);
        }
        throw new ToolFailure("inconsistent_read");
    }

    private static void CheckExpected(SceneSnapshot scene, long? expected)
    {
        if (expected is long revision && revision != scene.Revision)
            throw new StaleRevisionException(revision, scene.Revision);
    }

    private static (object[] Items, bool HasMore, long? NextOffset) Page(
        IReadOnlyList<SceneObject> objects, long offset, int limit)
    {
        var start = (int)Math.Min(offset, objects.Count);
        var count = Math.Min(limit, objects.Count - start);
        var items = objects.Skip(start).Take(count).Select(ObjectView).ToArray();
        var hasMore = start + count < objects.Count;
        long? nextOffset = hasMore ? offset + count : null;
        return (items, hasMore, nextOffset);
    }

    private static object ObjectView(SceneObject o) => new { o.Id, kind = o.Kind.ToString(), o.Position };

    private object PreviewMove(long revision, Guid objectId, NativePosition position)
    {
        var transaction = project.Begin(revision);
        try
        {
            var candidate = transaction.PreviewMove(objectId, position);
            pending?.Transaction.Dispose();
            pending = new(Guid.NewGuid(), transaction);
            return new
            {
                preview_id = pending.Id, candidate.Revision, candidate.ContentHash,
                candidate.Validation, object_id = objectId, position
            };
        }
        catch
        {
            transaction.Dispose();
            throw;
        }
    }

    private object Close(SceneSnapshot committed)
    {
        pending?.Transaction.Dispose();
        pending = null;
        return new { committed.Revision, committed.ContentHash, committed.Validation };
    }

    public void Dispose() => pending?.Transaction.Dispose();
}
