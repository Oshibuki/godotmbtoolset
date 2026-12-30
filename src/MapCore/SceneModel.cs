using System.Buffers.Binary;
using System.Collections.Immutable;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

namespace GodotMBToolset.MapCore;

internal sealed class SceneModel
{
    private readonly byte[] source;
    private readonly byte[] fixedContentHash;
    private readonly Dictionary<Guid, int> slots = [];
    private readonly bool unknownLayout;

    internal SceneSnapshot Initial { get; }
    internal SceneGeometry Geometry { get; }
    internal TerrainModel Terrain { get; }

    internal SceneModel(byte[] source, Guid[] ids)
    {
        this.source = source;
        var file = ScoFormat.Parse(source);
        if (ids.Length != file.MissionObjects.Count || !ScoFormat.Serialize(file).AsSpan().SequenceEqual(source))
            throw new InvalidDataException("SCO round trip or identity map mismatch.");

        var objects = ImmutableArray.CreateBuilder<SceneObject>(ids.Length);
        for (var i = 0; i < ids.Length; i++)
        {
            if (ids[i] == Guid.Empty || !slots.TryAdd(ids[i], i))
                throw new InvalidDataException("Missing or duplicate object identity.");
            var obj = file.MissionObjects[i];
            var position = NativePosition.From(obj.Position);
            position.Validate();
            objects.Add(new SceneObject(ids[i], (ObjectKind)obj.Type, obj.Id, obj.Name, obj.EntryNo,
                obj.MenuEntryNo, position, [.. obj.RotationMatrix.Select(x => (double)x)],
                [.. obj.Scale.Select(x => (double)x)]));
        }

        var mesh = file.AiMesh;
        var terrain = file.Terrain;
        Terrain = TerrainModel.From(terrain);
        unknownLayout = file.MissionObjects.Any(o => !Enum.IsDefined((ObjectKind)o.Type))
            || mesh?.Edges.Any(e => e.Fields[0] != -1 || e.Fields[3] != -1 || e.Fields[4] != -1) == true
            || mesh?.Faces.Any(f => f.HasMore != 1 || f.AiMeshId != 0) == true
            || terrain?.Layers.Any(l => l.Enabled > 1) == true;

        fixedContentHash = HashFixedContent(file);
        var initial = objects.MoveToImmutable();
        Initial = new SceneSnapshot(0, Hash(initial), file.Version, initial,
            terrain is null ? null : new(terrain.Width, terrain.Height, terrain.Layers.Count),
            mesh is null ? null : new(mesh.Vertices.Count, mesh.Edges.Count, mesh.Faces.Count),
            new(false, false));
        Geometry = ExtractGeometry(terrain, mesh);
    }

    private static SceneGeometry ExtractGeometry(TerrainSection? terrain, AiMeshSection? mesh)
    {
        float[]? elevation = null;
        var elevationLayer = terrain?.Layers.FirstOrDefault(l =>
            l.Index == ScoFormat.ElevationLayerIndex && l.Name == "ground_elevation" && l.Enabled != 0);
        if (terrain is not null && elevationLayer is not null)
        {
            elevation = new float[checked((int)((ulong)terrain.Width * terrain.Height))];
            var cell = 0;
            foreach (var block in elevationLayer.Blocks)
            {
                cell += (int)block.ZeroRunLength;
                var count = (int)block.ElementCount;
                if (!block.HasElements) continue;
                for (var i = 0; i < count; i++)
                    elevation[cell + i] = BinaryPrimitives.ReadSingleLittleEndian(block.ElementBytes.AsSpan(i * 4, 4));
                cell += count;
            }
            if (cell != elevation.Length)
                throw new InvalidDataException("Ground elevation RLE cells do not match terrain dimensions.");
        }

        var ai = mesh is null ? null : new AiMeshGeometry(
            [.. mesh.Vertices], [.. mesh.Faces.Select(f => f.VertexIndices)]);
        return new(elevation, terrain?.Width ?? 0, terrain?.Height ?? 0, ai);
    }

