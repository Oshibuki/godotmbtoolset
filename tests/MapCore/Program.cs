using System.Buffers.Binary;
using System.Collections.Immutable;
using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.Runtime.CompilerServices;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;
using GodotMBToolset.MapCore;

if (args is ["--interrupt"])
{
    var editing = MapProject.Open("primary");
    var prop = editing.Read().Objects.First(o => o.Kind == ObjectKind.Prop);
    using var interrupted = editing.Begin(0);
    interrupted.PreviewMove(prop.Id, Shift(prop, 0.125));
    var checkpoint = interrupted.Savepoint();
    interrupted.PreviewMove(prop.Id, Shift(prop, 1));
    Console.WriteLine(checkpoint);
    Console.Out.Flush();
    Environment.Exit(73); // No Dispose or rollback.
}

var input = args.Single();
var source = File.ReadAllBytes(input);
var sourceSha256 = Digest(source);
Check(sourceSha256 == "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f");
var project = MapProject.Import("primary", input);
var original = project.Read();
var props = original.Objects.Where(o => o.Kind == ObjectKind.Prop).ToArray();
var first = props.First();
var second = props[1];
var ids = original.Objects.Select(o => o.Id).ToArray();
Check(original.Revision == 0 && original.Objects.Length == 624 && props.Length == 212);
Check(original.Objects.Count(o => o.Kind == ObjectKind.Entry) == 89);
Check(original.Terrain == new TerrainSummary(101, 101, 13));
var terrain = project.ReadTerrain(0);
Check(terrain.Available && terrain.Status == "available" && terrain.Diagnostic is null);
Check(terrain.Width == 101 && terrain.Height == 101 && terrain.TotalCells == 10201);
Check(terrain.Layers.Length == 13 && terrain.Layers.Count(l => l.Enabled) == 8);
Check(terrain.Layers.Where(l => l.Kind == "material" && l.Enabled).Select(l => l.Name)
    .SequenceEqual(new[] { "gray_stone", "turf", "steppe", "forest", "village", "path" }));
Check(terrain.Elevation == new TerrainElevation(-1.0369327068328857, 18.92206573486328, 5088));
Check(terrain.Cells.Length == 10201);
Check(Math.Abs(terrain.Cells[755].Elevation - 18.92206573486328) < 1e-12);
Check(Math.Abs(terrain.Cells[5914].Elevation + 1.0369327068328857) < 1e-12);
Check(terrain.Cells[767].Materials.SequenceEqual(new[] { new TerrainMaterial(2, 86) }));
Check(terrain.Cells[1758].Leveling == 15658734u && terrain.Cells[1758].Materials.IsEmpty);
Check(terrain.Cells[2081].Materials.SequenceEqual(new[]
    { new TerrainMaterial(2, 255), new TerrainMaterial(7, 255), new TerrainMaterial(9, 255) }));
