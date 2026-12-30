using System.Collections.Immutable;

namespace GodotMBToolset.MapCore;

public sealed class MapProject
{
    private readonly ProjectStore store;
    private SceneModel Model => store.Model;

    private MapProject(string directory)
    {
        store = new ProjectStore(directory);
        Load();
    }

    public static MapProject Import(string directory, string sourcePath)
    {
        ProjectStore.Create(directory, sourcePath);
        return Open(directory);
    }

    public static MapProject Open(string directory) => new(directory);

    public SceneSnapshot Read() => Load().Scene;
    public SceneSnapshot Read(long expectedRevision) => Load(expectedRevision).Scene;
    public SceneGeometry Geometry => Model.GeometryFor(Load().Scene);
    public SceneGeometry GeometryAt(SceneSnapshot scene) => Model.GeometryFor(scene);
    public ImmutableArray<JournalEntry> ReadJournal() => Load().Journal.Entries;
    public TerrainModel ReadTerrain(long? expectedRevision = null)
    {
        var state = Load(expectedRevision);
        return Model.TerrainFor(state.Scene);
    }
    public SceneValidation Validate(long expectedRevision) => Load(expectedRevision).Scene.Validation;
    public ImmutableArray<HistoryEntry> ReadHistory(long? expectedRevision = null, long? revision = null, int limit = 200)
    {
        var state = Load(expectedRevision);
        var head = state.Scene.Revision;
        long target = revision ?? head;
        if (target < 0 || target > head) throw new StaleRevisionException(target, head);
        var kindById = state.Scene.Objects.ToDictionary(o => o.Id, o => o.Kind);
        var positionById = state.Scene.Objects.ToDictionary(o => o.Id, o => o.Position);
        var result = new List<HistoryEntry>();
        var sourceMoves = new Dictionary<long, List<HistoryMove>>();
        foreach (var entry in state.Journal.Entries)
        {
            if (entry.Revision > target) break;
            List<HistoryMove> moves;
            if (entry.UndoOf is long undoTarget)
            {
                moves = new List<HistoryMove>();
                foreach (var move in sourceMoves[undoTarget])
                {
                    moves.Add(new HistoryMove(move.ObjectId, move.Kind, move.After, move.Before));
                    positionById[move.ObjectId] = move.Before;
                }
            }
            else
            {
                moves = new List<HistoryMove>();
                foreach (var move in entry.Moves)
                {
                    var before = positionById[move.ObjectId];
                    moves.Add(new HistoryMove(move.ObjectId, kindById[move.ObjectId].ToString(), before, move.Position));
                    positionById[move.ObjectId] = move.Position;
                }
            }
            sourceMoves[entry.Revision] = moves;
            result.Add(new HistoryEntry(entry.Revision, entry.BeforeHash, entry.AfterHash, entry.UndoOf, moves.ToImmutableArray()));
            if (result.Count >= limit) break;
        }
        return result.ToImmutableArray();
    }
    public byte[] Serialize(long expectedRevision) => Model.Serialize(Load(expectedRevision).Scene);
    public byte[] SerializeObjects(long expectedRevision) => Model.SerializeObjects(Load(expectedRevision).Scene);

    public SceneTransaction Begin(long expectedRevision) =>
        new(this, Load(expectedRevision).Scene, Guid.NewGuid(), [], null);

