using System.Buffers.Binary;
using System.Text;

// Pure C# reader/writer for Mount & Blade: Warband .sco files (versions 2-4).
// Every observed field is modeled so an unedited parse-and-write preserves the
// original bytes, including unknown integer fields and the original RLE splits.

public static class ScoFormat
{
    public const uint Magic = 0xFFFFFD33;
    public const uint TerrainMagic = 0xFF4AD1A6;
    public const int ElevationLayerIndex = -7793;
    public const int LevelingLayerIndex = -12565;
    public const int MinSupportedVersion = 2;
    public const int MaxSupportedVersion = 4;

    public static ScoFile Parse(byte[] data)
    {
        var reader = new ScoReader(data);
        var magic = reader.ReadUInt32();
        if (magic != Magic)
        {
            throw new InvalidDataException($"unsupported SCO magic 0x{magic:x8}");
        }

        var version = reader.ReadUInt32();
        if (version is < MinSupportedVersion or > MaxSupportedVersion)
        {
            throw new InvalidDataException($"unsupported SCO version {version}");
        }

        var objectCount = reader.ReadUInt32();
        if (objectCount > (uint)(data.Length / 72))
        {
            throw new InvalidDataException($"implausible mission object count {objectCount}");
        }

        var missionObjects = new List<MissionObject>((int)objectCount);
        for (var index = 0; index < objectCount; index++)
        {
            var type = reader.ReadUInt32();
            var id = reader.ReadUInt32();
            var garbage = reader.ReadUInt32();
            var rotation = reader.ReadSingles(9);
            var position = reader.ReadSingles(3);
            var nameBytes = reader.ReadBytes(reader.ReadUInt32());
            var entryNo = reader.ReadUInt32();
            var menuEntryNo = reader.ReadUInt32();
            var scale = version > 2 ? reader.ReadSingles(3) : [1f, 1f, 1f];
            missionObjects.Add(new MissionObject
            {
                Type = type,
                Id = id,
                Garbage = garbage,
                RotationMatrix = rotation,
                Position = position,
                NameBytes = nameBytes,
                EntryNo = entryNo,
                MenuEntryNo = menuEntryNo,
                Scale = scale,
            });
        }

        var missionObjectsEnd = reader.Position;
        AiMeshSection? aiMesh = null;
        TerrainSection? terrain = null;
        long aiMeshOffset = -1;
        long aiMeshSize = 0;
        uint? aiMeshDeclaredSize = null;
        long terrainOffset = -1;
        long terrainSize = 0;
        uint? terrainDeclaredSize = null;

        if (reader.Position < data.Length)
        {
            var next = reader.PeekUInt32();
            if (next == TerrainMagic)
            {
                terrainOffset = reader.Position;
                terrain = ParseTerrain(ref reader, out var declaredSize);
                terrainSize = reader.Position - terrainOffset;
                terrainDeclaredSize = declaredSize;
            }
            else
            {
                if (version < 3)
                {
                    throw new InvalidDataException("version 2 SCO cannot contain an AI mesh section");
                }

                aiMeshOffset = reader.Position;
                aiMesh = ParseAiMesh(ref reader, out var declaredSize);
                aiMeshSize = reader.Position - aiMeshOffset;
                aiMeshDeclaredSize = declaredSize;

                if (reader.Position < data.Length)
                {
                    terrainOffset = reader.Position;
                    terrain = ParseTerrain(ref reader, out var terrainSizeValue);
                    terrainSize = reader.Position - terrainOffset;
                    terrainDeclaredSize = terrainSizeValue;
                }
            }
        }

        if (reader.Position != data.Length)
        {
            throw new InvalidDataException($"trailing bytes at offset {reader.Position} of {data.Length}");
        }

        return new ScoFile
        {
            Magic = magic,
            Version = version,
            MissionObjects = missionObjects,
            AiMesh = aiMesh,
            Terrain = terrain,
            Layout = new ScoLayout(
                HeaderOffset: 0,
                HeaderSize: 12,
                MissionObjectsOffset: 12,
                MissionObjectsSize: missionObjectsEnd - 12,
                AiMeshOffset: aiMesh is null ? null : aiMeshOffset,
                AiMeshSize: aiMesh is null ? null : aiMeshSize,
                AiMeshDeclaredSize: aiMeshDeclaredSize,
                TerrainOffset: terrain is null ? null : terrainOffset,
                TerrainSize: terrain is null ? null : terrainSize,
                TerrainDeclaredSize: terrainDeclaredSize),
        };
    }