Check(terrain.Cells.Count(c => !c.Materials.IsEmpty) == 869);
Check(terrain.Cells.Count(c => c.Leveling != 0) == 11);
Throws<StaleRevisionException>(() => project.ReadTerrain(1));
Check(original.AiMesh == new AiMeshSummary(1110, 2126, 987));
Check(!ids.Contains(Guid.Empty) && ids.Distinct().Count() == ids.Length);
Check(props.Select(o => o.NativeId).Distinct().Count() < props.Length);
Check(project.ReadJournal().IsEmpty && project.Serialize(0).SequenceEqual(source));
Check(File.GetAttributes("primary/source.sco").HasFlag(FileAttributes.ReadOnly));
Throws<IOException>(() => MapProject.Import("primary", input));
var returned = project.Serialize(0);
returned[0] ^= 1;
Check(project.Serialize(0).SequenceEqual(source));
var journal = File.ReadAllBytes("primary/journal.json");
Throws<StaleRevisionException>(() => project.Begin(1));
Throws<InvalidOperationException>(() => project.Undo(0));
using (var tx = project.Begin(0))
{
    Throws<KeyNotFoundException>(() => tx.PreviewMove(Guid.NewGuid(), first.Position));
    Throws<InvalidOperationException>(() => tx.PreviewMove(
        original.Objects.First(o => o.Kind == ObjectKind.Entry).Id, first.Position));
    foreach (var invalid in new[] { double.NaN, double.PositiveInfinity, double.MaxValue })
        Throws<ArgumentOutOfRangeException>(() => tx.PreviewMove(first.Id, new(invalid, 1, 2)));
    tx.PreviewMove(first.Id, first.Position);
    Throws<InvalidOperationException>(() => tx.Commit());
    var preview = tx.PreviewMove(first.Id, Shift(first, 0.125));
    Check(preview.Revision == 0 && preview.ContentHash != original.ContentHash);
    Check(project.Read().ContentHash == original.ContentHash && project.ReadJournal().IsEmpty);
    Check(File.ReadAllBytes("primary/journal.json").SequenceEqual(journal));
    var a = tx.Savepoint();
    tx.PreviewMove(second.Id, Shift(second, 1));
    var b = tx.Savepoint();
    tx.PreviewMove(first.Id, Shift(first, 2));
    using var other = project.Begin(0);
    Throws<InvalidOperationException>(() => other.RollbackTo(a));
    Check(tx.RollbackTo(a).ContentHash == preview.ContentHash);
    Throws<KeyNotFoundException>(() => tx.RollbackTo(b));
    tx.Rollback();
    Throws<ObjectDisposedException>(() => tx.Commit());
    Throws<KeyNotFoundException>(() => project.Resume(a, 0));
}
Check(File.ReadAllBytes("primary/journal.json").SequenceEqual(journal));

var child = new ProcessStartInfo(Environment.ProcessPath!)
{
    ArgumentList = { Assembly.GetExecutingAssembly().Location, "--interrupt" },
    UseShellExecute = false,
    RedirectStandardOutput = true
};
using var process = Process.Start(child)!;
Check(process.WaitForExit(30000) && process.ExitCode == 73);
var saved = Guid.Parse(process.StandardOutput.ReadToEnd());
var reopened = MapProject.Open("primary");
Check(reopened.Read().ContentHash == original.ContentHash && reopened.ReadJournal().IsEmpty);
Check(reopened.Read().Objects.Select(o => o.Id).SequenceEqual(ids));
using var resumed = reopened.Resume(saved, 0);
Check(resumed.Candidate.Objects.Single(o => o.Id == first.Id).Position == Shift(first, 0.125));
using var loser = project.Begin(0);
loser.PreviewMove(second.Id, Shift(second, 2));
var beforeFailure = File.ReadAllBytes("primary/journal.json");
Directory.CreateDirectory("primary/journal.next");
Throws<UnauthorizedAccessException>(() => resumed.Commit());
Check(beforeFailure.SequenceEqual(File.ReadAllBytes("primary/journal.json")));
Check(MapProject.Open("primary").Read().ContentHash == original.ContentHash);
Directory.Delete("primary/journal.next");
File.WriteAllText("primary/journal.next", "interrupted write");
Check(MapProject.Open("primary").Read().Revision == 0);
var one = resumed.Commit();
Throws<ObjectDisposedException>(() => resumed.Commit());
Throws<StaleRevisionException>(() => loser.Commit());
Throws<StaleRevisionException>(() => loser.PreviewMove(first.Id, first.Position));
Throws<StaleRevisionException>(() => project.Undo(0));
Throws<StaleRevisionException>(() => project.Serialize(0));
Throws<KeyNotFoundException>(() => project.Resume(saved, 1));
Check(one.Revision == 1 && one.ContentHash == resumed.Candidate.ContentHash);
Check(project.Read().ContentHash == one.ContentHash && project.ReadJournal().Length == 1);
Check(project.Validate(1) == new SceneValidation(true, false));
var moved = project.Serialize(1);
var decoded = ScoFormat.Parse(moved);
var slot = Array.IndexOf(ids, first.Id);
Check(decoded.MissionObjects[slot].Position[0] == (float)Shift(first, 0.125).X);
decoded.MissionObjects[slot].Position[0] = (float)first.Position.X;
Check(ScoFormat.Serialize(decoded).SequenceEqual(source));

