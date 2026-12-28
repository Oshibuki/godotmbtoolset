using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

// This is an engine-independent transaction fixture. It deliberately models
// the core boundary without Godot, an MCP bridge, or a Warband file.

const int InitialRevision = 7;
var initial = new SceneState(new SceneContent("wall-17", 1, 0, 0), InitialRevision);
var core = new TransactionCore(initial);
var projection = new Projection(initial);
var events = new List<TraceEvent>
{
    TraceEvent.State("baseline", core.State, projection.State, core.Journal.Count),
};

var interrupted = core.Preview(new SceneContent("wall-17", 2, 0, 0), InitialRevision);
projection.Apply(interrupted);
events.Add(TraceEvent.State("connected_projection_applied", core.State, projection.State, core.Journal.Count));
core.InterruptConnected(interrupted, projection);
events.Add(TraceEvent.State("connected_interrupted", core.State, projection.State, core.Journal.Count));
events.Add(TraceEvent.State("connected_projection_rebuilt", core.State, projection.State, core.Journal.Count));

var firstCommit = core.Preview(new SceneContent("wall-17", 2, 0, 0), core.State.Revision);
core.CommitHeadless(firstCommit);
events.Add(TraceEvent.State("headless_commit", core.State, projection.State, core.Journal.Count));

var secondCommit = core.Preview(new SceneContent("wall-17", 3, 0, 0), core.State.Revision);
core.CommitHeadless(secondCommit);
events.Add(TraceEvent.State("headless_commit_for_undo", core.State, projection.State, core.Journal.Count));

var hashBeforeUndo = core.State.ContentHash;
var revisionBeforeUndo = core.State.Revision;
var expectedHashAfterUndo = core.Journal[^1].BeforeHash;
core.Undo();
events.Add(TraceEvent.State(
    "undo",
    core.State,
    projection.State,
    core.Journal.Count,
    restoredHash: core.State.ContentHash == expectedHashAfterUndo,
    hashBeforeUndo: hashBeforeUndo,
    revisionBeforeUndo: revisionBeforeUndo));

var evidence = new TransactionEvidence(
    SchemaVersion: 1,
    Fixture: "pure-csharp-transaction-boundary",
    EngineIndependent: true,
    FormalMapCore: false,
    Initial: initial.Snapshot(),
    Final: core.State.Snapshot(),
    Events: events,
    Journal: core.Journal.ToArray(),
    Contract: new Contract(
        InterruptionCreatesCommit: false,
        InterruptionKeepsRevision: true,
        InterruptionKeepsHash: true,
        CommitAdvancesRevisionBy: 1,
        UndoAdvancesRevisionBy: 1,
        UndoRestoresContentHash: true,
        HeadlessSkipsProjection: true));

var output = GetOutputPath(args);
var options = new JsonSerializerOptions
{
    WriteIndented = true,
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
};
options.Converters.Add(new JsonStringEnumConverter());
File.WriteAllText(output, JsonSerializer.Serialize(evidence, options) + Environment.NewLine);
Console.WriteLine($"TRANSACTION evidence {output}");
Console.WriteLine($"TRANSACTION baseline {initial.Revision} {initial.ContentHash}");
Console.WriteLine($"TRANSACTION final {core.State.Revision} {core.State.ContentHash}");
Console.WriteLine($"TRANSACTION journal {core.Journal.Count}");

static string GetOutputPath(string[] args)
{
    for (var index = 0; index + 1 < args.Length; index++)
    {
        if (args[index] == "--output")
        {
            return Path.GetFullPath(args[index + 1]);
        }
    }

    return Path.GetFullPath("transaction-evidence.json");
}

public sealed record SceneContent(string ObjectId, int X, int Y, int Z)
{
    public string Canonical => string.Join(
        "|",
        ObjectId,
        X.ToString(CultureInfo.InvariantCulture),
        Y.ToString(CultureInfo.InvariantCulture),
        Z.ToString(CultureInfo.InvariantCulture));
}

public sealed record SceneState(SceneContent Content, int Revision)
{
    public string ContentHash => Hash(Content.Canonical);

    public StateSnapshot Snapshot() => new(Content.ObjectId, [Content.X, Content.Y, Content.Z], Revision, ContentHash);

    private static string Hash(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value))).ToLowerInvariant();
}

public sealed record StateSnapshot(string ObjectId, int[] Position, int Revision, string ContentHash);

public sealed record PendingTransaction(SceneState Before, SceneState Candidate, int ExpectedRevision);

public sealed record JournalEntry(
    string Kind,
    int FromRevision,
    int ToRevision,
    string BeforeHash,
    string AfterHash,
    string BeforeObjectId,
    int[] BeforePosition,
    string ObjectId,
    int[] Position);