    private static AiMeshSection ParseAiMesh(ref ScoReader reader, out uint declaredSectionSize)
    {
        declaredSectionSize = reader.ReadUInt32();
        var sectionStart = reader.Position;
        var sectionEnd = checked((long)sectionStart + declaredSectionSize);
        if (sectionEnd > reader.Length)
        {
            throw new InvalidDataException($"AI mesh section exceeds file length ({sectionEnd} > {reader.Length})");
        }

        var vertexCount = reader.ReadUInt32();
        if (vertexCount > (uint)((sectionEnd - reader.Position) / 12))
        {
            throw new InvalidDataException($"implausible AI vertex count {vertexCount}");
        }

        var vertices = new List<AiVertex>((int)vertexCount);
        for (var index = 0; index < vertexCount; index++)
        {
            vertices.Add(new AiVertex(reader.ReadSingle(), reader.ReadSingle(), reader.ReadSingle()));
        }

        var edgeCount = reader.ReadUInt32();
        if (edgeCount > (uint)((sectionEnd - reader.Position) / 20))
        {
            throw new InvalidDataException($"implausible AI edge count {edgeCount}");
        }

        var edges = new List<AiEdge>((int)edgeCount);
        for (var index = 0; index < edgeCount; index++)
        {
            edges.Add(new AiEdge
            {
                Fields = [reader.ReadInt32(), reader.ReadInt32(), reader.ReadInt32(), reader.ReadInt32(), reader.ReadInt32()],
            });
        }

        var faceCount = reader.ReadUInt32();
        if (faceCount > (uint)((sectionEnd - reader.Position) / 8))
        {
            throw new InvalidDataException($"implausible AI face count {faceCount}");
        }

        var faces = new List<AiFace>((int)faceCount);
        for (var index = 0; index < faceCount; index++)
        {
            var count = reader.ReadUInt32();
            if (count > (uint)((sectionEnd - reader.Position) / 8))
            {
                throw new InvalidDataException($"implausible AI face corner count {count}");
            }

            var vertexIndices = reader.ReadUInt32s(count);
            var edgeIndices = reader.ReadUInt32s(count);
            var hasMore = reader.ReadUInt32();
            var aiMeshId = hasMore != 0 ? reader.ReadUInt32() : 0u;
            faces.Add(new AiFace
            {
                VertexIndices = vertexIndices,
                EdgeIndices = edgeIndices,
                HasMore = hasMore,
                AiMeshId = aiMeshId,
            });
        }

        if (reader.Position != sectionEnd)
        {
            throw new InvalidDataException($"AI mesh section size mismatch: declared {declaredSectionSize}, consumed {reader.Position - sectionStart}");
        }

        return new AiMeshSection
        {
            DeclaredSectionSize = declaredSectionSize,
            Vertices = vertices,
            Edges = edges,
            Faces = faces,
        };
    }

    private static TerrainSection ParseTerrain(ref ScoReader reader, out uint declaredSectionSize)
    {
        var magic = reader.ReadUInt32();
        if (magic != TerrainMagic)
        {
            throw new InvalidDataException($"unexpected terrain magic 0x{magic:x8}");
        }

        declaredSectionSize = reader.ReadUInt32();
        var sectionStart = reader.Position;
        var sectionEnd = checked((long)sectionStart + declaredSectionSize);
        if (sectionEnd > reader.Length)
        {
            throw new InvalidDataException($"terrain section exceeds file length ({sectionEnd} > {reader.Length})");
        }

        var layerCount = reader.ReadUInt32();
        var width = reader.ReadUInt32();
        var height = reader.ReadUInt32();
        var blockCount = (ulong)width * height;
        if (layerCount > (uint)((sectionEnd - reader.Position) / 8))
        {
            throw new InvalidDataException($"implausible terrain layer count {layerCount}");
        }

        var layers = new List<GroundLayer>((int)layerCount);
        for (var layerIndex = 0; layerIndex < layerCount; layerIndex++)
        {
            var index = reader.ReadInt32();
            var nameBytes = reader.ReadBytes(reader.ReadUInt32());
            var enabled = reader.ReadUInt32();
            var layer = new GroundLayer
            {
                Index = index,
                NameBytes = nameBytes,
                Enabled = enabled,
            };

            if (enabled != 0)
            {
                var remaining = blockCount;
                while (remaining > 0)
                {
                    if (reader.Position >= sectionEnd)
                    {
                        throw new InvalidDataException("terrain RLE data ended before all cells were covered");
                    }

                    var zeroRun = reader.ReadUInt32();
                    if (zeroRun > remaining)
                    {
                        throw new InvalidDataException($"terrain zero run {zeroRun} exceeds remaining cells {remaining}");
                    }

                    remaining -= zeroRun;
                    if (remaining == 0)
                    {
                        layer.Blocks.Add(new GroundLayerBlock
                        {
                            ZeroRunLength = zeroRun,
                            HasElements = false,
                        });
                        break;
                    }

                    var elementCount = reader.ReadUInt32();
                    if (elementCount > remaining)
                    {
                        throw new InvalidDataException($"terrain element count {elementCount} exceeds remaining cells {remaining}");
                    }

                    remaining -= elementCount;
                    var elementSize = GroundLayer.ElementSize(layer.NameBytes);
                    var byteLength = checked((ulong)elementCount * (ulong)elementSize);
                    if (byteLength > int.MaxValue)
                    {
                        throw new InvalidDataException("terrain RLE element block is too large");
                    }

                    layer.Blocks.Add(new GroundLayerBlock
                    {
                        ZeroRunLength = zeroRun,
                        HasElements = true,
                        ElementCount = elementCount,
                        ElementBytes = reader.ReadBytes((uint)byteLength),
                    });
                }
            }

            layers.Add(layer);
        }

        if (reader.Position != sectionEnd)
        {
            throw new InvalidDataException($"terrain section size mismatch: declared {declaredSectionSize}, consumed {reader.Position - sectionStart}");
        }

        return new TerrainSection
        {
            DeclaredLayerCount = layerCount,
            DeclaredSectionSize = declaredSectionSize,
            Width = width,
            Height = height,
            Layers = layers,
        };
    }