using var batch = MapProject.Open("primary").Begin(1);
batch.PreviewMove(first.Id, Shift(first, 1));
batch.PreviewMove(first.Id, Shift(first, 0.1));
batch.PreviewMove(second.Id, Shift(second, 1));
var two = batch.Commit();
Check(two.Revision == 2 && two.ContentHash != one.ContentHash);
Check(project.Read().Objects.Single(o => o.Id == first.Id).Position == Shift(first, 0.1));
Check(one.Objects.Single(o => o.Id == first.Id).Position == Shift(first, 0.125));
Check(original.Objects.Single(o => o.Id == first.Id).Position == first.Position);
var three = MapProject.Open("primary").Undo(2);
Check(three.Revision == 3 && three.ContentHash == one.ContentHash);
Check(project.Serialize(3).SequenceEqual(moved));
var four = MapProject.Open("primary").Undo(3);
Check(four.Revision == 4 && four.ContentHash == original.ContentHash);
Throws<InvalidOperationException>(() => project.Undo(4));
Throws<StaleRevisionException>(() => project.Begin(0));
var final = MapProject.Open("primary");
Check(final.Serialize(4).SequenceEqual(source) && final.Validate(4) == new SceneValidation(false, false));
Check(final.Read().Objects.Select(o => o.Id).SequenceEqual(ids));
Check(final.ReadJournal().Select(e => e.UndoOf).SequenceEqual(new long?[] { null, null, 2, 1 }));
Check(File.ReadAllBytes(input).SequenceEqual(source) && File.ReadAllBytes("primary/source.sco").SequenceEqual(source));

// Bounded revision-aware change list read: each journal entry reports moved stable IDs with before/after positions.
var history = final.ReadHistory(4);
Check(history.Length == 4);
Check(history[0].Revision == 1 && history[0].UndoOf is null && history[0].Moves.Length == 1
    && history[0].Moves[0].ObjectId == first.Id && history[0].Moves[0].Before == first.Position
    && history[0].Moves[0].After == Shift(first, 0.125));
Check(history[1].Revision == 2 && history[1].Moves.Length == 3
    && history[1].Moves.Any(m => m.ObjectId == first.Id && m.After == Shift(first, 0.1))
    && history[1].Moves.Any(m => m.ObjectId == second.Id && m.Before == second.Position && m.After == Shift(second, 1)));
Check(history[2].Revision == 3 && history[2].UndoOf == 2 && history[2].Moves.Length == 3
    && history[2].Moves.Any(m => m.ObjectId == first.Id && m.Before == Shift(first, 0.1) && m.After == Shift(first, 1))
    && history[2].Moves.Any(m => m.ObjectId == second.Id && m.Before == Shift(second, 1) && m.After == second.Position));
Check(history[3].Revision == 4 && history[3].UndoOf == 1 && history[3].Moves.Length == 1
    && history[3].Moves[0].ObjectId == first.Id && history[3].Moves[0].Before == Shift(first, 0.125)
    && history[3].Moves[0].After == first.Position);
Throws<StaleRevisionException>(() => final.ReadHistory(4, revision: 5));
var limited = final.ReadHistory(4, limit: 2);
Check(limited.Length == 2 && limited[0].Revision == 1 && limited[1].Revision == 2);