public sealed class Projection
{
    public Projection(SceneState state) => State = state;

    public SceneState State { get; private set; }

    public void Apply(PendingTransaction transaction) => State = transaction.Candidate;

    public void Rebuild(SceneState state) => State = state;
}

public sealed class TransactionCore
{
    private readonly List<JournalEntry> journal = [];

    public TransactionCore(SceneState state) => State = state;

    public SceneState State { get; private set; }

    public IReadOnlyList<JournalEntry> Journal => journal;

    public PendingTransaction Preview(SceneContent content, int expectedRevision)
    {
        if (expectedRevision != State.Revision)
        {
            throw new InvalidOperationException($"STALE_REVISION expected {State.Revision}, got {expectedRevision}");
        }

        return new PendingTransaction(State, new SceneState(content, State.Revision), expectedRevision);
    }

    public void InterruptConnected(PendingTransaction transaction, Projection connectedProjection)
    {
        RequireCurrent(transaction);
        connectedProjection.Rebuild(State);
    }

    public void CommitHeadless(PendingTransaction transaction)
    {
        RequireCurrent(transaction);
        var committed = transaction.Candidate with { Revision = State.Revision + 1 };
        journal.Add(new JournalEntry(
            "commit",
            State.Revision,
            committed.Revision,
            State.ContentHash,
            committed.ContentHash,
            State.Content.ObjectId,
            [State.Content.X, State.Content.Y, State.Content.Z],
            committed.Content.ObjectId,
            [committed.Content.X, committed.Content.Y, committed.Content.Z]));
        State = committed;
    }

    public void Undo()
    {
        if (journal.Count == 0)
        {
            throw new InvalidOperationException("NOTHING_TO_UNDO");
        }

        var latest = journal[^1];
        var restored = ParseContent(latest.BeforeHash, latest);
        var nextRevision = State.Revision + 1;
        journal.Add(new JournalEntry(
            "undo",
            State.Revision,
            nextRevision,
            State.ContentHash,
            restored.ContentHash,
            State.Content.ObjectId,
            [State.Content.X, State.Content.Y, State.Content.Z],
            restored.Content.ObjectId,
            [restored.Content.X, restored.Content.Y, restored.Content.Z]));
        State = restored with { Revision = nextRevision };
    }

    private void RequireCurrent(PendingTransaction transaction)
    {
        if (transaction.ExpectedRevision != State.Revision || transaction.Before.ContentHash != State.ContentHash)
        {
            throw new InvalidOperationException("STALE_TRANSACTION");
        }
    }

    private static SceneState ParseContent(string hash, JournalEntry latest)
    {
        // Journal entries carry the prior object position so undo never needs
        // to reverse-engineer a hash or consult the projection.
        var content = new SceneContent(
            latest.BeforeObjectId,
            latest.BeforePosition[0],
            latest.BeforePosition[1],
            latest.BeforePosition[2]);
        if (contentHash(content) != hash)
        {
            throw new InvalidOperationException("CORRUPT_JOURNAL");
        }

        return new SceneState(content, latest.FromRevision);

        static string contentHash(SceneContent value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value.Canonical))).ToLowerInvariant();
    }
}

public sealed record TraceEvent(
    string Name,
    StateSnapshot Canonical,
    StateSnapshot Projection,
    int JournalEntries,
    bool? RestoredHash = null,
    string? HashBeforeUndo = null,
    int? RevisionBeforeUndo = null)
{
    public static TraceEvent State(
        string name,
        SceneState canonical,
        SceneState projection,
        int journalEntries,
        bool? restoredHash = null,
        string? hashBeforeUndo = null,
        int? revisionBeforeUndo = null) => new(
        name,
        canonical.Snapshot(),
        projection.Snapshot(),
        journalEntries,
        restoredHash,
        hashBeforeUndo,
        revisionBeforeUndo);
}

public sealed record Contract(
    bool InterruptionCreatesCommit,
    bool InterruptionKeepsRevision,
    bool InterruptionKeepsHash,
    int CommitAdvancesRevisionBy,
    int UndoAdvancesRevisionBy,
    bool UndoRestoresContentHash,
    bool HeadlessSkipsProjection);

public sealed record TransactionEvidence(
    int SchemaVersion,
    string Fixture,
    bool EngineIndependent,
    bool FormalMapCore,
    StateSnapshot Initial,
    StateSnapshot Final,
    IReadOnlyList<TraceEvent> Events,
    IReadOnlyList<JournalEntry> Journal,
    Contract Contract);