    public static byte[] Serialize(ScoFile file)
    {
        if (file.Magic != Magic)
        {
            throw new InvalidDataException($"cannot serialize magic 0x{file.Magic:x8}");
        }

        if (file.Version is < MinSupportedVersion or > MaxSupportedVersion)
        {
            throw new InvalidDataException($"cannot serialize SCO version {file.Version}");
        }

        var writer = new ScoWriter();
        writer.WriteUInt32(file.Magic);
        writer.WriteUInt32(file.Version);
        writer.WriteUInt32((uint)file.MissionObjects.Count);

        foreach (var obj in file.MissionObjects)
        {
            RequireLength(obj.RotationMatrix, 9, "rotation matrix");
            RequireLength(obj.Position, 3, "position");
            if (file.Version > 2)
            {
                RequireLength(obj.Scale, 3, "scale");
            }

            writer.WriteUInt32(obj.Type);
            writer.WriteUInt32(obj.Id);
            writer.WriteUInt32(obj.Garbage);
            writer.WriteSingles(obj.RotationMatrix);
            writer.WriteSingles(obj.Position);
            writer.WriteUInt32((uint)obj.NameBytes.Length);
            writer.WriteBytes(obj.NameBytes);
            writer.WriteUInt32(obj.EntryNo);
            writer.WriteUInt32(obj.MenuEntryNo);
            if (file.Version > 2)
            {
                writer.WriteSingles(obj.Scale);
            }
        }

        if (file.AiMesh is not null)
        {
            if (file.Version < 3)
            {
                throw new InvalidDataException("version 2 SCO cannot contain an AI mesh section");
            }

            writer.WriteUInt32(0);
            var sizeOffset = writer.Position - 4;
            var dataStart = writer.Position;
            writer.WriteUInt32((uint)file.AiMesh.Vertices.Count);
            foreach (var vertex in file.AiMesh.Vertices)
            {
                writer.WriteSingle(vertex.X);
                writer.WriteSingle(vertex.Y);
                writer.WriteSingle(vertex.Z);
            }

            writer.WriteUInt32((uint)file.AiMesh.Edges.Count);
            foreach (var edge in file.AiMesh.Edges)
            {
                RequireLength(edge.Fields, 5, "AI edge fields");
                foreach (var value in edge.Fields)
                {
                    writer.WriteInt32(value);
                }
            }

            writer.WriteUInt32((uint)file.AiMesh.Faces.Count);
            foreach (var face in file.AiMesh.Faces)
            {
                if (face.VertexIndices.Length != face.EdgeIndices.Length)
                {
                    throw new InvalidDataException("AI face vertex and edge counts differ");
                }

                writer.WriteUInt32((uint)face.VertexIndices.Length);
                foreach (var vertexIndex in face.VertexIndices)
                {
                    writer.WriteUInt32(vertexIndex);
                }

                foreach (var edgeIndex in face.EdgeIndices)
                {
                    writer.WriteUInt32(edgeIndex);
                }

                writer.WriteUInt32(face.HasMore);
                if (face.HasMore != 0)
                {
                    writer.WriteUInt32(face.AiMeshId);
                }
            }

            var sectionSize = checked((uint)(writer.Position - dataStart));
            writer.PatchUInt32(sizeOffset, sectionSize);
        }

        if (file.Terrain is not null)
        {
            var terrain = file.Terrain;
            var blockCount = checked((ulong)terrain.Width * terrain.Height);
            writer.WriteUInt32(TerrainMagic);
            writer.WriteUInt32(0);
            var sizeOffset = writer.Position - 4;
            var dataStart = writer.Position;
            writer.WriteUInt32((uint)terrain.Layers.Count);
            writer.WriteUInt32(terrain.Width);
            writer.WriteUInt32(terrain.Height);

            foreach (var layer in terrain.Layers)
            {
                writer.WriteInt32(layer.Index);
                writer.WriteUInt32((uint)layer.NameBytes.Length);
                writer.WriteBytes(layer.NameBytes);
                writer.WriteUInt32(layer.Enabled);

                if (layer.Enabled == 0)
                {
                    if (layer.Blocks.Count != 0)
                    {
                        throw new InvalidDataException("disabled terrain layer has RLE blocks");
                    }

                    continue;
                }

                var covered = 0UL;
                var elementSize = GroundLayer.ElementSize(layer.NameBytes);
                foreach (var block in layer.Blocks)
                {
                    covered += block.ZeroRunLength;
                    writer.WriteUInt32(block.ZeroRunLength);
                    if (!block.HasElements)
                    {
                        continue;
                    }

                    if (block.ElementBytes.Length != checked((long)block.ElementCount * elementSize))
                    {
                        throw new InvalidDataException("terrain block byte length does not match element count");
                    }

                    covered += block.ElementCount;
                    writer.WriteUInt32(block.ElementCount);
                    writer.WriteBytes(block.ElementBytes);
                }

                if (covered != blockCount)
                {
                    throw new InvalidDataException($"terrain layer {layer.Index} covers {covered} cells, expected {blockCount}");
                }
            }

            var sectionSize = checked((uint)(writer.Position - dataStart));
            writer.PatchUInt32(sizeOffset, sectionSize);
        }

        return writer.ToArray();
    }