var unusual = ScoFormat.Parse(source);
unusual.AiMesh!.Edges[0].Fields[3] = 42;
var variant = ScoFormat.Serialize(unusual);
File.WriteAllBytes("variant.sco", variant);
var guarded = MapProject.Import("guarded", "variant.sco");
File.Delete("variant.sco");
Check(guarded.Serialize(0).SequenceEqual(variant));
var variantProp = guarded.Read().Objects.First(o => o.Kind == ObjectKind.Prop);
using var risky = guarded.Begin(0);
Check(!risky.PreviewMove(variantProp.Id, Shift(variantProp, 1)).Validation.CanExport);
risky.Commit();
Check(guarded.Validate(1).UnknownBytesAtRisk);
Throws<ExportBlockedException>(() => MapProject.Open("guarded").Serialize(1));
guarded.Undo(1);
Check(guarded.Serialize(2).SequenceEqual(variant));

CheckWriterRace(input, original.ContentHash);
CheckIntegrity();
CheckDuplicateProps();
CheckTerrainFixtures();
CheckResourceCatalog();

Console.WriteLine(JsonSerializer.Serialize(new
{
    schemaVersion = 1,
    issue = 11,
    command = "bash tests/MapCore/run.sh",
    sdk = "8.0.428",
    input = "Native/scn_multi_scene_1.sco",
    sourceSha256,
    objects = ids.Length,
    uniqueStableIds = ids.Distinct().Count(),
    terrain = new
    {
        available = terrain.Available, width = terrain.Width, height = terrain.Height,
        layers = terrain.Layers.Length, enabledLayers = terrain.Layers.Count(l => l.Enabled),
        elevation = terrain.Elevation is null ? null : new
        {
            min = terrain.Elevation.Min, max = terrain.Elevation.Max,
            nonZeroCount = terrain.Elevation.NonZeroCount
        },
        materialCells = terrain.Cells.Count(c => !c.Materials.IsEmpty),
        levelingCells = terrain.Cells.Count(c => c.Leveling != 0)
    },
    movedSha256 = Digest(moved),
    restoredSha256 = Digest(final.Serialize(4)),
    journal = final.ReadJournal().Select(e => new
    {
        revision = e.Revision, undoOf = e.UndoOf, moves = e.Moves.Length,
        beforeHash = e.BeforeHash, afterHash = e.AfterHash
    }),
    verified = new[]
    {
        "read-only preview", "invalid moves", "savepoint rollback", "full rollback",
        "process exit and resume", "failed publication", "stale writes", "persistent IDs",
        "repeated and grouped moves", "LIFO undo", "unknown-byte guard",
        "concurrent writers", "savepoint ownership", "corrupt project rejection", "duplicate props",
        "same-revision content conflict", "terrain heightfield decode", "missing and incompatible terrain fixtures",
        "BRF resource catalog resolution, mesh geometry and machine-readable diagnostics"
    },
    acceptanceGates = "G1-G5 NOT VERIFIED"
}, new JsonSerializerOptions { WriteIndented = true }));

// Redo re-applies the head undo's target commit as a new monotonic commit (ADR 0007).
var five = MapProject.Open("primary").Redo(4);
Check(five.Revision == 5 && five.ContentHash == one.ContentHash);
Check(five.Objects.Single(o => o.Id == first.Id).Position == Shift(first, 0.125));
Throws<InvalidOperationException>(() => MapProject.Open("primary").Redo(5));  // head is now a commit, nothing to redo.
var six = MapProject.Open("primary").Undo(5);
Check(six.Revision == 6 && six.ContentHash == four.ContentHash);
var seven = MapProject.Open("primary").Redo(6);
Check(seven.Revision == 7 && seven.ContentHash == one.ContentHash);
var sevenHistory = MapProject.Open("primary").ReadHistory(7);
Check(sevenHistory.Length == 7 && sevenHistory[^1].Revision == 7 && sevenHistory[^1].UndoOf is null);

