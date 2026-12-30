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
    private readonly TerrainSection? originalTerrain;
    private readonly AiMeshSection? originalAiMesh;
    private readonly TerrainModel initialTerrainModel;
    private readonly string initialTerrainFingerprint;
    private readonly string initialAiMeshFingerprint;
    private readonly string initialObjectDigest;
    private readonly (ObjectKind Kind, uint NativeId, string Name)[] initialSlots;
    private readonly Dictionary<Guid, (uint Garbage, byte[] NameBytes)> originalRecords;

    internal SceneSnapshot Initial { get; }
    internal SceneGeometry Geometry => GeometryFor(Initial);
    internal TerrainModel Terrain => initialTerrainModel;

    internal SceneModel(byte[] source, Guid[] ids)
    {
        this.source = source;
        var file = ScoFormat.Parse(source);
        if (ids.Length != file.MissionObjects.Count || !ScoFormat.Serialize(file).AsSpan().SequenceEqual(source))
            throw new InvalidDataException("SCO round trip or identity map mismatch.");

        var objects = ImmutableArray.CreateBuilder<SceneObject>(ids.Length);
        originalRecords = new Dictionary<Guid, (uint, byte[])>(ids.Length);
        for (var i = 0; i < ids.Length; i++)
        {
            if (ids[i] == Guid.Empty || !slots.TryAdd(ids[i], i))
                throw new InvalidDataException("Missing or duplicate object identity.");
            var obj = file.MissionObjects[i];
            originalRecords[ids[i]] = (obj.Garbage, [.. obj.NameBytes]);
            var position = NativePosition.From(obj.Position);
            position.Validate();
            objects.Add(new SceneObject(ids[i], (ObjectKind)obj.Type, obj.Id, obj.Name, obj.EntryNo,
                obj.MenuEntryNo, position, [.. obj.RotationMatrix.Select(x => (double)x)],
                [.. obj.Scale.Select(x => (double)x)]));
        }

        var mesh = file.AiMesh;
        var terrain = file.Terrain;
        originalTerrain = terrain;
        originalAiMesh = mesh;
        initialTerrainModel = TerrainModel.From(terrain);
        initialTerrainFingerprint = terrain is null ? string.Empty : SectionFingerprint(SectionBytes(terrain, null));
        initialAiMeshFingerprint = mesh is null ? string.Empty : SectionFingerprint(SectionBytes(null, mesh));
        unknownLayout = file.MissionObjects.Any(o => !Enum.IsDefined((ObjectKind)o.Type))
            || mesh?.Edges.Any(e => e.Fields[0] != -1 || e.Fields[3] != -1 || e.Fields[4] != -1) == true
            || mesh?.Faces.Any(f => f.HasMore != 1 || f.AiMeshId != 0) == true
            || terrain?.Layers.Any(l => l.Enabled > 1) == true;

        fixedContentHash = HashFixedContent(file);
        var initial = objects.MoveToImmutable();
        initialSlots = [.. initial.Select(o => (o.Kind, o.NativeId, o.Name))];
        initialObjectDigest = ObjectDigest(initial);
        Initial = new SceneSnapshot(0, Hash(initial), file.Version, initial,
            terrain is null ? null : new(terrain.Width, terrain.Height, terrain.Layers.Count),
            mesh is null ? null : new(mesh.Vertices.Count, mesh.Edges.Count, mesh.Faces.Count),
            new(false, false));
    }

    internal TerrainModel TerrainFor(SceneSnapshot state) =>
        state.TerrainOverride is null ? initialTerrainModel : TerrainModel.From(state.TerrainOverride);

    internal SceneGeometry GeometryFor(SceneSnapshot state) =>
        state.TerrainOverride is null && state.AiMeshOverride is null
            ? ExtractGeometry(originalTerrain, originalAiMesh)
            : ExtractGeometry(state.TerrainOverride ?? originalTerrain, state.AiMeshOverride ?? originalAiMesh);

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
        return WithState(before, updated, before.TerrainOverride, before.AiMeshOverride);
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
        return WithState(before, updated, before.TerrainOverride, before.AiMeshOverride);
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
        return WithState(before, updated, before.TerrainOverride, before.AiMeshOverride);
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
        return WithState(before, updated, before.TerrainOverride, before.AiMeshOverride);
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
        return WithState(before, updated, before.TerrainOverride, before.AiMeshOverride);
    }

    internal SceneSnapshot ApplyTerrain(SceneSnapshot before, IEnumerable<TerrainBrushEdit> edits)
    {
        RequireTerrainAvailable(before);
        var terrain = before.TerrainOverride is null
            ? CloneTerrain(originalTerrain!)
            : CloneTerrain(before.TerrainOverride);
        var width = checked((int)terrain.Width);
        var height = checked((int)terrain.Height);
        var totalCells = checked(width * height);
        foreach (var edit in edits)
        {
            var layer = terrain.Layers.FirstOrDefault(l => l.Index == edit.LayerIndex)
                ?? throw new TerrainBrushException("layer_not_found");
            if (layer.Enabled != 1) throw new TerrainBrushException("layer_disabled");
            var kind = layer.ElementKind;
            foreach (var cell in edit.Cells)
            {
                if (cell.X < 0 || cell.Y < 0 || cell.X >= width || cell.Y >= height)
                    throw new TerrainBrushException("cell_out_of_range");
                var valueBytes = EncodeTerrainValue(kind, cell.Value);
                SetTerrainCell(layer, cell.Y * width + cell.X, valueBytes, totalCells);
            }
        }
        var fingerprint = SectionFingerprint(SectionBytes(terrain, null));
        var overrideTerrain = fingerprint == initialTerrainFingerprint ? null : terrain;
        return WithState(before, before.Objects, overrideTerrain, before.AiMeshOverride);
    }

    internal SceneSnapshot PreviewTerrain(SceneSnapshot before, TerrainBrushRequest request,
        out TerrainBrushEdit edit)
    {
        RequireTerrainAvailable(before);
        var decoded = TerrainCode.Decode(request.Code, before.Terrain);
        if (decoded.Grid.SamplesX != (int)before.Terrain!.Width ||
            decoded.Grid.SamplesY != (int)before.Terrain.Height)
            throw new TerrainBrushException("grid_incompatible");
        edit = new TerrainBrushEdit(request.LayerIndex, request.Cells);
        return ApplyTerrain(before, [edit]);
    }

    internal SceneSnapshot ApplyNavMesh(SceneSnapshot before, IEnumerable<NavMeshEdit> edits)
    {
        if (originalAiMesh is null) throw new NavMeshException("navmesh_missing");
        var mesh = before.AiMeshOverride is null
            ? CloneAiMesh(originalAiMesh)
            : CloneAiMesh(before.AiMeshOverride);
        foreach (var edit in edits)
        {
            switch (edit.Kind)
            {
                case NavMeshEditKind.SetVertex:
                {
                    if (edit.Index < 0 || edit.Index >= mesh.Vertices.Count)
                        throw new NavMeshException("navmesh_index_out_of_range");
                    if (!float.IsFinite(edit.X) || !float.IsFinite(edit.Y) || !float.IsFinite(edit.Z))
                        throw new NavMeshException("invalid_navmesh_edit");
                    mesh.Vertices[edit.Index] = new AiVertex(edit.X, edit.Y, edit.Z);
                    break;
                }
                case NavMeshEditKind.SetEdge:
                {
                    if (edit.Index < 0 || edit.Index >= mesh.Edges.Count)
                        throw new NavMeshException("navmesh_index_out_of_range");
                    if (edit.VertexA < 0 || edit.VertexA >= mesh.Vertices.Count
                        || edit.VertexB < 0 || edit.VertexB >= mesh.Vertices.Count)
                        throw new NavMeshException("invalid_navmesh_edit");
                    mesh.Edges[edit.Index].Fields[1] = edit.VertexA;
                    mesh.Edges[edit.Index].Fields[2] = edit.VertexB;
                    break;
                }
                case NavMeshEditKind.SetFace:
                {
                    if (edit.Index < 0 || edit.Index >= mesh.Faces.Count)
                        throw new NavMeshException("navmesh_index_out_of_range");
                    if (edit.VertexIndices is null || edit.EdgeIndices is null
                        || edit.VertexIndices.Length != edit.EdgeIndices.Length
                        || edit.VertexIndices.Length < 3 || edit.VertexIndices.Length > 64
                        || edit.VertexIndices.Any(index => index >= (uint)mesh.Vertices.Count)
                        || edit.EdgeIndices.Any(index => index >= (uint)mesh.Edges.Count))
                        throw new NavMeshException("invalid_navmesh_edit");
                    var face = mesh.Faces[edit.Index];
                    face.VertexIndices = [.. edit.VertexIndices];
                    face.EdgeIndices = [.. edit.EdgeIndices];
                    break;
                }
                default:
                    throw new NavMeshException("invalid_navmesh_edit");
            }
        }
        var fingerprint = SectionFingerprint(SectionBytes(null, mesh));
        var overrideMesh = fingerprint == initialAiMeshFingerprint ? null : mesh;
        return WithState(before, before.Objects, before.TerrainOverride, overrideMesh);
    }

    private void RequireTerrainAvailable(SceneSnapshot before)
    {
        if (before.Terrain is null || originalTerrain is null)
            throw new TerrainBrushException("terrain_missing");
        if (!initialTerrainModel.Available)
            throw new TerrainBrushException(initialTerrainModel.Status == "incompatible"
                ? "terrain_incompatible" : "terrain_missing");
    }

    private static byte[] EncodeTerrainValue(GroundElementKind kind, double value)
    {
        if (!double.IsFinite(value)) throw new TerrainBrushException("invalid_value");
        switch (kind)
        {
            case GroundElementKind.Float32:
            {
                var single = (float)value;
                if (!float.IsFinite(single)) throw new TerrainBrushException("invalid_value");
                var bytes = new byte[4];
                BinaryPrimitives.WriteSingleLittleEndian(bytes, single);
                return bytes;
            }
            case GroundElementKind.UInt32:
            {
                if (value < 0 || value > uint.MaxValue || Math.Floor(value) != value)
                    throw new TerrainBrushException("invalid_value");
                var bytes = new byte[4];
                BinaryPrimitives.WriteUInt32LittleEndian(bytes, (uint)value);
                return bytes;
            }
            default:
            {
                if (value < 0 || value > 255 || Math.Floor(value) != value)
                    throw new TerrainBrushException("invalid_value");
                return [(byte)value];
            }
        }
    }

    private static void SetTerrainCell(GroundLayer layer, int cell, byte[] valueBytes, int totalCells)
    {
        var blocks = layer.Blocks;
        var cursor = 0;
        for (var blockIndex = 0; blockIndex < blocks.Count; blockIndex++)
        {
            var block = blocks[blockIndex];
            var zeroStart = cursor;
            var zeroEnd = checked(cursor + (int)block.ZeroRunLength);
            var elementStart = zeroEnd;
            var elementEnd = block.HasElements ? checked(elementStart + (int)block.ElementCount) : elementStart;
            if (cell >= elementStart && cell < elementEnd)
            {
                Buffer.BlockCopy(valueBytes, 0, block.ElementBytes,
                    (cell - elementStart) * valueBytes.Length, valueBytes.Length);
                return;
            }
            if (cell >= zeroStart && cell < zeroEnd)
            {
                if (valueBytes.All(b => b == 0)) return;
                var replacements = new List<GroundLayerBlock>
                {
                    new()
                    {
                        ZeroRunLength = (uint)(cell - zeroStart),
                        HasElements = true,
                        ElementCount = 1,
                        ElementBytes = [.. valueBytes]
                    }
                };
                var gapAfter = zeroEnd - (cell + 1);
                if (block.HasElements)
                {
                    replacements.Add(new GroundLayerBlock
                    {
                        ZeroRunLength = (uint)gapAfter,
                        HasElements = true,
                        ElementCount = block.ElementCount,
                        ElementBytes = [.. block.ElementBytes]
                    });
                }
                else if (gapAfter > 0)
                {
                    replacements.Add(new GroundLayerBlock
                    {
                        ZeroRunLength = (uint)gapAfter,
                        HasElements = false
                    });
                }
                blocks.RemoveAt(blockIndex);
                blocks.InsertRange(blockIndex, replacements);
                return;
            }
            cursor = elementEnd;
        }
        if (cell >= cursor && cell < totalCells)
            throw new TerrainBrushException("cell_out_of_range");
        throw new TerrainBrushException("cell_out_of_range");
    }

    private SceneSnapshot WithState(SceneSnapshot before, ImmutableArray<SceneObject> objects,
        TerrainSection? terrainOverride, AiMeshSection? aiMeshOverride)
    {
        var baseHash = Hash(objects);
        var hash = HashState(baseHash, objects, terrainOverride, aiMeshOverride);
        var edited = baseHash != Initial.ContentHash || terrainOverride is not null || aiMeshOverride is not null
            || ObjectDigest(objects) != initialObjectDigest;
        return before with
        {
            Objects = objects,
            ContentHash = hash,
            Validation = new(edited && before.AiMesh is not null, edited && unknownLayout),
            TerrainOverride = terrainOverride,
            AiMeshOverride = aiMeshOverride
        };
    }

    private static string ObjectDigest(ImmutableArray<SceneObject> objects)
    {
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        Span<byte> buffer = stackalloc byte[8];
        foreach (var obj in objects)
        {
            BinaryPrimitives.WriteUInt32LittleEndian(buffer, (uint)obj.Kind);
            hash.AppendData(buffer[..4]);
            BinaryPrimitives.WriteUInt32LittleEndian(buffer, obj.NativeId);
            hash.AppendData(buffer[..4]);
            BinaryPrimitives.WriteUInt64LittleEndian(buffer, (ulong)obj.EntryNo);
            hash.AppendData(buffer);
            BinaryPrimitives.WriteUInt64LittleEndian(buffer, (ulong)obj.MenuEntryNo);
            hash.AppendData(buffer);
            hash.AppendData(System.Text.Encoding.UTF8.GetBytes(obj.Name));
            hash.AppendData([0]);
            foreach (var value in obj.Rotation)
            {
                BinaryPrimitives.WriteInt64LittleEndian(buffer, BitConverter.DoubleToInt64Bits(value));
                hash.AppendData(buffer);
            }
            foreach (var value in obj.Scale)
            {
                BinaryPrimitives.WriteInt64LittleEndian(buffer, BitConverter.DoubleToInt64Bits(value));
                hash.AppendData(buffer);
            }
            if (obj.Kind != ObjectKind.Prop)
            {
                foreach (var value in new[] { obj.Position.X, obj.Position.Y, obj.Position.Z })
                {
                    BinaryPrimitives.WriteInt64LittleEndian(buffer, BitConverter.DoubleToInt64Bits(value));
                    hash.AppendData(buffer);
                }
            }
        }
        return Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant();
    }

    private static string SectionFingerprint(byte[] bytes) =>
        Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();

    private static byte[] SectionBytes(TerrainSection? terrain, AiMeshSection? mesh) =>
        ScoFormat.Serialize(new ScoFile { Version = 4, Terrain = terrain, AiMesh = mesh });

    private string HashState(string objectHash, ImmutableArray<SceneObject> objects,
        TerrainSection? terrainOverride, AiMeshSection? aiMeshOverride)
    {
        var objectDigest = ObjectDigest(objects);
        var fieldsEdited = objectDigest != initialObjectDigest;
        if (!fieldsEdited && terrainOverride is null && aiMeshOverride is null) return objectHash;
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        hash.AppendData("sections:"u8);
        hash.AppendData(Encoding.ASCII.GetBytes(objectHash));
        if (fieldsEdited)
        {
            hash.AppendData(":objects:"u8);
            hash.AppendData(Encoding.ASCII.GetBytes(objectDigest));
        }
        if (terrainOverride is not null)
        {
            hash.AppendData(":terrain:"u8);
            hash.AppendData(SectionBytes(terrainOverride, null));
        }
        if (aiMeshOverride is not null)
        {
            hash.AppendData(":ai_mesh:"u8);
            hash.AppendData(SectionBytes(null, aiMeshOverride));
        }
        return Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant();
    }

    private static TerrainSection CloneTerrain(TerrainSection source) => new()
    {
        DeclaredLayerCount = source.DeclaredLayerCount,
        DeclaredSectionSize = source.DeclaredSectionSize,
        Width = source.Width,
        Height = source.Height,
        Layers = source.Layers.Select(layer => new GroundLayer
        {
            Index = layer.Index,
            NameBytes = [.. layer.NameBytes],
            Enabled = layer.Enabled,
            Blocks = layer.Blocks.Select(block => new GroundLayerBlock
            {
                ZeroRunLength = block.ZeroRunLength,
                HasElements = block.HasElements,
                ElementCount = block.ElementCount,
                ElementBytes = [.. block.ElementBytes]
            }).ToList()
        }).ToList()
    };

    private static AiMeshSection CloneAiMesh(AiMeshSection source) => new()
    {
        DeclaredSectionSize = source.DeclaredSectionSize,
        Vertices = [.. source.Vertices],
        Edges = source.Edges.Select(edge => new AiEdge { Fields = [.. edge.Fields] }).ToList(),
        Faces = source.Faces.Select(face => new AiFace
        {
            VertexIndices = [.. face.VertexIndices],
            EdgeIndices = [.. face.EdgeIndices],
            HasMore = face.HasMore,
            AiMeshId = face.AiMeshId
        }).ToList()
    };

    internal byte[] Serialize(SceneSnapshot state)
    {
        if (!state.Validation.CanExport)
            throw new ExportBlockedException();
        if (HasStructuralChange(state.Objects))
            return SerializeStructural(state);

        var file = BuildStateFile(state);
        var bytes = ScoFormat.Serialize(file);
        var encoded = ScoFormat.Parse(bytes);
        var expected = HashFixedContent(BuildStateFile(state));
        if (!HashFixedContent(encoded).AsSpan().SequenceEqual(expected))
            throw new ExportBlockedException();
        return bytes;
    }

    private bool HasStructuralChange(ImmutableArray<SceneObject> objects)
    {
        if (objects.Length != initialSlots.Length) return true;
        for (var i = 0; i < objects.Length; i++)
        {
            if (objects[i].Kind != initialSlots[i].Kind || objects[i].NativeId != initialSlots[i].NativeId
                || objects[i].Name != initialSlots[i].Name)
                return true;
        }
        return false;
    }

    private ScoFile BuildStateFile(SceneSnapshot state)
    {
        var parsed = ScoFormat.Parse(source);
        for (var i = 0; i < state.Objects.Length; i++)
        {
            var obj = state.Objects[i];
            parsed.MissionObjects[i].RotationMatrix = obj.Rotation.Select(x => (float)x).ToArray();
            parsed.MissionObjects[i].Position = [(float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z];
            parsed.MissionObjects[i].EntryNo = obj.EntryNo;
            parsed.MissionObjects[i].MenuEntryNo = obj.MenuEntryNo;
            if (parsed.Version > 2)
                parsed.MissionObjects[i].Scale = obj.Scale.Select(x => (float)x).ToArray();
        }
        return new ScoFile
        {
            Magic = parsed.Magic,
            Version = parsed.Version,
            MissionObjects = parsed.MissionObjects,
            AiMesh = state.AiMeshOverride is null ? parsed.AiMesh : CloneAiMesh(state.AiMeshOverride),
            Terrain = state.TerrainOverride is null ? parsed.Terrain : CloneTerrain(state.TerrainOverride),
            Layout = parsed.Layout
        };
    }

    internal byte[] SerializeObjects(SceneSnapshot state)
    {
        if (!state.Validation.CanExport)
            throw new ExportBlockedException();
        return SerializeStructural(state);
    }

    private ScoFile BuildObjectsFile(SceneSnapshot state)
    {
        var original = ScoFormat.Parse(source);
        return new ScoFile
        {
            Magic = original.Magic,
            Version = original.Version,
            MissionObjects = state.Objects.Select(obj =>
            {
                var record = originalRecords.TryGetValue(obj.Id, out var kept) ? kept : (0u, new byte[0]);
                return new MissionObject
                {
                    Type = (uint)obj.Kind,
                    Id = obj.NativeId,
                    Garbage = record.Item1,
                    RotationMatrix = obj.Rotation.Select(x => (float)x).ToArray(),
                    Position = [(float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z],
                    NameBytes = record.Item2.Length > 0 ? [.. record.Item2] : Encoding.UTF8.GetBytes(obj.Name),
                    EntryNo = obj.EntryNo,
                    MenuEntryNo = obj.MenuEntryNo,
                    Scale = obj.Scale.Select(x => (float)x).ToArray(),
                };
            }).ToList(),
            AiMesh = state.AiMeshOverride ?? original.AiMesh,
            Terrain = state.TerrainOverride ?? original.Terrain,
            Layout = original.Layout,
        };
    }

    private byte[] SerializeStructural(SceneSnapshot state)
    {
        var file = BuildObjectsFile(state);
        var bytes = ScoFormat.Serialize(file);
        var encoded = ScoFormat.Parse(bytes);
        if (!ScoFormat.Serialize(encoded).AsSpan().SequenceEqual(bytes)
            || encoded.Version != state.ScoVersion
            || encoded.MissionObjects.Count != state.Objects.Length
            || !StructuralSectionsMatch(encoded, state))
            throw new ExportBlockedException();
        for (var i = 0; i < state.Objects.Length; i++)
        {
            var obj = state.Objects[i];
            var record = encoded.MissionObjects[i];
            var expectedName = originalRecords.TryGetValue(obj.Id, out var kept) && kept.NameBytes.Length > 0
                ? kept.NameBytes : Encoding.UTF8.GetBytes(obj.Name);
            var position = new[] { (float)obj.Position.X, (float)obj.Position.Y, (float)obj.Position.Z };
            var rotation = obj.Rotation.Select(x => (float)x).ToArray();
            var scale = obj.Scale.Select(x => (float)x).ToArray();
            if (record.Type != (uint)obj.Kind || record.Id != obj.NativeId
                || record.EntryNo != obj.EntryNo || record.MenuEntryNo != obj.MenuEntryNo
                || !record.NameBytes.AsSpan().SequenceEqual(expectedName)
                || !record.RotationMatrix.AsSpan().SequenceEqual(rotation)
                || !record.Position.AsSpan().SequenceEqual(position)
                || (encoded.Version > 2 && !record.Scale.AsSpan().SequenceEqual(scale)))
                throw new ExportBlockedException();
        }
        return bytes;
    }

    private bool StructuralSectionsMatch(ScoFile encoded, SceneSnapshot state)
    {
        var terrain = state.TerrainOverride ?? originalTerrain;
        var mesh = state.AiMeshOverride ?? originalAiMesh;
        return SectionFingerprint(SectionBytes(encoded.Terrain, null))
                == SectionFingerprint(SectionBytes(terrain, null))
            && SectionFingerprint(SectionBytes(null, encoded.AiMesh))
                == SectionFingerprint(SectionBytes(null, mesh));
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
