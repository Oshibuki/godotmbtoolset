using System.Collections.Immutable;

namespace GodotMBToolset.MapCore;

public sealed class SceneTransaction : IDisposable
{
    private readonly object sync = new();
    private readonly MapProject project;
    private bool closed;
    internal Guid Owner { get; }
    internal string BaseHash { get; }
    internal Guid? LastSavepoint { get; private set; }
    internal ImmutableArray<PropMove> Moves { get; private set; }
    internal ImmutableArray<TerrainBrushEdit> TerrainEdits { get; private set; }
    internal ImmutableArray<NavMeshEdit> NavMeshEdits { get; private set; }
    internal ImmutableArray<OrientEdit> OrientEdits { get; private set; }
    internal ImmutableArray<FieldEdit> FieldEdits { get; private set; }
    internal ImmutableArray<ReindexEdit> ReindexEdits { get; private set; }
    public SceneSnapshot Candidate { get; private set; }

    internal SceneTransaction(MapProject project, SceneSnapshot basis, Guid owner,
        ImmutableArray<PropMove> moves, Guid? lastSavepoint, SceneSnapshot? candidate = null,
        ImmutableArray<TerrainBrushEdit> terrainEdits = default,
        ImmutableArray<NavMeshEdit> navMeshEdits = default,
        ImmutableArray<OrientEdit> orientEdits = default,
        ImmutableArray<FieldEdit> fieldEdits = default,
        ImmutableArray<ReindexEdit> reindexEdits = default)
    {
        this.project = project;
        BaseHash = basis.ContentHash;
        Candidate = candidate ?? basis;
        Owner = owner;
        Moves = moves;
        TerrainEdits = terrainEdits.IsDefault ? [] : terrainEdits;
        NavMeshEdits = navMeshEdits.IsDefault ? [] : navMeshEdits;
        OrientEdits = orientEdits.IsDefault ? [] : orientEdits;
        FieldEdits = fieldEdits.IsDefault ? [] : fieldEdits;
        ReindexEdits = reindexEdits.IsDefault ? [] : reindexEdits;
        LastSavepoint = lastSavepoint;
    }

    public SceneSnapshot PreviewMove(Guid objectId, NativePosition position)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var move = new PropMove(objectId, position);
            var next = project.Preview(this, move);
            Moves = Moves.Add(move);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewOrient(OrientEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewOrient(this, edit);
            OrientEdits = OrientEdits.Add(edit);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewFields(FieldEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewFields(this, edit);
            FieldEdits = FieldEdits.Add(edit);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewReindex(ReindexEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewReindex(this, edit);
            ReindexEdits = ReindexEdits.Add(edit);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewTerrain(TerrainBrushRequest request)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewTerrain(this, request, out var edit);
            TerrainEdits = TerrainEdits.Add(edit);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewNavMesh(NavMeshEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewNavMesh(this, edit);
            NavMeshEdits = NavMeshEdits.Add(edit);
            return Candidate = next;
        }
    }

    public Guid Savepoint()
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var id = project.Save(this);
            LastSavepoint = id;
            return id;
        }
    }

    public SceneSnapshot RollbackTo(Guid savepoint)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            (Candidate, Moves, TerrainEdits, NavMeshEdits, OrientEdits, FieldEdits, ReindexEdits) =
                project.RollbackTo(this, savepoint);
            LastSavepoint = savepoint;
            return Candidate;
        }
    }

    public SceneSnapshot Commit()
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var result = project.Commit(this);
            closed = true;
            return result;
        }
    }

    public void Rollback()
    {
        lock (sync)
        {
            if (closed) return;
            if (LastSavepoint.HasValue)
                project.Discard(Owner);
            closed = true;
        }
    }

    public void Dispose() => Rollback();
}