    internal SceneSnapshot Apply(SceneSnapshot before, IEnumerable<PropMove> moves)
    {
        var objects = before.Objects.ToBuilder();
        foreach (var move in moves)
        {
            if (!slots.TryGetValue(move.ObjectId, out var slot))
                throw new KeyNotFoundException("Unknown scene object.");
            if (objects[slot].Kind != ObjectKind.Prop)
                throw new InvalidOperationException("Only prop positions are editable.");
            move.Position.Validate();
            objects[slot] = objects[slot] with { Position = move.Position };
        }

        var updated = objects.MoveToImmutable();
        var hash = Hash(updated);
        var edited = hash != Initial.ContentHash;
        return before with
        {
            Objects = updated,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout)
        };
    }

    internal SceneSnapshot ApplyObjects(SceneSnapshot before, IEnumerable<ObjectAdd> adds, IEnumerable<ObjectRemove> removes)
    {
        var list = new List<SceneObject>(before.Objects);
        foreach (var remove in removes)
        {
            var idx = -1;
            for (var i = 0; i < list.Count; i++)
            {
                if (list[i].Id == remove.ObjectId) { idx = i; break; }
            }
            if (idx < 0) throw new KeyNotFoundException("Unknown scene object.");
            list.RemoveAt(idx);
        }
        foreach (var add in adds)
        {
            if (list.Any(o => o.Id == add.Id))
                throw new InvalidOperationException("Object ID already exists.");
            add.Position.Validate();
            if (add.Rotation.Length != 9) throw new ArgumentException("rotation must have 9 elements.");
            if (add.Scale.Length != 3) throw new ArgumentException("scale must have 3 elements.");
            list.Add(new SceneObject(add.Id, add.Kind, add.NativeId, add.Name, add.EntryNo,
                add.MenuEntryNo, add.Position, add.Rotation.ToImmutableArray(), add.Scale.ToImmutableArray()));
        }

        var updated = list.ToImmutableArray();
        var hash = Hash(updated);
        var edited = hash != Initial.ContentHash;
        return before with
        {
            Objects = updated,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout)
        };
    }

    internal SceneSnapshot ApplyOrient(SceneSnapshot before, IEnumerable<OrientEdit> edits)
    {
        var objects = before.Objects.ToBuilder();
        foreach (var edit in edits)
        {
            if (!slots.TryGetValue(edit.ObjectId, out var slot))
                throw new KeyNotFoundException("Unknown scene object.");
            var existing = objects[slot];
            var rotation = edit.Rotation ?? existing.Rotation;
            var scale = edit.Scale ?? existing.Scale;
            if (rotation.Length != 9) throw new ArgumentException("rotation must have 9 elements.");
            if (scale.Length != 3) throw new ArgumentException("scale must have 3 elements.");
            objects[slot] = existing with { Rotation = rotation.ToImmutableArray(), Scale = scale.ToImmutableArray() };
        }

        var updated = objects.MoveToImmutable();
        var hash = Hash(updated);
        var edited = hash != Initial.ContentHash;
        return before with
        {
            Objects = updated,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout)
        };
    }

    internal SceneSnapshot ApplyFields(SceneSnapshot before, IEnumerable<FieldEdit> edits)
    {
        var objects = before.Objects.ToBuilder();
        foreach (var edit in edits)
        {
            if (!slots.TryGetValue(edit.ObjectId, out var slot))
                throw new KeyNotFoundException("Unknown scene object.");
            var existing = objects[slot];
            var entryNo = edit.EntryNo ?? existing.EntryNo;
            var menuEntryNo = edit.MenuEntryNo ?? existing.MenuEntryNo;
            objects[slot] = existing with { EntryNo = entryNo, MenuEntryNo = menuEntryNo };
        }

        var updated = objects.MoveToImmutable();
        var hash = Hash(updated);
        var edited = hash != Initial.ContentHash;
        return before with
        {
            Objects = updated,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout)
        };
    }

    internal SceneSnapshot ApplyReindex(SceneSnapshot before, IEnumerable<ReindexEdit> edits)
    {
        var objects = before.Objects.ToBuilder();
        foreach (var edit in edits)
        {
            if (!slots.TryGetValue(edit.ObjectId, out var slot))
                throw new KeyNotFoundException("Unknown scene object.");
            objects[slot] = objects[slot] with { EntryNo = edit.EntryNo };
        }

        var updated = objects.MoveToImmutable();
        var hash = Hash(updated);
        var edited = hash != Initial.ContentHash;
        return before with
        {
            Objects = updated,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout)
        };
    }

    internal byte[] Serialize(SceneSnapshot state)
    {
        if (!state.Validation.CanExport)
            throw new ExportBlockedException();

        var file = ScoFormat.Parse(source);
        for (var i = 0; i < state.Objects.Length; i++)
        {
            var obj = state.Objects[i];
            file.MissionObjects[i].RotationMatrix = obj.Rotation.Select(x => (float)x).ToArray();
            file.MissionObjects[i].Position = [(float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z];
            file.MissionObjects[i].EntryNo = obj.EntryNo;
            file.MissionObjects[i].MenuEntryNo = obj.MenuEntryNo;
            if (file.Version > 2)
                file.MissionObjects[i].Scale = obj.Scale.Select(x => (float)x).ToArray();
        }

        var bytes = ScoFormat.Serialize(file);
        var encoded = ScoFormat.Parse(bytes);
        if (!HashFixedContent(encoded).AsSpan().SequenceEqual(fixedContentHash))
            throw new ExportBlockedException();
        return bytes;
    }

    internal byte[] SerializeObjects(SceneSnapshot state)
    {
        if (!state.Validation.CanExport)
            throw new ExportBlockedException();

        var original = ScoFormat.Parse(source);
        var file = new ScoFile
        {
            Magic = original.Magic,
            Version = original.Version,
            MissionObjects = state.Objects.Select(obj => new MissionObject
            {
                Type = (uint)obj.Kind,
                Id = obj.NativeId,
                Garbage = 0,
                RotationMatrix = obj.Rotation.Select(x => (float)x).ToArray(),
                Position = [(float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z],
                NameBytes = Encoding.UTF8.GetBytes(obj.Name),
                EntryNo = obj.EntryNo,
                MenuEntryNo = obj.MenuEntryNo,
                Scale = obj.Scale.Select(x => (float)x).ToArray(),
            }).ToList(),
            AiMesh = original.AiMesh,
            Terrain = original.Terrain,
            Layout = original.Layout,
        };

        var bytes = ScoFormat.Serialize(file);
        // Structural add/remove legitimately changes the object list; the fixed-
        // content hash guard does not apply. AI mesh and terrain sections are
        // written verbatim from the parsed source and are never touched by
        // object add/remove, so they are inherently preserved.
        return bytes;
    }

    // Only prop positions can change. Keep even the other object positions in the digest.
    private static byte[] HashFixedContent(ScoFile file)
    {
        foreach (var obj in file.MissionObjects)
            if (obj.Type == (uint)ObjectKind.Prop)
                Array.Clear(obj.Position);
        return SHA256.HashData(ScoFormat.Serialize(file));
    }

    private string Hash(ImmutableArray<SceneObject> objects)
    {
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        hash.AppendData(fixedContentHash);
        Span<byte> xyz = stackalloc byte[24];
        foreach (var obj in objects)
        {
            if (obj.Kind != ObjectKind.Prop) continue;
            BinaryPrimitives.WriteDoubleLittleEndian(xyz, obj.Position.X);
            BinaryPrimitives.WriteDoubleLittleEndian(xyz[8..], obj.Position.Y);
            BinaryPrimitives.WriteDoubleLittleEndian(xyz[16..], obj.Position.Z);
            hash.AppendData(xyz);
        }
        return Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant();
    }
}
