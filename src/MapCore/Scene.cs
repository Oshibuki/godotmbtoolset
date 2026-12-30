using System.Collections.Immutable;

namespace GodotMBToolset.MapCore;

public readonly record struct NativePosition(double X, double Y, double Z)
{
    internal static NativePosition From(float[] xyz) => new(xyz[0], xyz[1], xyz[2]);

    internal void Validate()
    {
        if (!float.IsFinite((float)X) || !float.IsFinite((float)Y) || !float.IsFinite((float)Z))
            throw new ArgumentOutOfRangeException(nameof(NativePosition), "Expected finite SCO coordinates.");
    }
}

public enum ObjectKind : uint { Prop, Entry, Item, Unused, Plant, Passage }

public sealed record SceneObject(
    Guid Id, ObjectKind Kind, uint NativeId, string Name, uint EntryNo, uint MenuEntryNo,
    NativePosition Position, ImmutableArray<double> Rotation, ImmutableArray<double> Scale);

public sealed record TerrainSummary(uint Width, uint Height, int Layers);
public sealed record AiMeshSummary(int Vertices, int Edges, int Faces);
public sealed record SceneValidation(bool AiMeshStale, bool UnknownBytesAtRisk)
{
    public bool CanExport => !UnknownBytesAtRisk;
}

public sealed record SceneSnapshot(
    long Revision, string ContentHash, uint ScoVersion, ImmutableArray<SceneObject> Objects,
    TerrainSummary? Terrain, AiMeshSummary? AiMesh, SceneValidation Validation)
{
    // Edited terrain/AI-mesh sections live only in memory and journal entries.
    // Null means the verbatim parsed source section is authoritative.
    internal TerrainSection? TerrainOverride { get; init; }
    internal AiMeshSection? AiMeshOverride { get; init; }
}

public readonly record struct PropMove(Guid ObjectId, NativePosition Position);

public sealed record ObjectAdd(
    Guid Id, ObjectKind Kind, uint NativeId, string Name, uint EntryNo, uint MenuEntryNo,
    NativePosition Position, double[] Rotation, double[] Scale);

public readonly record struct ObjectRemove(Guid ObjectId);

// Orient edit: set rotation and/or scale for an existing object.
public readonly record struct OrientEdit(Guid ObjectId, ImmutableArray<double>? Rotation, ImmutableArray<double>? Scale);

// Field edit: set entry_no and/or menu_entry_no for an Entry or Passage object.
public readonly record struct FieldEdit(Guid ObjectId, uint? EntryNo, uint? MenuEntryNo);

// Reindex edit: renumber entry_no for an object.
public readonly record struct ReindexEdit(Guid ObjectId, uint EntryNo);

public sealed record HistoryMove(Guid ObjectId, string Kind, NativePosition Before, NativePosition After);
public sealed record HistoryEntry(long Revision, string BeforeHash, string AfterHash, long? UndoOf, ImmutableArray<HistoryMove> Moves);

public sealed record JournalEntry(
    long Revision, string BeforeHash, string AfterHash, ImmutableArray<PropMove> Moves, long? UndoOf,
    ImmutableArray<ObjectAdd>? Additions = null, ImmutableArray<ObjectRemove>? Removals = null,
    ImmutableArray<OrientEdit>? OrientEdits = null,
    ImmutableArray<FieldEdit>? FieldEdits = null,
    ImmutableArray<ReindexEdit>? ReindexEdits = null,
    ImmutableArray<TerrainBrushEdit>? TerrainEdits = null,
    ImmutableArray<NavMeshEdit>? NavMeshEdits = null);

public sealed class StaleRevisionException(long expected, long actual)
    : InvalidOperationException($"Expected revision {expected}, current revision is {actual}.")
{
    public long Expected { get; } = expected;
    public long Actual { get; } = actual;
}

public sealed class ExportBlockedException()
    : InvalidOperationException("The move may invalidate unknown SCO data.");
