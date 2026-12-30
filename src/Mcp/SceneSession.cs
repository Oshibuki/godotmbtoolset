using System.Collections.Immutable;
using System.Linq;
using System.Text.Json;
using GodotMBToolset.Export;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal sealed class ToolFailure(string code) : Exception(code);

internal sealed class SceneSession(MapProject project, string directory, FileStream? lease, string? moduleRoot = null) : IDisposable
{
    private sealed record Preview(Guid Id, SceneTransaction Transaction);
    private readonly Guid owner = Guid.NewGuid();
    private readonly string? lockedPath = lease is null ? null : LeaseTarget(lease);
    private readonly string? moduleRootPath = moduleRoot;
    private readonly StagingExporter exporter = new(directory);
    private readonly ResourceCatalog resources = new(moduleRoot);
    private Preview? pending;
    private readonly QuestionInbox questions = new(directory);

    // Linux keeps the lock on a displaced inode. A new file at the old name can have a different owner.
    private static string? LeaseTarget(FileStream lease)
    {
        if (!OperatingSystem.IsLinux()) return null;
        var descriptor = lease.SafeFileHandle.DangerousGetHandle();
        return new FileInfo($"/proc/self/fd/{descriptor}").LinkTarget ?? throw new IOException();
    }

    public object Call(string name, JsonElement args)
    {
        if (name is "ask_question" or "read_questions" or "answer_question" or "cancel_question")
        {
            return questions.Call(name, args, project.Read().Revision);
        }
        if (lease is null) throw new ToolFailure("questions_only");
        if (ReadTools.Handles(name)) return ReadTools.Dispatch(name, args, project, moduleRootPath);
        switch (name)
        {
            case "read":
                return ReadSummary();
            case "read_objects":
                return ReadObjects(args);
            case "read_delta":
                return ReadDelta(args);
            case "history":
                return ReadHistory(args);
            case "savepoints":
                return ReadSavepoints(args);
            case "terrain":
                return ReadTerrain(args);
            case "resources":
                return ReadResources(args);
            case "mesh":
                return ReadMesh(args);
            case "resume":
                return Resume(args.Identifier("savepoint_id"), args.Revision());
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

        CheckOwner(args);

        switch (name)
        {
            case "preview":
                return PreviewMove(revision, args.Identifier("object_id"), args.Position());
            case "terrain_brush":
                return PreviewTerrain(revision, args.TerrainBrushRequest());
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
            case "redo":
                return Close(project.Redo(revision));
            case "savepoint":
                return Savepoint(revision, args.Identifier("object_id"), args.Position());
            case "duplicate":
                return DuplicateResult(revision, args.Identifier("object_id"), args.Position());
            case "delete":
                return Close(Delete(revision, args.Identifier("object_id")));
            case "place":
                return PlaceResult(revision, args);
            case "line":
                return LineResult(revision, args);
            case "orient":
                return Orient(revision, args.Identifier("object_id"), args.Rotation(), args.Scale());
            case "entry":
                return EditEntry(revision, args.Identifier("object_id"), args);
            case "passage":
                return EditPassage(revision, args.Identifier("object_id"), args);
            case "reindex":
                return Reindex(revision, args);
            case "export":
                return exporter.Publish(revision);
            default:
                throw RpcError.InvalidParams();
        }
    }

    private void CheckOwner(JsonElement args)
    {
        if (lease is null || args.Identifier("session_id") != owner || lease.SafeFileHandle.IsClosed ||
            !File.Exists(lease.Name) || LeaseTarget(lease) != lockedPath)
            throw new ToolFailure("not_owner");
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
        var nameQuery = args.NameQuery();
        var idPrefix = args.IdPrefix();
        var entryNo = args.OptionalUInt32("entry_no");
        var menuEntryNo = args.OptionalUInt32("menu_entry_no");
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);

        IEnumerable<SceneObject> query = scene.Objects;
        if (kind is { } selectedKind) query = query.Where(o => o.Kind == selectedKind);
        if (nameQuery is not null)
            query = query.Where(o => o.Name.Contains(nameQuery, StringComparison.OrdinalIgnoreCase));
        if (idPrefix is not null)
            query = query.Where(o => o.Id.ToString("D").StartsWith(idPrefix, StringComparison.OrdinalIgnoreCase));
        if (entryNo is { } expectedEntry) query = query.Where(o => o.EntryNo == expectedEntry);
        if (menuEntryNo is { } expectedMenu) query = query.Where(o => o.MenuEntryNo == expectedMenu);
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