// Object duplicate (add) and delete through MapCore.
var preCount = final.Read().Objects.Length;
var propForDup = final.Read().Objects.First(o => o.Kind == ObjectKind.Prop);
var dupId = Guid.NewGuid();
var nativeId = unchecked((uint)dupId.GetHashCode());
var added = final.AddObject(7, new ObjectAdd(dupId, ObjectKind.Prop, nativeId, propForDup.Name + "_copy",
    propForDup.EntryNo, propForDup.MenuEntryNo,
    new NativePosition(propForDup.Position.X + 1, propForDup.Position.Y, propForDup.Position.Z),
    propForDup.Rotation.ToArray(), propForDup.Scale.ToArray()));
Check(added.Revision == 8 && added.Objects.Length == preCount + 1);
Check(added.Objects.First(o => o.Id == dupId).Name == propForDup.Name + "_copy");
var deleted = final.RemoveObject(8, new ObjectRemove(dupId));
Check(deleted.Revision == 9 && deleted.Objects.Length == preCount);
Throws<InvalidOperationException>(() => final.DeleteObject(9, final.Read().Objects.First(o => o.Kind == ObjectKind.Entry).Id));

static void CheckWriterRace(string input, string expectedHash)
{
    var a = MapProject.Import("race", input);
    var b = MapProject.Open("race");
    var prop = a.Read().Objects.First(o => o.Kind == ObjectKind.Prop);
    using var left = a.Begin(0);
    using var abandoned = b.Begin(0);
    left.PreviewMove(prop.Id, Shift(prop, 1));
    abandoned.PreviewMove(prop.Id, Shift(prop, 2));
    var leftPoint = left.Savepoint();
    var rightPoint = abandoned.Savepoint();
    using var right = b.Resume(rightPoint, 0);
    Throws<InvalidOperationException>(() => abandoned.Commit());
    abandoned.Rollback();
    left.RollbackTo(leftPoint);
    using var ready = new Barrier(2);
    Task<bool> Race(SceneTransaction tx) => Task.Run(() =>
    {
        Check(ready.SignalAndWait(TimeSpan.FromSeconds(10)));
        try { tx.Commit(); return true; }
        catch (StaleRevisionException) { return false; }
        catch (IOException) { return false; }
    });
    var winners = Task.WhenAll(Race(left), Race(right)).GetAwaiter().GetResult();
    Check(winners[0] != winners[1]);
    var winner = winners[0] ? left : right;
    var loser = winners[0] ? right : left;
    Check(a.ReadJournal().Length == 1 && b.Read().ContentHash == winner.Candidate.ContentHash);
    Throws<StaleRevisionException>(() => loser.Commit());
    Check(a.Undo(1).ContentHash == expectedHash);
    Throws<StaleRevisionException>(() => loser.Commit());
    using var next = b.Begin(2);
    next.PreviewMove(prop.Id, Shift(prop, 3));
    Check(next.Commit().Revision == 3 && a.Undo(3).ContentHash == expectedHash);
    Throws<InvalidOperationException>(() => b.Undo(4));
}


