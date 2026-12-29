using System.Buffers.Binary;
using System.Collections.Immutable;
using System.Security.Cryptography;
using System.Text;

namespace GodotMBToolset.MapCore;

public sealed record ResourceDiagnostic(string Code, string Message);

public static class ResourcePaths
{
    public static string? FindModuleRoot(string sourcePath)
    {
        try
        {
            var source = Path.GetFullPath(sourcePath);
            var sceneDir = Path.GetDirectoryName(source);
            if (sceneDir is null || !Path.GetFileName(sceneDir).Equals("SceneObj", StringComparison.OrdinalIgnoreCase))
                return null;
            var module = Path.GetDirectoryName(sceneDir);
            if (module is null || !File.Exists(Path.Combine(module, "module.ini"))) return null;
            return module;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return null;
        }
    }
}

public sealed record BrfTexRef(string Name, string? Path, string? RelativePath, string Status);

public sealed record BrfSubmeshView(
    string Name, string Material, string BrfFile, string BrfSha256, BrfTexRef? Texture,
    float[] Positions, int[] PositionIndices, float[] Normals, float[] Uvs, uint[] Colors, int[] Triangles,
    int VertexCount, int TriangleCount, ResourceDiagnostic? Diagnostic);

internal sealed record BrfMaterial(string Name, string Shader, string DiffuseA);

internal sealed class BrfMeshEntry
{
    public required string Name { get; init; }
    public required uint Flags { get; init; }
    public required string Material { get; init; }
    public required string FilePath { get; init; }
    public required string RelativePath { get; init; }
    public required int Offset { get; init; }
    public required int VertexCount { get; init; }
    public required int TriangleCount { get; init; }
}

public sealed class ResourceCatalog
{
    private const int MaxVertices = 65536;
    private const int MaxPositions = 65536;
    private const int MaxTriangles = 131072;
    private readonly string? moduleRoot;
    private readonly string? gameRoot;
    private readonly Dictionary<string, List<BrfMeshEntry>> groups = new(StringComparer.Ordinal);
    private readonly Dictionary<string, BrfMaterial> materials = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> sceneProps = new(StringComparer.Ordinal);
    private bool loaded;
    private ResourceDiagnostic? moduleProblem;
    private int scannedFiles;
    private int skippedFiles;

    public ResourceCatalog(string? moduleRoot)
    {
        this.moduleRoot = moduleRoot;
        if (moduleRoot is null)
        {
            moduleProblem = new("module_unavailable",
                "No source module directory was supplied; BRF resources cannot be resolved.");
            return;
        }
        try
        {
            var full = Path.GetFullPath(moduleRoot);
            if (!Directory.Exists(full) || !File.Exists(Path.Combine(full, "module.ini")))
            {
                moduleProblem = new("module_unavailable",
                    "The source module directory or its module.ini is not readable.");
                this.moduleRoot = null;
                return;
            }
            this.moduleRoot = full;
            var parent = Directory.GetParent(full);
            gameRoot = parent is not null && parent.Name.Equals("Modules", StringComparison.OrdinalIgnoreCase)
                && parent.Parent is not null
                ? parent.Parent.FullName
                : full;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            moduleProblem = new("module_unavailable", "The source module directory is not readable.");
            this.moduleRoot = null;
        }
    }

    internal ResourceDiagnostic? ModuleProblem
    {
        get { EnsureLoaded(); return moduleProblem; }
    }

    public int MeshGroupCount
    {
        get { EnsureLoaded(); return groups.Count; }
    }

    public int MaterialCount
    {
        get { EnsureLoaded(); return materials.Count; }
    }

    public int ScannedFiles
    {
        get { EnsureLoaded(); return scannedFiles; }
    }

    public int SkippedFiles
    {
        get { EnsureLoaded(); return skippedFiles; }
    }

    public ResourceDiagnostic? LoadModule()
    {
        EnsureLoaded();
        return moduleProblem;
    }

