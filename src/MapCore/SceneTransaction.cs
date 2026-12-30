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
    public SceneSnapshot Candidate { get; private set; }

    internal SceneTransaction(MapProject project, SceneSnapshot basis, Guid owner,
        ImmutableArray<PropMove> moves, Guid? lastSavepoint, SceneSnapshot? candidate = null)
    {
        this.project = project;
        BaseHash = basis.ContentHash;
        Candidate = candidate ?? basis;
        Owner = owner;
        Moves = moves;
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
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewFields(FieldEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewFields(this, edit);
            return Candidate = next;
        }
    }

    public SceneSnapshot PreviewReindex(ReindexEdit edit)
    {
        lock (sync)
        {
            ObjectDisposedException.ThrowIf(closed, this);
            var next = project.PreviewReindex(this, edit);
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
            (Candidate, Moves) = project.RollbackTo(this, savepoint);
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