static void CheckResourceCatalog()
{
    var root = Path.Combine(Path.GetTempPath(), "mapcore-brf-fixture-" + Guid.NewGuid().ToString("N"));
    Directory.CreateDirectory(Path.Combine(root, "CommonRes"));
    Directory.CreateDirectory(Path.Combine(root, "Textures"));
    Directory.CreateDirectory(Path.Combine(root, "Resource"));
    File.WriteAllText(Path.Combine(root, "module.ini"), "scan_module_textures = 0\n");
    File.WriteAllText(Path.Combine(root, "scene_props.txt"), string.Join("\n",
        "spr_test_prop 0 0 test_prop bo_test 0",
        "spr_broken_prop 0 0 broken_prop bo_broken 0",
        "spr_no_tex_prop 0 0 no_tex_prop bo_no_tex 0",
        "spr_missing_prop 0 0 missing_mesh bo_missing 0") + "\n");
    File.WriteAllBytes(Path.Combine(root, "Textures", "test_tex.dds"), "DDS "u8.ToArray().Concat(new byte[] { 0, 0, 0, 0 }).ToArray());
    File.WriteAllBytes(Path.Combine(root, "CommonRes", "fixture.brf"), BuildResourceBrf());
    try
    {
        var catalog = new ResourceCatalog(root);
        Check(catalog.ScannedFiles == 1 && catalog.SkippedFiles == 0);
        Check(catalog.MeshGroupCount == 3 && catalog.MaterialCount == 2);
        Check(catalog.LoadModule() is null);
        var rotation = ImmutableArray.Create(1d, 0d, 0d, 0d, 1d, 0d, 0d, 0d, 1d);
        var scale = ImmutableArray.Create(1d, 1d, 1d);
        SceneObject Obj(ObjectKind kind, string name) => new(Guid.NewGuid(), kind, 0, name, 0, 0,
            new NativePosition(1, 2, 3), rotation, scale);

        var prop = catalog.Resolve(Obj(ObjectKind.Prop, "spr_test_prop"));
        Check(prop.Status == "resolved" && prop.MeshGroup == "test_prop" && prop.SubmeshCount == 2 && prop.Diagnostic is null);
        var plant = catalog.Resolve(Obj(ObjectKind.Plant, "test_prop"));
        Check(plant.Status == "resolved" && plant.MeshGroup == "test_prop");
        var broken = catalog.Resolve(Obj(ObjectKind.Prop, "spr_broken_prop"));
        Check(broken.Status == "unresolved" && broken.Diagnostic?.Code == "material_not_found");
        var noTex = catalog.Resolve(Obj(ObjectKind.Prop, "spr_no_tex_prop"));
        Check(noTex.Status == "unresolved" && noTex.Diagnostic?.Code == "texture_not_found");
        var missing = catalog.Resolve(Obj(ObjectKind.Plant, "small_missing"));
        Check(missing.Status == "unresolved" && missing.Diagnostic?.Code == "mesh_not_found");
        var entry = catalog.Resolve(Obj(ObjectKind.Entry, ""));
        Check(entry.Status == "unresolved" && entry.Diagnostic?.Code == "entry_point_no_mesh");
        var unknownProp = catalog.Resolve(Obj(ObjectKind.Prop, "spr_unknown"));
        Check(unknownProp.Status == "unresolved" && unknownProp.Diagnostic?.Code == "scene_prop_not_found");
        var unavailable = new ResourceCatalog(null).Resolve(Obj(ObjectKind.Prop, "spr_test_prop"));
        Check(unavailable.Status == "unresolved" && unavailable.Diagnostic?.Code == "module_unavailable");

        var (model, problem) = catalog.LoadGroup("test_prop");
        Check(problem is null && model is not null && model.Submeshes.Count == 2);
        var submesh = model!.Submeshes[0];
        Check(submesh.Name == "test_prop" && submesh.Material == "test_mat");
        Check(submesh.Positions.Length == 9 && submesh.PositionIndices.Length == 3);
        Check(submesh.Normals.Length == 9 && submesh.Uvs.Length == 6 && submesh.Colors.Length == 3);
        Check(submesh.Triangles.Length == 3 && submesh.VertexCount == 3 && submesh.TriangleCount == 1);
        Check(submesh.BrfFile == "CommonRes/fixture.brf" && submesh.BrfSha256.Length == 64);
        Check(submesh.Texture?.Status == "resolved" && submesh.Texture.RelativePath == "Textures/test_tex.dds");
        Check(File.Exists(submesh.Texture!.Path));
        Check(catalog.LoadGroup("broken_prop").Problem?.Code == "material_not_found");
        Check(catalog.LoadGroup("no_tex_prop").Problem?.Code == "texture_not_found");
        Check(catalog.LoadGroup("missing_group").Problem?.Code == "unknown_mesh_group");
    }
    finally
    {
        try { Directory.Delete(root, recursive: true); } catch (IOException) { }
    }
}