    private object ReadHistory(JsonElement args)
    {
        var expected = args.ExpectedRevision();
        long? revision = null;
        if (args.TryGetProperty("revision", out var target))
        {
            if (target.ValueKind != JsonValueKind.Number || !target.TryGetInt64(out var value) || value < 0)
                throw RpcError.InvalidParams();
            revision = value;
        }
        var limit = args.Limit();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);
        var entries = project.ReadHistory(scene.Revision, revision, limit);
        return new
        {
            revision = scene.Revision, content_hash = scene.ContentHash, total = entries.Length, limit,
            entries = entries.Select(entry => new
            {
                revision = entry.Revision, before_hash = entry.BeforeHash, after_hash = entry.AfterHash,
                undo_of = entry.UndoOf,
                moves = entry.Moves.Select(move => new
                {
                    object_id = move.ObjectId, kind = move.Kind,
                    before = new { move.Before.X, move.Before.Y, move.Before.Z },
                    after = new { move.After.X, move.After.Y, move.After.Z },
                }),
            }),
        };
    }

    private object ReadSavepoints(JsonElement args)
    {
        var expected = args.ExpectedRevision();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);
        var points = project.ReadSavepoints(scene.Revision);
        return new
        {
            revision = scene.Revision, content_hash = scene.ContentHash, total = points.Length,
            savepoints = points.Select(p => new
            {
                savepoint_id = p.Id, revision = p.Revision, content_hash = p.ContentHash,
                move_count = p.Moves.Length,
            }),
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


    private object ReadResources(JsonElement args)
    {
        var ids = args.ObjectIds() ?? throw RpcError.InvalidParams();
        var expected = args.ExpectedRevision();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);
        var module = resources.LoadModule();
        var items = new List<object>();
        foreach (var obj in scene.Objects)
        {
            if (!ids.Contains(obj.Id)) continue;
            var (status, group, submeshCount, diagnostic) = resources.Resolve(obj);
            items.Add(new
            {
                id = obj.Id, kind = obj.Kind.ToString(), name = obj.Name,
                entry_no = obj.EntryNo, menu_entry_no = obj.MenuEntryNo,
                rotation = obj.Rotation, scale = obj.Scale, status, mesh_group = group,
                submesh_count = submeshCount,
                diagnostic_code = diagnostic?.Code, diagnostic = diagnostic?.Message,
            });
        }
        return new
        {
            scene.Revision, scene.ContentHash,
            module_status = module is null ? "available" : "unavailable",
            module_diagnostic_code = module?.Code, module_diagnostic = module?.Message,
            module_files_scanned = resources.ScannedFiles, module_files_skipped = resources.SkippedFiles,
            mesh_group_count = resources.MeshGroupCount, material_count = resources.MaterialCount,
            objects = items,
        };
    }