    private static void RequireLength<T>(T[]? values, int expected, string label)
    {
        if (values is null || values.Length != expected)
        {
            throw new InvalidDataException($"{label} must contain {expected} values");
        }
    }
}

public sealed class ScoFile
{
    public uint Magic { get; init; } = ScoFormat.Magic;
    public uint Version { get; init; }
    public List<MissionObject> MissionObjects { get; init; } = [];
    public AiMeshSection? AiMesh { get; init; }
    public TerrainSection? Terrain { get; init; }
    public ScoLayout Layout { get; init; } = new(0, 0, 0, 0, null, null, null, null, null, null);
}

public sealed record ScoLayout(
    long HeaderOffset,
    long HeaderSize,
    long MissionObjectsOffset,
    long MissionObjectsSize,
    long? AiMeshOffset,
    long? AiMeshSize,
    uint? AiMeshDeclaredSize,
    long? TerrainOffset,
    long? TerrainSize,
    uint? TerrainDeclaredSize);

public sealed class MissionObject
{
    public uint Type { get; set; }
    public uint Id { get; set; }
    public uint Garbage { get; set; }
    public float[] RotationMatrix { get; set; } = [1f, 0f, 0f, 0f, 1f, 0f, 0f, 0f, 1f];
    public float[] Position { get; set; } = [0f, 0f, 0f];
    public byte[] NameBytes { get; set; } = [];
    public string Name => Encoding.UTF8.GetString(NameBytes);
    public uint EntryNo { get; set; }
    public uint MenuEntryNo { get; set; }
    public float[] Scale { get; set; } = [1f, 1f, 1f];

    public static string TypeName(uint type) => type switch
    {
        0 => "prop",
        1 => "entry",
        2 => "item",
        3 => "unused",
        4 => "plant",
        5 => "passage",
        _ => $"unknown_{type}",
    };
}

public readonly record struct AiVertex(float X, float Y, float Z);

public sealed class AiEdge
{
    // Observed layout: [unknown0, vertexA, vertexB, unknown3, unknown4].
    // Native version 4 files store -1 in unknown0/3/4; all five fields are
    // preserved verbatim so repacking cannot silently normalize them.
    public int[] Fields { get; set; } = [-1, 0, 0, -1, -1];
}

public sealed class AiFace
{
    public uint[] VertexIndices { get; set; } = [];
    public uint[] EdgeIndices { get; set; } = [];
    public uint HasMore { get; set; }
    public uint AiMeshId { get; set; }
}