static byte[] BuildResourceBrf()
{
    using var stream = new MemoryStream();
    using var writer = new BinaryWriter(stream, Encoding.UTF8, leaveOpen: true);
    void Tag(string value)
    {
        var bytes = Encoding.UTF8.GetBytes(value);
        writer.Write((uint)bytes.Length);
        writer.Write(bytes);
    }
    void Material(string name, string diffuse)
    {
        Tag(name);
        writer.Write(0u);
        Tag("test_shader");
        Tag(diffuse);
        Tag("");
        Tag("");
        Tag("");
        Tag("");
        writer.Write(1f);
        writer.Write(1f);
        writer.Write(1f);
        writer.Write(1f);
    }
    void Mesh(string name, string material)
    {
        Tag(name);
        writer.Write(0u); // Legacy vertex layout.
        Tag(material);
        writer.Write(3u);
        foreach (var position in new[] { (0f, 0f, 0f), (1f, 0f, 0f), (0f, 0f, 1f) })
        {
            writer.Write(position.Item1);
            writer.Write(position.Item2);
            writer.Write(position.Item3);
        }
        writer.Write(0u); // bones
        writer.Write(0u); // extra frames
        writer.Write(3u); // vertices
        for (var index = 0; index < 3; index++)
        {
            writer.Write(index);
            writer.Write(0xffffffffu);
            writer.Write(0f);
            writer.Write(0f);
            writer.Write(1f);
            writer.Write(index == 1 ? 1f : 0f);
            writer.Write(index == 2 ? 1f : 0f);
            writer.Write(0f);
            writer.Write(0f);
        }
        writer.Write(1u); // one triangle
        writer.Write(0);
        writer.Write(1);
        writer.Write(2);
    }

    Tag("rfver ");
    writer.Write(1u);
    Tag("texture");
    writer.Write(1u);
    Tag("test_tex.dds");
    writer.Write(0u);
    Tag("material");
    writer.Write(2u);
    Material("test_mat", "test_tex");
    Material("missing_tex_mat", "missing_tex");
    Tag("mesh");
    writer.Write(4u);
    Mesh("test_prop.1", "test_mat");
    Mesh("test_prop", "test_mat");
    Mesh("broken_prop", "missing_mat");
    Mesh("no_tex_prop", "missing_tex_mat");
    Tag("end");
    writer.Flush();
    return stream.ToArray();
}

static void CheckIntegrity()
{
    var ledger = JsonNode.Parse(File.ReadAllBytes("race/journal.json"))!;
    ledger["Entries"]![0]!["AfterHash"] = "damaged";
    File.WriteAllText("race/journal.json", ledger.ToJsonString());
    Throws<InvalidDataException>(() => MapProject.Open("race"));
    var metadata = JsonNode.Parse(File.ReadAllBytes("guarded/project.json"))!;
    metadata["ObjectIds"]![0] = Guid.NewGuid();
    File.WriteAllText("guarded/project.json", metadata.ToJsonString());
    Throws<InvalidDataException>(() => MapProject.Open("guarded"));
}

static void CheckDuplicateProps()
{
    var file = new ScoFile
    {
        Version = 2,
        MissionObjects =
        [
            new() { Id = 7, Garbage = 1234, NameBytes = [0xff] },
            new() { Id = 7, Garbage = 1234, NameBytes = [0xff] }
        ]
    };
    File.WriteAllBytes("pair.sco", ScoFormat.Serialize(file));
    var project = MapProject.Import("pair", "pair.sco");
    var atZero = File.ReadAllBytes("pair/journal.json");
    var pair = project.Read().Objects;
    Check(pair[0].Id != pair[1].Id);
    using var tx = project.Begin(0);
    tx.PreviewMove(pair[1].Id, new(1, 2, 3));
    tx.Commit();
    file.MissionObjects[1].Position = [1, 2, 3];
    var reopened = MapProject.Open("pair");
    Check(reopened.Serialize(1).SequenceEqual(ScoFormat.Serialize(file)));
    var after = reopened.Read().Objects;
    Check(after[0].Id == pair[0].Id && after[0].Position == pair[0].Position);
    Check(after[1].Id == pair[1].Id && after[1].Position == new NativePosition(1, 2, 3));

    // Simulate restoring a different branch of the same project while an edit is open.
    using var stale = reopened.Begin(1);
    stale.PreviewMove(pair[0].Id, new(4, 5, 6));
    File.WriteAllBytes("pair/journal.json", atZero);
    using var replacement = project.Begin(0);
    replacement.PreviewMove(pair[1].Id, new(7, 8, 9));
    var replaced = replacement.Commit();
    Check(replaced.Revision == stale.Candidate.Revision);
    Throws<InvalidOperationException>(() => stale.Commit());
    Check(MapProject.Open("pair").Read().ContentHash == replaced.ContentHash);
}