    public SceneTransaction Resume(Guid savepoint, long expectedRevision)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var point = Find(state.Journal, savepoint);
        var candidate = Restore(state.Scene, point);
        var owner = Guid.NewGuid();
        var retained = RetainThrough(state.Journal, point, owner);
        store.Publish(retained);
        return new(this, state.Scene, owner, point.Moves, point.Id, candidate,
            point.TerrainEdits ?? [], point.NavMeshEdits ?? [],
            point.OrientEdits ?? [], point.FieldEdits ?? [], point.ReindexEdits ?? []);
    }

    public SceneSnapshot Undo(long expectedRevision)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        if (!state.Undo.TryPeek(out var top))
            throw new InvalidOperationException("Nothing to undo.");
        return Publish(state, top.Before, [], top.Revision);
    }

    public ImmutableArray<Checkpoint> ReadSavepoints(long? expectedRevision = null)
    {
        var state = Load(expectedRevision);
        return state.Journal.Savepoints;
    }

    public SceneSnapshot Redo(long expectedRevision)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var entries = state.Journal.Entries;
        if (entries.IsEmpty || entries[^1].UndoOf is not long target)
            throw new InvalidOperationException("Nothing to redo.");
        // Walk the UndoOf chain to the nearest original commit (undo entries store no moves).
        var commit = target;
        while (entries.FirstOrDefault(e => e.Revision == commit) is { } current && current.UndoOf is { } deeper)
            commit = deeper;
        var undone = entries.FirstOrDefault(e => e.Revision == commit)
            ?? throw new InvalidOperationException("Redo target is missing from the journal.");
        if (!HasOperations(undone)) throw new InvalidOperationException("Redo target has no operations to re-apply.");
        var candidate = Reapply(state.Scene, undone);
        return Publish(state, candidate, undone.Moves, null,
            undone.TerrainEdits, undone.NavMeshEdits, undone.Additions, undone.Removals,
            undone.OrientEdits, undone.FieldEdits, undone.ReindexEdits);
    }

    public SceneSnapshot AddObject(long expectedRevision, ObjectAdd add)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var candidate = Model.ApplyObjects(state.Scene, [add], []);
        return PublishObjects(state, candidate, [add], []);
    }

    public SceneSnapshot AddObjects(long expectedRevision, ImmutableArray<ObjectAdd> adds)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var candidate = Model.ApplyObjects(state.Scene, adds, []);
        return PublishObjects(state, candidate, adds, []);
    }

    public SceneSnapshot RemoveObject(long expectedRevision, ObjectRemove remove)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var candidate = Model.ApplyObjects(state.Scene, [], [remove]);
        return PublishObjects(state, candidate, [], [remove]);
    }

    public SceneSnapshot DuplicateObject(long expectedRevision, Guid sourceId, ObjectAdd copy)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var source = state.Scene.Objects.FirstOrDefault(o => o.Id == sourceId)
            ?? throw new KeyNotFoundException("Source object not found.");
        var candidate = Model.ApplyObjects(state.Scene, [copy], []);
        return PublishObjects(state, candidate, [copy], []);
    }

    public SceneSnapshot DeleteObject(long expectedRevision, Guid objectId)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var target = state.Scene.Objects.FirstOrDefault(o => o.Id == objectId)
            ?? throw new KeyNotFoundException("Object not found.");
        if (target.Kind != ObjectKind.Prop)
            throw new InvalidOperationException("Only Prop objects can be deleted.");
        var remove = new ObjectRemove(objectId);
        var candidate = Model.ApplyObjects(state.Scene, [], [remove]);
        return PublishObjects(state, candidate, [], [remove]);
    }

    public SceneSnapshot OrientObject(long expectedRevision, OrientEdit edit)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var candidate = Model.ApplyOrient(state.Scene, [edit]);
        return PublishEdits(state, candidate, [edit], null, null);
    }

    public SceneSnapshot EditFields(long expectedRevision, IEnumerable<FieldEdit> edits)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var editList = edits.ToImmutableArray();
        var candidate = Model.ApplyFields(state.Scene, editList);
        return PublishEdits(state, candidate, null, editList, null);
    }

    public SceneSnapshot ReindexObjects(long expectedRevision, IEnumerable<ReindexEdit> edits)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var editList = edits.ToImmutableArray();
        var candidate = Model.ApplyReindex(state.Scene, editList);
        return PublishEdits(state, candidate, null, null, editList);
    }

    public Guid Savepoint(long expectedRevision, PropMove move)
    {
        using var writer = store.LockWriter();
        var state = Load(expectedRevision);
        var candidate = Model.Apply(state.Scene, [move]);
        var point = new Checkpoint(Guid.NewGuid(), Guid.NewGuid(), state.Scene.Revision,
            candidate.ContentHash, [move]);
        store.Publish(state.Journal with { Savepoints = state.Journal.Savepoints.Add(point) });
        return point.Id;
    }

    internal SceneSnapshot Preview(SceneTransaction tx, PropMove move)
    {
        Check(tx);
        return Model.Apply(tx.Candidate, [move]);
    }

    internal SceneSnapshot PreviewOrient(SceneTransaction tx, OrientEdit edit)
    {
        Check(tx);
        return Model.ApplyOrient(tx.Candidate, [edit]);
    }

    internal SceneSnapshot PreviewFields(SceneTransaction tx, FieldEdit edit)
    {
        Check(tx);
        return Model.ApplyFields(tx.Candidate, [edit]);
    }

    internal SceneSnapshot PreviewReindex(SceneTransaction tx, ReindexEdit edit)
    {
        Check(tx);
        return Model.ApplyReindex(tx.Candidate, [edit]);
    }

    internal SceneSnapshot PreviewTerrain(SceneTransaction tx, TerrainBrushRequest request,
        out TerrainBrushEdit edit)
    {
        Check(tx);
        var next = Model.PreviewTerrain(tx.Candidate, request, out edit);
        return next;
    }

    internal SceneSnapshot PreviewNavMesh(SceneTransaction tx, NavMeshEdit edit)
    {
        Check(tx);
        return Model.ApplyNavMesh(tx.Candidate, [edit]);
    }

    internal SceneSnapshot Commit(SceneTransaction tx)
    {
        using var writer = store.LockWriter();
        var state = Check(tx);
        if (tx.Candidate.ContentHash == state.Scene.ContentHash)
            throw new InvalidOperationException("The transaction has no changes.");
        return Publish(state, tx.Candidate, tx.Moves, null,
            tx.TerrainEdits.IsEmpty ? null : tx.TerrainEdits,
            tx.NavMeshEdits.IsEmpty ? null : tx.NavMeshEdits,
            null, null,
            tx.OrientEdits.IsEmpty ? null : tx.OrientEdits,
            tx.FieldEdits.IsEmpty ? null : tx.FieldEdits,
            tx.ReindexEdits.IsEmpty ? null : tx.ReindexEdits);
    }

    internal Guid Save(SceneTransaction tx)
    {
        using var writer = store.LockWriter();
        var journal = Check(tx).Journal;
        var point = new Checkpoint(Guid.NewGuid(), tx.Owner, tx.Candidate.Revision,
            tx.Candidate.ContentHash, tx.Moves,
            tx.TerrainEdits.IsEmpty ? null : tx.TerrainEdits,
            tx.NavMeshEdits.IsEmpty ? null : tx.NavMeshEdits,
            tx.OrientEdits.IsEmpty ? null : tx.OrientEdits,
            tx.FieldEdits.IsEmpty ? null : tx.FieldEdits,
            tx.ReindexEdits.IsEmpty ? null : tx.ReindexEdits);
        store.Publish(journal with { Savepoints = journal.Savepoints.Add(point) });
        return point.Id;
    }

    internal (SceneSnapshot, ImmutableArray<PropMove>, ImmutableArray<TerrainBrushEdit>,
        ImmutableArray<NavMeshEdit>, ImmutableArray<OrientEdit>, ImmutableArray<FieldEdit>,
        ImmutableArray<ReindexEdit>) RollbackTo(SceneTransaction tx, Guid id)
    {
        using var writer = store.LockWriter();
        var state = Check(tx);
        var point = Find(state.Journal, id);
        if (point.Owner != tx.Owner)
            throw new InvalidOperationException("Savepoint belongs to a different transaction.");
        var candidate = Restore(state.Scene, point);
        store.Publish(RetainThrough(state.Journal, point, tx.Owner));
        return (candidate, point.Moves, point.TerrainEdits ?? [], point.NavMeshEdits ?? [],
            point.OrientEdits ?? [], point.FieldEdits ?? [], point.ReindexEdits ?? []);
    }

    internal void Discard(Guid owner)
    {
        using var writer = store.LockWriter();
        var journal = Load().Journal;
        var kept = journal.Savepoints.RemoveAll(p => p.Owner == owner);
        if (kept.Length != journal.Savepoints.Length)
            store.Publish(journal with { Savepoints = kept });
    }

    private static Checkpoint Find(Journal journal, Guid id) =>
        journal.Savepoints.SingleOrDefault(p => p.Id == id)
        ?? throw new KeyNotFoundException("Unknown or expired savepoint.");

    private static Journal RetainThrough(Journal journal, Checkpoint point, Guid owner)
    {
        var index = journal.Savepoints.IndexOf(point);
        var kept = journal.Savepoints.Where((p, i) => p.Owner != point.Owner || i <= index)
            .Select(p => p.Owner == point.Owner ? p with { Owner = owner } : p);
        return journal with { Savepoints = [.. kept] };
    }

    private SceneSnapshot Restore(SceneSnapshot scene, Checkpoint point)
    {
        var candidate = Model.Apply(scene, point.Moves);
        if (point.OrientEdits is { Length: > 0 } orientEdits)
            candidate = Model.ApplyOrient(candidate, orientEdits);
        if (point.FieldEdits is { Length: > 0 } fieldEdits)
            candidate = Model.ApplyFields(candidate, fieldEdits);
        if (point.ReindexEdits is { Length: > 0 } reindexEdits)
            candidate = Model.ApplyReindex(candidate, reindexEdits);
        if (point.TerrainEdits is { Length: > 0 } terrainEdits)
            candidate = Model.ApplyTerrain(candidate, terrainEdits);
        if (point.NavMeshEdits is { Length: > 0 } navMeshEdits)
            candidate = Model.ApplyNavMesh(candidate, navMeshEdits);
        if (point.Revision != scene.Revision || point.ContentHash != candidate.ContentHash)
            throw new InvalidDataException("Savepoint does not match this revision.");
        return candidate;
    }

    private State Check(SceneTransaction tx)
    {
        var state = Load(tx.Candidate.Revision);
        if (tx.BaseHash != state.Scene.ContentHash)
            throw new InvalidOperationException("Scene content changed at the same revision.");
        if (tx.LastSavepoint != state.Journal.Savepoints.LastOrDefault(p => p.Owner == tx.Owner)?.Id)
            throw new InvalidOperationException("Another handle resumed this transaction.");
        return state;
    }

    private SceneSnapshot Publish(State state, SceneSnapshot candidate, ImmutableArray<PropMove> moves, long? undoOf,
        ImmutableArray<TerrainBrushEdit>? terrainEdits = null, ImmutableArray<NavMeshEdit>? navMeshEdits = null,
        ImmutableArray<ObjectAdd>? additions = null, ImmutableArray<ObjectRemove>? removals = null,
        ImmutableArray<OrientEdit>? orientEdits = null, ImmutableArray<FieldEdit>? fieldEdits = null,
        ImmutableArray<ReindexEdit>? reindexEdits = null)
    {
        var committed = candidate with { Revision = checked(state.Scene.Revision + 1) };
        var entry = new JournalEntry(committed.Revision, state.Scene.ContentHash, committed.ContentHash, moves, undoOf,
            additions, removals, orientEdits, fieldEdits, reindexEdits, terrainEdits, navMeshEdits);
        store.Publish(state.Journal with { Entries = state.Journal.Entries.Add(entry), Savepoints = [] });
        return committed;
    }

    private static bool HasOperations(JournalEntry entry) =>
        !entry.Moves.IsEmpty || entry.Additions is not null || entry.Removals is not null
        || entry.OrientEdits is not null || entry.FieldEdits is not null || entry.ReindexEdits is not null
        || entry.TerrainEdits is { Length: > 0 } || entry.NavMeshEdits is { Length: > 0 };

    private SceneSnapshot Reapply(SceneSnapshot scene, JournalEntry entry)
    {
        if (!entry.Moves.IsEmpty) scene = Model.Apply(scene, entry.Moves);
        if (entry.Additions is not null || entry.Removals is not null)
            scene = Model.ApplyObjects(scene, entry.Additions ?? [], entry.Removals ?? []);
        if (entry.OrientEdits is not null) scene = Model.ApplyOrient(scene, entry.OrientEdits);
        if (entry.FieldEdits is not null) scene = Model.ApplyFields(scene, entry.FieldEdits);
        if (entry.ReindexEdits is not null) scene = Model.ApplyReindex(scene, entry.ReindexEdits);
        if (entry.TerrainEdits is { Length: > 0 } terrainEdits)
            scene = Model.ApplyTerrain(scene, terrainEdits);
        if (entry.NavMeshEdits is { Length: > 0 } navMeshEdits)
            scene = Model.ApplyNavMesh(scene, navMeshEdits);
        return scene;
    }

    private SceneSnapshot PublishObjects(State state, SceneSnapshot candidate, ImmutableArray<ObjectAdd> adds, ImmutableArray<ObjectRemove> removes)
    {
        var committed = candidate with { Revision = checked(state.Scene.Revision + 1) };
        var entry = new JournalEntry(committed.Revision, state.Scene.ContentHash, committed.ContentHash,
            [], null, adds, removes);
        store.Publish(state.Journal with { Entries = state.Journal.Entries.Add(entry), Savepoints = [] });
        return committed;
    }

    private SceneSnapshot PublishEdits(State state, SceneSnapshot candidate,
        ImmutableArray<OrientEdit>? orientEdits, ImmutableArray<FieldEdit>? fieldEdits, ImmutableArray<ReindexEdit>? reindexEdits)
    {
        var committed = candidate with { Revision = checked(state.Scene.Revision + 1) };
        var entry = new JournalEntry(committed.Revision, state.Scene.ContentHash, committed.ContentHash,
            [], null, null, null, orientEdits, fieldEdits, reindexEdits);
        store.Publish(state.Journal with { Entries = state.Journal.Entries.Add(entry), Savepoints = [] });
        return committed;
    }

    private sealed record State(Journal Journal, SceneSnapshot Scene, Stack<(long Revision, SceneSnapshot Before)> Undo);

    private State Load(long? expectedRevision = null)
    {
        var journal = store.Read();
        var scene = Model.Initial;
        var undo = new Stack<(long Revision, SceneSnapshot Before)>();
        foreach (var entry in journal.Entries)
        {
            if (entry is null || entry.Revision != scene.Revision + 1 || entry.BeforeHash != scene.ContentHash
                || (!HasOperations(entry) && entry.UndoOf is null)
                || entry.BeforeHash == entry.AfterHash)
                throw new InvalidDataException("Broken journal chain.");

            if (entry.UndoOf is long target)
            {
                if (!entry.Moves.IsEmpty || entry.Additions is not null || entry.Removals is not null
                    || entry.OrientEdits is not null || entry.FieldEdits is not null || entry.ReindexEdits is not null
                    || entry.TerrainEdits is not null || entry.NavMeshEdits is not null
                    || !undo.TryPop(out var top) || top.Revision != target)
                    throw new InvalidDataException("Out-of-order undo.");
                scene = top.Before;
            }
            else
            {
                undo.Push((entry.Revision, scene));
                if (!entry.Moves.IsEmpty)
                    scene = Model.Apply(scene, entry.Moves);
                if (entry.Additions is not null || entry.Removals is not null)
                    scene = Model.ApplyObjects(scene, entry.Additions ?? [], entry.Removals ?? []);
                if (entry.OrientEdits is not null)
                    scene = Model.ApplyOrient(scene, entry.OrientEdits);
                if (entry.FieldEdits is not null)
                    scene = Model.ApplyFields(scene, entry.FieldEdits);
                if (entry.ReindexEdits is not null)
                    scene = Model.ApplyReindex(scene, entry.ReindexEdits);
                if (entry.TerrainEdits is { Length: > 0 } terrainEdits)
                    scene = Model.ApplyTerrain(scene, terrainEdits);
                if (entry.NavMeshEdits is { Length: > 0 } navMeshEdits)
                    scene = Model.ApplyNavMesh(scene, navMeshEdits);
            }
            if (entry.AfterHash != scene.ContentHash)
                throw new InvalidDataException("Journal content hash mismatch.");
            scene = scene with { Revision = entry.Revision };
        }
        if (expectedRevision is long expected && scene.Revision != expected)
            throw new StaleRevisionException(expected, scene.Revision);
        return new(journal, scene, undo);
    }
}
