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
        if (name == "read")
        {
            var scene = project.Read();
            return new
            {
                session_id = owner, scene.Revision, scene.ContentHash, scene.ScoVersion,
                scene.Terrain, scene.AiMesh, scene.Validation,
                objects = scene.Objects.Select(o => new { o.Id, kind = o.Kind.ToString(), o.Position })
            };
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