    private void EnsureLoaded()
    {
        if (loaded) return;
        loaded = true;
        if (moduleProblem is not null) return;
        try
        {
            LoadSceneProps();
            var files = new List<(string Full, string Relative)>();
            if (moduleRoot is not null && gameRoot is not null)
            {
                var moduleResources = Path.Combine(moduleRoot, "Resource");
                if (Directory.Exists(moduleResources))
                    foreach (var file in Directory.GetFiles(moduleResources, "*.brf").OrderBy(p => p, StringComparer.Ordinal))
                        files.Add((file, RelativeResourcePath(file)));
                var common = Path.Combine(gameRoot, "CommonRes");
                if (Directory.Exists(common))
                    foreach (var file in Directory.GetFiles(common, "*.brf").OrderBy(p => p, StringComparer.Ordinal))
                        files.Add((file, RelativeResourcePath(file)));
            }
            foreach (var (full, relative) in files)
            {
                try
                {
                    var bytes = File.ReadAllBytes(full);
                    var scan = BrfFormat.Scan(bytes, full, relative);
                    foreach (var material in scan.Materials) materials.TryAdd(material.Name, material);
                    foreach (var mesh in scan.Meshes)
                    {
                        var baseName = GroupOf(mesh.Name);
                        if (!groups.TryGetValue(baseName, out var list))
                        {
                            list = [];
                            groups[baseName] = list;
                        }
                        list.Add(mesh);
                    }
                    scannedFiles++;
                }
                catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException
                    or OverflowException or ArgumentException)
                {
                    skippedFiles++;
                }
            }
            foreach (var list in groups.Values)
                list.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            moduleProblem = new("module_unavailable", "The source module resources could not be read.");
        }
    }

    private void LoadSceneProps()
    {
        if (moduleRoot is null) return;
        var path = Path.Combine(moduleRoot, "scene_props.txt");
        if (!File.Exists(path)) return;
        foreach (var line in File.ReadLines(path))
        {
            var parts = line.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 4 && parts[0].StartsWith("spr_", StringComparison.Ordinal))
                sceneProps[parts[0]] = parts[3];
        }
    }

    public (string Status, string? MeshGroup, int SubmeshCount, ResourceDiagnostic? Diagnostic) Resolve(SceneObject obj)
    {
        EnsureLoaded();
        if (moduleProblem is not null)
            return ("unresolved", null, 0, moduleProblem);
        if (obj.Kind == ObjectKind.Entry)
            return ("unresolved", null, 0, new("entry_point_no_mesh",
                "Entry points are invisible spawn markers and have no BRF mesh."));
        if (obj.Kind is not (ObjectKind.Prop or ObjectKind.Plant))
            return ("unresolved", null, 0, new("unsupported_kind",
                $"{obj.Kind} objects do not map to a scene BRF mesh in this prototype."));
        if (string.IsNullOrWhiteSpace(obj.Name))
            return ("unresolved", null, 0, new("source_name_missing",
                "Scene object has no resource name."));
        string meshName;
        if (obj.Kind == ObjectKind.Prop)
        {
            if (!sceneProps.TryGetValue(obj.Name, out var mapped) || string.IsNullOrWhiteSpace(mapped))
                return ("unresolved", null, 0, new("scene_prop_not_found",
                    $"Scene prop '{obj.Name}' is not listed in scene_props.txt."));
            meshName = mapped;
        }
        else
        {
            meshName = obj.Name;
        }
        var group = FindGroup(meshName);
        if (group is null)
            return ("unresolved", null, 0, new("mesh_not_found",
                $"No BRF mesh group matches '{meshName}' for object '{obj.Name}'."));
        var entries = groups[group];
        long vertices = 0, triangles = 0;
        foreach (var entry in entries)
        {
            vertices += entry.VertexCount;
            triangles += entry.TriangleCount;
        }
        if (vertices > MaxVertices || triangles > MaxTriangles)
            return ("unresolved", group, entries.Count, new("mesh_exceeds_bounds",
                $"BRF mesh group '{group}' exceeds the bounded {MaxVertices}-vertex or {MaxTriangles}-triangle limit."));
        foreach (var entry in entries)
        {
            if (entry.Material.Length == 0 || !materials.TryGetValue(entry.Material, out var material))
                return ("unresolved", group, entries.Count, new("material_not_found",
                    $"Material '{entry.Material}' for mesh '{entry.Name}' is not defined by the module resources."));
            var texture = FindTexture(material.DiffuseA);
            if (texture.Status == "missing")
                return ("unresolved", group, entries.Count, new("texture_not_found",
                    $"Texture '{material.DiffuseA}' for material '{material.Name}' is missing from read-only module textures."));
            if (texture.Status == "invalid")
                return ("unresolved", group, entries.Count, new("texture_invalid",
                    $"Texture file for material '{material.Name}' is not a readable DDS."));
        }
        return ("resolved", group, entries.Count, null);
    }

    private string? FindGroup(string name)
    {
        if (groups.ContainsKey(name)) return name;
        // Plants commonly reference a family name; choose the first deterministic variant.
        foreach (var group in groups.Keys.OrderBy(k => k, StringComparer.Ordinal))
        {
            if (group.Length <= name.Length || !group.StartsWith(name, StringComparison.Ordinal)) continue;
            var suffix = group[name.Length..];
            if (IsVariantSuffix(suffix)) return group;
        }
        return null;
    }

    private static bool IsVariantSuffix(string suffix)
    {
        if (suffix.Length == 0) return false;
        if (suffix[0] == '_')
        {
            if (suffix.Length == 2 && char.IsAsciiLetterLower(suffix[1])) return true;
            return suffix.Length > 2 && char.IsAsciiLetterLower(suffix[1])
                && suffix[2..].All(char.IsAsciiDigit);
        }
        return suffix.All(char.IsAsciiDigit);
    }

    private BrfTexRef FindTexture(string diffuseName)
    {
        if (string.IsNullOrWhiteSpace(diffuseName) || diffuseName.Equals("none", StringComparison.OrdinalIgnoreCase))
            return new("", null, null, "none");
        if (diffuseName.Contains('/') || diffuseName.Contains('\\') || diffuseName.Contains("..", StringComparison.Ordinal))
            return new(diffuseName, null, null, "invalid");
        var fileName = diffuseName.EndsWith(".dds", StringComparison.OrdinalIgnoreCase)
            ? diffuseName
            : diffuseName + ".dds";
        if (moduleRoot is null || gameRoot is null) return new(diffuseName, null, null, "missing");
        var candidates = new[]
        {
            Path.Combine(moduleRoot, "Textures", fileName),
            Path.Combine(gameRoot, "Textures", fileName),
            Path.Combine(gameRoot, "TexturesHD", fileName),
        };
        foreach (var candidate in candidates)
        {
            if (!File.Exists(candidate)) continue;
            try
            {
                using var stream = File.OpenRead(candidate);
                Span<byte> magic = stackalloc byte[4];
                if (stream.Read(magic) != 4 || !magic.SequenceEqual("DDS "u8))
                    return new(diffuseName, candidate, RelativeResourcePath(candidate), "invalid");
                return new(diffuseName, candidate, RelativeResourcePath(candidate), "resolved");
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                return new(diffuseName, candidate, RelativeResourcePath(candidate), "invalid");
            }
        }
        return new(diffuseName, null, null, "missing");
    }

    private string RelativeResourcePath(string path)
    {
        var root = gameRoot ?? moduleRoot ?? ".";
        try { return Path.GetRelativePath(root, path).Replace('\\', '/'); }
        catch { return Path.GetFileName(path); }
    }

    private static string GroupOf(string meshName)
    {
        var dot = meshName.IndexOf('.');
        return dot > 0 ? meshName[..dot] : meshName;
    }

    public (ResourceMeshGroup? Result, ResourceDiagnostic? Problem) LoadGroup(string group)
    {
        EnsureLoaded();
        if (moduleProblem is not null) return (null, moduleProblem);
        if (!groups.TryGetValue(group, out var entries))
            return (null, new("unknown_mesh_group", $"Unknown BRF mesh group '{group}'."));
        long totalVertices = 0, totalTriangles = 0;
        foreach (var e in entries) { totalVertices += e.VertexCount; totalTriangles += e.TriangleCount; }
        if (totalVertices > MaxVertices || totalTriangles > MaxTriangles)
            return (null, new("mesh_exceeds_bounds",
                $"BRF mesh group '{group}' exceeds the bounded {MaxVertices}-vertex or {MaxTriangles}-triangle limit."));
        var submeshes = new List<BrfSubmeshView>();
        var fileCache = new Dictionary<string, (byte[] Bytes, string Sha)>(StringComparer.Ordinal);
        long groupPositions = 0;
        foreach (var entry in entries)
        {
            BrfMaterial? material = null;
            materials.TryGetValue(entry.Material, out material);
            BrfTexRef texture;
            ResourceDiagnostic? diagnostic = null;
            if (material is null)
            {
                texture = new("", null, null, "missing");
                diagnostic = new("material_not_found", $"Material '{entry.Material}' is not defined.");
            }
            else
            {
                texture = FindTexture(material.DiffuseA);
                if (texture.Status == "missing")
                    diagnostic = new("texture_not_found", $"Texture '{material.DiffuseA}' is missing.");
                if (texture.Status == "invalid")
                    diagnostic = new("texture_invalid", $"Texture '{material.DiffuseA}' is not a readable DDS.");
            }
            if (diagnostic is not null) return (null, diagnostic);
            try
            {
                if (!fileCache.TryGetValue(entry.FilePath, out var cached))
                {
                    var bytes = File.ReadAllBytes(entry.FilePath);
                    cached = (bytes, Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant());
                    fileCache[entry.FilePath] = cached;
                }
                var geometry = BrfFormat.ReadMesh(cached.Bytes, entry.Offset);
                if (geometry.PositionCount > MaxPositions || groupPositions + geometry.PositionCount > MaxPositions)
                    return (null, new("mesh_exceeds_bounds",
                        $"BRF mesh group '{group}' exceeds the bounded {MaxPositions}-position limit."));
                groupPositions += geometry.PositionCount;
                if (geometry.PositionCount * 3 != geometry.Positions.Length ||
                    geometry.VertexCount != geometry.PositionIndices.Length ||
                    geometry.VertexCount * 3 != geometry.Normals.Length ||
                    geometry.VertexCount * 2 != geometry.Uvs.Length ||
                    geometry.VertexCount != geometry.Colors.Length ||
                    geometry.TriangleCount * 3 != geometry.Triangles.Length)
                    throw new InvalidDataException("BRF mesh geometry arrays are inconsistent.");
                submeshes.Add(new BrfSubmeshView(entry.Name, entry.Material, entry.RelativePath, cached.Sha,
                    texture, geometry.Positions, geometry.PositionIndices, geometry.Normals, geometry.Uvs,
                    geometry.Colors, geometry.Triangles, geometry.VertexCount, geometry.TriangleCount, diagnostic));
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException
                or OverflowException or ArgumentException)
            {
                return (null, new("mesh_invalid", $"BRF mesh '{entry.Name}' could not be decoded."));
            }
        }
        return (new ResourceMeshGroup(group, submeshes, entries.Count), null);
    }
}

