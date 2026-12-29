using System.Buffers.Binary;
using System.Collections.Immutable;
using System.Security.Cryptography;

namespace GodotMBToolset.MapCore;

internal sealed class SceneModel
{
    private readonly byte[] source;
    private readonly byte[] fixedContentHash;
    private readonly Dictionary<Guid, int> slots = [];
    private readonly bool unknownLayout;

    internal SceneSnapshot Initial { get; }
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

    internal byte[] Serialize(SceneSnapshot state)
    {
        if (!state.Validation.CanExport)
            throw new ExportBlockedException();

        var file = ScoFormat.Parse(source);
        for (var i = 0; i < state.Objects.Length; i++)
        {
            var obj = state.Objects[i];
            if (obj.Kind == ObjectKind.Prop)
                file.MissionObjects[i].Position = [(float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z];
        }

        var bytes = ScoFormat.Serialize(file);
        var encoded = ScoFormat.Parse(bytes);
        if (!HashFixedContent(encoded).AsSpan().SequenceEqual(fixedContentHash))
            throw new ExportBlockedException();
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