public sealed class AiMeshSection
{
    public uint DeclaredSectionSize { get; set; }
    public List<AiVertex> Vertices { get; init; } = [];
    public List<AiEdge> Edges { get; init; } = [];
    public List<AiFace> Faces { get; init; } = [];
}

public enum GroundElementKind
{
    Byte,
    Float32,
    UInt32,
}

public sealed class GroundLayer
{
    public int Index { get; set; }
    public byte[] NameBytes { get; set; } = [];
    public string Name => Encoding.UTF8.GetString(NameBytes);
    public uint Enabled { get; set; }
    public List<GroundLayerBlock> Blocks { get; init; } = [];

    public GroundElementKind ElementKind => ElementKindFor(NameBytes);

    public static GroundElementKind ElementKindFor(byte[] nameBytes)
    {
        if (nameBytes.AsSpan().SequenceEqual("ground_elevation"u8))
        {
            return GroundElementKind.Float32;
        }

        if (nameBytes.AsSpan().SequenceEqual("ground_leveling"u8))
        {
            return GroundElementKind.UInt32;
        }

        return GroundElementKind.Byte;
    }

    public static int ElementSize(byte[] nameBytes) => ElementKindFor(nameBytes) switch
    {
        GroundElementKind.Byte => 1,
        _ => 4,
    };
}

public sealed class GroundLayerBlock
{
    public uint ZeroRunLength { get; set; }
    public bool HasElements { get; set; }
    public uint ElementCount { get; set; }
    public byte[] ElementBytes { get; set; } = [];
}

public sealed class TerrainSection
{
    public uint DeclaredLayerCount { get; set; }
    public uint DeclaredSectionSize { get; set; }
    public uint Width { get; set; }
    public uint Height { get; set; }
    public List<GroundLayer> Layers { get; init; } = [];
}

internal ref struct ScoReader
{
    private readonly byte[] data;
    private int position;

    public ScoReader(byte[] data)
    {
        this.data = data;
        position = 0;
    }

    public int Position => position;
    public int Length => data.Length;

    public uint PeekUInt32()
    {
        Require(4);
        return BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(position, 4));
    }

    public uint ReadUInt32()
    {
        Require(4);
        var value = BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(position, 4));
        position += 4;
        return value;
    }

    public int ReadInt32()
    {
        Require(4);
        var value = BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(position, 4));
        position += 4;
        return value;
    }

    public float ReadSingle() => BitConverter.Int32BitsToSingle(ReadInt32());

    public float[] ReadSingles(int count)
    {
        var values = new float[count];
        for (var index = 0; index < count; index++)
        {
            values[index] = ReadSingle();
        }

        return values;
    }

    public uint[] ReadUInt32s(uint count)
    {
        if (count > int.MaxValue)
        {
            throw new InvalidDataException($"array length {count} is too large");
        }

        var values = new uint[(int)count];
        for (var index = 0; index < values.Length; index++)
        {
            values[index] = ReadUInt32();
        }

        return values;
    }

    public byte[] ReadBytes(uint count)
    {
        if (count > int.MaxValue)
        {
            throw new InvalidDataException($"byte length {count} is too large");
        }

        Require((int)count);
        var bytes = data.AsSpan(position, (int)count).ToArray();
        position += (int)count;
        return bytes;
    }

    private void Require(int count)
    {
        if (count < 0 || position > data.Length - count)
        {
            throw new EndOfStreamException($"unexpected end of SCO at offset {position}, need {count} bytes");
        }
    }
}

internal sealed class ScoWriter
{
    private readonly MemoryStream stream = new();

    public long Position => stream.Position;

    public void WriteUInt32(uint value)
    {
        Span<byte> buffer = stackalloc byte[4];
        BinaryPrimitives.WriteUInt32LittleEndian(buffer, value);
        stream.Write(buffer);
    }

    public void WriteInt32(int value)
    {
        Span<byte> buffer = stackalloc byte[4];
        BinaryPrimitives.WriteInt32LittleEndian(buffer, value);
        stream.Write(buffer);
    }

    public void WriteSingle(float value) => WriteInt32(BitConverter.SingleToInt32Bits(value));

    public void WriteSingles(ReadOnlySpan<float> values)
    {
        foreach (var value in values)
        {
            WriteSingle(value);
        }
    }

    public void WriteBytes(ReadOnlySpan<byte> bytes) => stream.Write(bytes);

    public void PatchUInt32(long offset, uint value)
    {
        var end = stream.Position;
        stream.Position = offset;
        WriteUInt32(value);
        stream.Position = end;
    }

    public byte[] ToArray() => stream.ToArray();
}