public sealed record ResourceMeshGroup(string Group, List<BrfSubmeshView> Submeshes, int MeshCount);

internal sealed class BrfScan
{
    internal List<BrfMaterial> Materials { get; } = [];
    internal List<BrfMeshEntry> Meshes { get; } = [];
}

internal sealed record BrfGeometry(
    int PositionCount, float[] Positions, int VertexCount, int[] PositionIndices,
    float[] Normals, float[] Uvs, uint[] Colors, int TriangleCount, int[] Triangles);

internal static class BrfFormat
{
    private sealed class Reader(byte[] data)
    {
        internal int Position;
        internal int Length => data.Length;

        private void Require(int count)
        {
            if (count < 0 || count > data.Length - Position)
                throw new InvalidDataException("BRF data ended unexpectedly.");
        }

        internal uint U32()
        {
            Require(4);
            var value = BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(Position, 4));
            Position += 4;
            return value;
        }

        internal int I32() => unchecked((int)U32());

        internal float F32()
        {
            Require(4);
            var value = BinaryPrimitives.ReadSingleLittleEndian(data.AsSpan(Position, 4));
            Position += 4;
            if (!float.IsFinite(value)) throw new InvalidDataException("Non-finite BRF float.");
            return value;
        }

        internal byte U8()
        {
            Require(1);
            return data[Position++];
        }

