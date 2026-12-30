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
    public SceneGeometry Geometry => Model.Geometry;
    public ImmutableArray<JournalEntry> ReadJournal() => Load().Journal.Entries;
    public TerrainModel ReadTerrain(long? expectedRevision = null)
    {
        _ = Load(expectedRevision);
        return Model.Terrain;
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
        return new(this, state.Scene, owner, point.Moves, point.Id, candidate);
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
        var moves = undone.Moves;
        if (moves.IsEmpty) throw new InvalidOperationException("Redo target has no moves to re-apply.");
        var candidate = Model.Apply(state.Scene, moves);
        return Publish(state, candidate, moves, null);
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
        return RemoveObject(expectedRevision, new ObjectRemove(objectId));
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

    internal SceneSnapshot Commit(SceneTransaction tx)
    {
        using var writer = store.LockWriter();
        var state = Check(tx);
        if (tx.Candidate.ContentHash == state.Scene.ContentHash)
            throw new InvalidOperationException("The transaction has no changes.");
        return Publish(state, tx.Candidate, tx.Moves, null);
    }

    internal Guid Save(SceneTransaction tx)
    {
        using var writer = store.LockWriter();
        var journal = Check(tx).Journal;
        var point = new Checkpoint(Guid.NewGuid(), tx.Owner, tx.Candidate.Revision,
            tx.Candidate.ContentHash, tx.Moves);
        store.Publish(journal with { Savepoints = journal.Savepoints.Add(point) });
        return point.Id;
    }

    internal (SceneSnapshot, ImmutableArray<PropMove>) RollbackTo(SceneTransaction tx, Guid id)
    {
        using var writer = store.LockWriter();
        var state = Check(tx);
        var point = Find(state.Journal, id);
        if (point.Owner != tx.Owner)
            throw new InvalidOperationException("Savepoint belongs to a different transaction.");
        var candidate = Restore(state.Scene, point);
        store.Publish(RetainThrough(state.Journal, point, tx.Owner));
        return (candidate, point.Moves);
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

    private SceneSnapshot Publish(State state, SceneSnapshot candidate, ImmutableArray<PropMove> moves, long? undoOf)
    {
        var committed = candidate with { Revision = checked(state.Scene.Revision + 1) };
        var entry = new JournalEntry(committed.Revision, state.Scene.ContentHash, committed.ContentHash, moves, undoOf,
            null, null);
        store.Publish(state.Journal with { Entries = state.Journal.Entries.Add(entry), Savepoints = [] });
        return committed;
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
                || (entry.Moves.IsDefault && entry.Additions is null && entry.Removals is null)
                || entry.BeforeHash == entry.AfterHash)
                throw new InvalidDataException("Broken journal chain.");

            if (entry.UndoOf is long target)
            {
                if (!entry.Moves.IsEmpty || entry.Additions is not null || entry.Removals is not null
                    || entry.OrientEdits is not null || entry.FieldEdits is not null || entry.ReindexEdits is not null
                    || !undo.TryPop(out var top) || top.Revision != target)
                    throw new InvalidDataException("Out-of-order undo.");
                scene = top.Before;
            }
            else
            {
                undo.Push((entry.Revision, scene));
                if (!entry.Moves.IsEmpty)
                    scene = Model.Apply(scene, entry.Moves);
                else if (entry.Additions is not null || entry.Removals is not null)
                    scene = Model.ApplyObjects(scene, entry.Additions!, entry.Removals!);
                else if (entry.OrientEdits is not null)
                    scene = Model.ApplyOrient(scene, entry.OrientEdits!);
                else if (entry.FieldEdits is not null)
                    scene = Model.ApplyFields(scene, entry.FieldEdits!);
                else if (entry.ReindexEdits is not null)
                    scene = Model.ApplyReindex(scene, entry.ReindexEdits!);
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