static void CheckTerrainFixtures()
{
    File.WriteAllBytes("interior.sco", ScoFormat.Serialize(new ScoFile { Version = 2 }));
    var interior = MapProject.Import("interior", "interior.sco");
    var missing = interior.ReadTerrain(0);
    Check(!missing.Available && missing.Status == "missing" && !string.IsNullOrEmpty(missing.Diagnostic));
    Check(missing.Width is null && missing.Height is null && missing.Layers.IsEmpty &&
        missing.Elevation is null && missing.Cells.IsEmpty && missing.TotalCells == 0);

    var terrainFile = new ScoFile
    {
        Version = 2,
        Terrain = new TerrainSection
        {
            Width = 2, Height = 2,
            Layers =
            [
                new GroundLayer
                {
                    Index = 0, NameBytes = "turf"u8.ToArray(), Enabled = 1,
                    Blocks = [new GroundLayerBlock { ZeroRunLength = 4 }]
                }
            ]
        }
    };
    File.WriteAllBytes("incompatible.sco", ScoFormat.Serialize(terrainFile));
    var incompatible = MapProject.Import("incompatible", "incompatible.sco").ReadTerrain(0);
    Check(!incompatible.Available && incompatible.Status == "incompatible" && !string.IsNullOrEmpty(incompatible.Diagnostic));
    Check(incompatible.Width == 2 && incompatible.Height == 2 && incompatible.Layers.Length == 1 &&
        incompatible.Elevation is null && incompatible.Cells.IsEmpty && incompatible.TotalCells == 0);
    Check(incompatible.Layers[0] == new TerrainLayer(0, "turf", true, "material"));

    var notFiniteBytes = new byte[16];
    for (var i = 0; i < 4; i++)
        BinaryPrimitives.WriteSingleLittleEndian(notFiniteBytes.AsSpan(i * 4), float.NaN);
    var notFinite = new ScoFile
    {
        Version = 2,
        Terrain = new TerrainSection
        {
            Width = 2, Height = 2,
            Layers =
            [
                new GroundLayer
                {
                    Index = -7793, NameBytes = "ground_elevation"u8.ToArray(), Enabled = 1,
                    Blocks =
                    [
                        new GroundLayerBlock
                        {
                            ZeroRunLength = 0, HasElements = true, ElementCount = 4,
                            ElementBytes = notFiniteBytes
                        }
                    ]
                }
            ]
        }
    };
    File.WriteAllBytes("nonfinite.sco", ScoFormat.Serialize(notFinite));
    var nonfinite = MapProject.Import("nonfinite", "nonfinite.sco").ReadTerrain(0);
    Check(!nonfinite.Available && nonfinite.Status == "incompatible" && !string.IsNullOrEmpty(nonfinite.Diagnostic));
}

static NativePosition Shift(SceneObject prop, double x) => prop.Position with { X = prop.Position.X + x };
static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();

static void Check(bool condition, [CallerLineNumber] int line = 0)
{
    if (!condition)
        throw new Exception($"MapCore assertion failed at line {line}.");
}

static void Throws<T>(Action action, [CallerLineNumber] int line = 0) where T : Exception
{
    try { action(); }
    catch (T) { return; }
    throw new Exception($"Expected {typeof(T).Name} at line {line}.");
}