        internal void Skip(long count)
        {
            if (count < 0 || count > data.Length - Position)
                throw new InvalidDataException("BRF data ended unexpectedly.");
            Position += (int)count;
        }

        internal string Tag()
        {
            var length = U32();
            if (length > 256) throw new InvalidDataException("BRF tag is implausibly long.");
            Require((int)length);
            var text = Encoding.UTF8.GetString(data, Position, (int)length);
            Position += (int)length;
            return text;
        }

        internal int Count(int unit)
        {
            var count = U32();
            if (count > (uint)Math.Max(0, data.Length - Position) / (uint)Math.Max(1, unit))
                throw new InvalidDataException($"Implausible BRF count {count}.");
            return (int)count;
        }
    }

    internal static BrfScan Scan(byte[] data, string fullPath, string relativePath)
    {
        var result = new BrfScan();
        var reader = new Reader(data);
        var sawVersion = false;
        while (reader.Position < data.Length)
        {
            var tag = reader.Tag();
            switch (tag)
            {
                case "rfver ":
                    if (sawVersion || reader.U32() != 1)
                        throw new InvalidDataException("Unsupported BRF version.");
                    sawVersion = true;
                    break;
                case "texture":
                    SkipTextures(reader);
                    break;
                case "shader":
                    SkipShaders(reader);
                    break;
                case "material":
                    ReadMaterials(reader, result.Materials);
                    break;
                case "mesh":
                    ScanMeshes(reader, fullPath, relativePath, result.Meshes);
                    break;
                case "body":
                    SkipBodies(reader);
                    break;
                case "skeleton":
                    SkipSkeleton(reader);
                    break;
                case "skeleton_anim":
                    SkipSkeletonAnim(reader);
                    break;
                case "end":
                    if (reader.Position != data.Length) throw new InvalidDataException("Trailing bytes after BRF end.");
                    return result;
                default:
                    throw new InvalidDataException($"Unknown BRF chunk '{tag}'.");
            }
        }
        throw new InvalidDataException("BRF end chunk is missing.");
    }

    private static void SkipTextures(Reader r)
    {
        var count = r.Count(8);
        for (var i = 0; i < count; i++)
        {
            r.Tag();
            r.U32();
        }
    }

    private static void SkipShaders(Reader r)
    {
        var count = r.Count(8);
        for (var i = 0; i < count; i++)
        {
            r.Tag();
            r.U32();
            r.U32();
            r.Tag();
            var alt = r.Count(4);
            for (var a = 0; a < alt; a++) r.Tag();
            var entries = r.Count(16);
            r.Skip((long)entries * 16);
        }
    }

    private static void ReadMaterials(Reader r, List<BrfMaterial> output)
    {
        var count = r.Count(50);
        for (var i = 0; i < count; i++)
        {
            var name = r.Tag();
            r.U32();
            var shader = r.Tag();
            var diffuse = r.Tag();
            r.Tag();
            r.Tag();
            r.Tag();
            r.Tag();
            r.F32();
            r.Skip(12);
            output.Add(new BrfMaterial(name, shader, diffuse));
        }
    }

    private static void ScanMeshes(Reader r, string fullPath, string relativePath, List<BrfMeshEntry> output)
    {
        var count = r.Count(40);
        for (var i = 0; i < count; i++)
        {
            var offset = r.Position;
            var name = r.Tag();
            var flags = r.U32();
            var material = r.Tag();
            var positions = r.Count(12);
            r.Skip((long)positions * 12);
            var bones = r.Count(8);
            for (var b = 0; b < bones; b++)
            {
                r.U32();
                var influences = r.Count(8);
                r.Skip((long)influences * 8);
            }
            var frames = r.Count(8);
            for (var f = 0; f < frames; f++)
            {
                r.U32();
                var framePos = r.Count(12);
                r.Skip((long)framePos * 12);
                var frameNrm = r.Count(12);
                r.Skip((long)frameNrm * 12);
            }
            var vertexCount = r.Count(MinVertexSize(flags));
            r.Skip((long)vertexCount * MinVertexSize(flags));
            var triangleCount = r.Count(12);
            r.Skip((long)triangleCount * 12);
            if (vertexCount > 65536 || triangleCount > 131072)
                throw new InvalidDataException("BRF mesh exceeds bounded scan limits.");
            output.Add(new BrfMeshEntry
            {
                Name = name, Flags = flags, Material = material, FilePath = fullPath,
                RelativePath = relativePath, Offset = offset, VertexCount = vertexCount,
                TriangleCount = triangleCount,
            });
        }
    }

    private static int MinVertexSize(uint flags)
    {
        var wbModel = (flags & 0x20000u) != 0;
        var tangent = (flags & 0x10000u) != 0;
        return 20 + (wbModel ? (tangent ? 13 + 8 : 8) : 16);
    }

    private static void SkipBodies(Reader r)
    {
        var count = r.Count(8);
        for (var i = 0; i < count; i++)
        {
            r.Tag();
            SkipBodyType(r);
        }
    }

    private static void SkipBodyType(Reader r)
    {
        var type = r.Tag().ToLowerInvariant();
        switch (type)
        {
            case "composite":
                var count = r.Count(8);
                for (var i = 0; i < count; i++) SkipBodyType(r);
                break;
            case "sphere":
                r.Skip(16);
                r.U32();
                break;
            case "capsule":
                r.Skip(28);
                r.U32();
                break;
            case "face":
                var vertices = r.Count(12);
                r.Skip((long)vertices * 12);
                r.U32();
                break;
            case "manifold":
                var mv = r.Count(12);
                r.Skip((long)mv * 12);
                var polys = r.Count(8);
                for (var p = 0; p < polys; p++)
                {
                    r.I32();
                    r.U32();
                    var pv = r.Count(4);
                    r.Skip((long)pv * 4);
                }
                break;
            default:
                throw new InvalidDataException($"Unknown BRF body type '{type}'.");
        }
    }

    private static void SkipSkeleton(Reader r)
    {
        var count = r.Count(8);
        for (var i = 0; i < count; i++)
        {
            r.Tag();
            var bones = r.Count(16);
            for (var b = 0; b < bones; b++)
            {
                r.I32();
                r.Tag();
                r.I32();
                r.Skip(48);
            }
        }
    }

    private static void SkipSkeletonAnim(Reader r)
    {
        var count = r.Count(8);
        for (var i = 0; i < count; i++)
        {
            r.Tag();
            var bones = r.Count(8);
            for (var b = 0; b < bones; b++)
            {
                var frames = r.Count(20);
                r.Skip((long)frames * 20);
            }
            var rootFrames = r.Count(16);
            r.Skip((long)rootFrames * 16);
        }
    }

    internal static BrfGeometry ReadMesh(byte[] data, int offset)
    {
        var r = new Reader(data) { Position = offset };
        var name = r.Tag();
        _ = name;
        var flags = r.U32();
        _ = r.Tag();
        var posCount = r.Count(12);
        var positions = new float[posCount * 3];
        for (var i = 0; i < positions.Length; i++) positions[i] = r.F32();
        var boneCount = r.Count(8);
        for (var b = 0; b < boneCount; b++)
        {
            r.U32();
            var influences = r.Count(8);
            r.Skip((long)influences * 8);
        }
        var extraFrames = r.Count(8);
        for (var f = 0; f < extraFrames; f++)
        {
            r.U32();
            var framePos = r.Count(12);
            r.Skip((long)framePos * 12);
            var frameNrm = r.Count(12);
            r.Skip((long)frameNrm * 12);
        }
        var vertexCount = r.Count(MinVertexSize(flags));
        if (vertexCount > 65536 || posCount > 65536)
            throw new InvalidDataException("BRF mesh exceeds bounded geometry limits.");
        var wbModel = (flags & 0x20000u) != 0;
        var tangent = (flags & 0x10000u) != 0;
        var positionIndices = new int[vertexCount];
        var normals = new float[vertexCount * 3];
        var uvs = new float[vertexCount * 2];
        var colors = new uint[vertexCount];
        for (var v = 0; v < vertexCount; v++)
        {
            var index = r.I32();
            if (index < 0 || index >= posCount) throw new InvalidDataException("BRF vertex position index is invalid.");
            positionIndices[v] = index;
            colors[v] = r.U32();
            normals[v * 3] = r.F32();
            normals[v * 3 + 1] = r.F32();
            normals[v * 3 + 2] = r.F32();
            if (!wbModel)
            {
                uvs[v * 2] = r.F32();
                uvs[v * 2 + 1] = r.F32();
                r.Skip(8);
            }
            else
            {
                if (tangent)
                {
                    r.Skip(12);
                    r.U8();
                }
                uvs[v * 2] = r.F32();
                uvs[v * 2 + 1] = r.F32();
            }
        }
        var triangleCount = r.Count(12);
        if (triangleCount > 131072) throw new InvalidDataException("BRF mesh exceeds triangle bounds.");
        var triangles = new int[triangleCount * 3];
        for (var t = 0; t < triangleCount; t++)
        {
            for (var k = 0; k < 3; k++)
            {
                var index = r.I32();
                if (index < 0 || index >= vertexCount) throw new InvalidDataException("BRF triangle index is invalid.");
                triangles[t * 3 + k] = index;
            }
        }
        return new BrfGeometry(posCount, positions, vertexCount, positionIndices, normals, uvs, colors, triangleCount, triangles);
    }
}