    private object ReadMesh(JsonElement args)
    {
        var group = args.Group();
        var expected = args.ExpectedRevision();
        var (scene, _) = ReadCommitted();
        CheckExpected(scene, expected);
        var (model, problem) = resources.LoadGroup(group);
        if (model is null) throw new ToolFailure(problem?.Code ?? "resource_unavailable");
        return new
        {
            scene.Revision, scene.ContentHash,
            group = model.Group, status = "available", mesh_count = model.MeshCount,
            meshes = model.Submeshes.Select(mesh => new
            {
                name = mesh.Name, material = mesh.Material,
                brf_file = mesh.BrfFile, brf_sha256 = mesh.BrfSha256,
                texture = mesh.Texture is null ? null : new
                {
                    status = mesh.Texture.Status, name = mesh.Texture.Name,
                    path = mesh.Texture.Path, relative_path = mesh.Texture.RelativePath,
                },
                vertex_count = mesh.VertexCount, triangle_count = mesh.TriangleCount,
                position_count = mesh.Positions.Length / 3,
                positions = mesh.Positions, vertex_position_indices = mesh.PositionIndices,
                normals = mesh.Normals, uvs = mesh.Uvs, colors = mesh.Colors,
                triangles = mesh.Triangles,
                diagnostic = mesh.Diagnostic is null ? null : new
                {
                    code = mesh.Diagnostic.Code, message = mesh.Diagnostic.Message,
                },
            }),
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

    private static object ObjectView(SceneObject o) => new
    {
        o.Id,
        kind = o.Kind.ToString(),
        o.NativeId,
        o.Name,
        o.EntryNo,
        o.MenuEntryNo,
        o.Position,
        rotation = o.Rotation.ToArray(),
        scale = o.Scale.ToArray(),
    };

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

    private object PreviewTerrain(long revision, TerrainBrushRequest request)
    {
        var transaction = project.Begin(revision);
        try
        {
            var candidate = transaction.PreviewTerrain(request);
            pending?.Transaction.Dispose();
            pending = new(Guid.NewGuid(), transaction);
            return new
            {
                preview_id = pending.Id, candidate.Revision, candidate.ContentHash,
                candidate.Validation, layer_index = request.LayerIndex,
                cell_count = request.Cells.Length
            };
        }
        catch
        {
            transaction.Dispose();
            throw;
        }
    }

    private object Resume(Guid savepoint, long revision)
    {
        var transaction = project.Resume(savepoint, revision);
        try
        {
            var candidate = transaction.Candidate;
            return new
            {
                savepoint_id = savepoint, revision = candidate.Revision,
                content_hash = candidate.ContentHash, validation = candidate.Validation,
                object_count = candidate.Objects.Length,
            };
        }
        finally { transaction.Dispose(); }
    }

    private object Savepoint(long revision, Guid objectId, NativePosition position)
    {
        var scene = project.Read(revision);
        var match = scene.Objects.FirstOrDefault(o => o.Id == objectId)
            ?? throw new ToolFailure("unknown_object");
        if (match.Kind != ObjectKind.Prop) throw new ToolFailure("invalid_operation");
        var id = project.Savepoint(revision, new PropMove(objectId, position));
        var candidate = project.Read(revision);
        return new
        {
            savepoint_id = id, revision = candidate.Revision,
            content_hash = candidate.ContentHash, validation = candidate.Validation,
            object_count = candidate.Objects.Length,
        };
    }

    private object DuplicateResult(long revision, Guid objectId, NativePosition offset)
    {
        var scene = project.Read(revision);
        var source = scene.Objects.FirstOrDefault(o => o.Id == objectId)
            ?? throw new ToolFailure("unknown_object");
        if (source.Kind != ObjectKind.Prop) throw new ToolFailure("invalid_operation");
        var newId = Guid.NewGuid();
        var nativeId = unchecked((uint)newId.GetHashCode());
        var add = new ObjectAdd(newId, ObjectKind.Prop, nativeId, source.Name + "_copy",
            source.EntryNo, source.MenuEntryNo,
            new NativePosition(source.Position.X + offset.X, source.Position.Y + offset.Y, source.Position.Z + offset.Z),
            source.Rotation.ToArray(), source.Scale.ToArray());
        var result = project.DuplicateObject(revision, objectId, add);
        return new
        {
            revision = result.Revision, content_hash = result.ContentHash,
            object_id = newId, object_count = result.Objects.Length,
            validation = result.Validation,
        };
    }

    private SceneSnapshot Delete(long revision, Guid objectId)
    {
        return project.DeleteObject(revision, objectId);
    }

    private object PlaceResult(long revision, JsonElement args)
    {
        var scene = project.Read(revision);
        var resourceName = args.ResourceName();
        var position = args.Coordinate("position");
        var anchor = args.Anchor() ?? PlacementAnchor.Ground;
        var kind = args.TryGetProperty("kind", out var k) && k.ValueKind == JsonValueKind.String && k.GetString() is string ks
            ? Enum.Parse<ObjectKind>(ks, ignoreCase: true)
            : ObjectKind.Prop;
        var entryNo = args.TryGetProperty("entry_no", out var e) && e.ValueKind == JsonValueKind.Number && e.TryGetUInt32(out var ev) ? ev : (uint)0;
        var menuEntryNo = args.TryGetProperty("menu_entry_no", out var m) && m.ValueKind == JsonValueKind.Number && m.TryGetUInt32(out var mv) ? mv : (uint)0;

        var resolved = PlacementResolver.Resolve(scene, project.GeometryAt(scene),
            new PlacementRequest(position.X, position.Y, anchor, position.Z));
        if (!resolved.Success) throw new ToolFailure("placement_failed");

        var newId = Guid.NewGuid();
        var nativeId = unchecked((uint)newId.GetHashCode());
        var add = new ObjectAdd(newId, kind, nativeId, resourceName, entryNo, menuEntryNo,
            resolved.Position, [1,0,0,0,1,0,0,0,1], [1,1,1]);
        var result = project.AddObject(revision, add);
        return new
        {
            revision = result.Revision, content_hash = result.ContentHash,
            object_id = newId, position = resolved.Position,
            placement_source = resolved.Source, validation = result.Validation,
        };
    }

    private object LineResult(long revision, JsonElement args)
    {
        var scene = project.Read(revision);
        var resourceName = args.ResourceName();
        var start = args.Coordinate("start");
        var end = args.Coordinate("end");
        var count = args.Count();
        var anchor = args.Anchor() ?? PlacementAnchor.Ground;
        var kind = args.TryGetProperty("kind", out var k) && k.ValueKind == JsonValueKind.String && k.GetString() is string ks
            ? Enum.Parse<ObjectKind>(ks, ignoreCase: true)
            : ObjectKind.Prop;

        var adds = new List<ObjectAdd>();
        for (var i = 0; i < count; i++)
        {
            var t = (double)i / Math.Max(1, count - 1);
            var x = start.X + (end.X - start.X) * t;
            var y = start.Y + (end.Y - start.Y) * t;
            var z = start.Z + (end.Z - start.Z) * t;
            var resolved = PlacementResolver.Resolve(scene, project.GeometryAt(scene),
                new PlacementRequest(x, y, anchor, z));
            if (!resolved.Success) throw new ToolFailure("placement_failed");
            var newId = Guid.NewGuid();
            adds.Add(new ObjectAdd(newId, kind, unchecked((uint)newId.GetHashCode()),
                resourceName, 0, 0, resolved.Position, [1,0,0,0,1,0,0,0,1], [1,1,1]));
        }

        var result = project.AddObjects(revision, adds.ToImmutableArray());
        return new
        {
            revision = result.Revision, content_hash = result.ContentHash,
            object_count = result.Objects.Length, validation = result.Validation,
        };
    }

    private object Orient(long revision, Guid objectId, ImmutableArray<double>? rotation, ImmutableArray<double>? scale)
    {
        var edit = new OrientEdit(objectId, rotation, scale);
        var result = project.OrientObject(revision, edit);
        return new { result.Revision, result.ContentHash, result.Validation };
    }

    private object EditEntry(long revision, Guid objectId, JsonElement args)
    {
        var scene = project.Read(revision);
        var obj = scene.Objects.FirstOrDefault(o => o.Id == objectId)
            ?? throw new ToolFailure("unknown_object");
        if (obj.Kind != ObjectKind.Entry) throw new ToolFailure("invalid_operation");
        var entryNo = args.EntryNo();
        var menuEntryNo = args.MenuEntryNo();
        var edit = new FieldEdit(objectId, entryNo, menuEntryNo);
        var result = project.EditFields(revision, [edit]);
        return new { result.Revision, result.ContentHash, result.Validation };
    }

    private object EditPassage(long revision, Guid objectId, JsonElement args)
    {
        var scene = project.Read(revision);
        var obj = scene.Objects.FirstOrDefault(o => o.Id == objectId)
            ?? throw new ToolFailure("unknown_object");
        if (obj.Kind != ObjectKind.Passage) throw new ToolFailure("invalid_operation");
        var entryNo = args.EntryNo();
        var menuEntryNo = args.MenuEntryNo();
        var edit = new FieldEdit(objectId, entryNo, menuEntryNo);
        var result = project.EditFields(revision, [edit]);
        return new { result.Revision, result.ContentHash, result.Validation };
    }

    private object Reindex(long revision, JsonElement args)
    {
        var scene = project.Read(revision);
        var objectIds = args.Identifiers("object_ids");
        var startNo = args.StartNo();
        var edits = objectIds.Select((id, i) => new ReindexEdit(id, (uint)(startNo + i))).ToImmutableArray();
        var result = project.ReindexObjects(revision, edits);
        return new { result.Revision, result.ContentHash, result.Validation };
    }

    private object Close(SceneSnapshot committed)
    {
        pending?.Transaction.Dispose();
        pending = null;
        return new { committed.Revision, committed.ContentHash, committed.Validation };
    }

    public void Dispose() => pending?.Transaction.Dispose();
}
