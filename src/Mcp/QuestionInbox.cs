using System.Text.Json;

namespace GodotMBToolset.Mcp;

internal sealed class QuestionInbox(string directory)
{
    private sealed record Question(Guid Id, string QuestionText, string Context, string[] Options,
        long BasisRevision, string Status, string? Answer);
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
    private const int Capacity = 256;
    private readonly string path = Path.Combine(directory, "questions.json");

    public object Call(string tool, JsonElement args, long revision)
    {
        using var writer = Lock();
        var items = Load();
        if (tool == "read_questions")
        {
            var id = args.TryGetProperty("question_id", out _) ? args.Identifier("question_id") : (Guid?)null;
            var status = args.TryGetProperty("status", out _) ? Text(args, "status", 16) : null;
            if (status is not (null or "pending" or "answered" or "cancelled")) throw RpcError.InvalidParams();
            var offset = args.Offset();
            var limit = args.Limit();
            var filtered = items.Where(q => (id is null || q.Id == id) && (status is null || q.Status == status)).Reverse().ToArray();
            var page = filtered.Skip((int)Math.Min(offset, int.MaxValue)).Take(limit).Select(q => View(q, revision)).ToArray();
            var next = offset + page.Length;
            return new { revision, total = filtered.Length, questions = page, has_more = next < filtered.Length,
                next_offset = next < filtered.Length ? next : (long?)null };
        }

        Question result;
        if (tool == "ask_question")
        {
            var text = Text(args, "question", 2000);
            var context = args.TryGetProperty("context", out _) ? Text(args, "context", 4000) : "";
            var options = Options(args);
            var basis = args.Revision();
            var id = args.TryGetProperty("question_id", out _) ? args.Identifier("question_id") : Guid.NewGuid();
            var previous = items.FirstOrDefault(q => q.Id == id);
            if (previous is not null)
            {
                if (previous.QuestionText != text || previous.Context != context || previous.BasisRevision != basis ||
                    !previous.Options.SequenceEqual(options)) throw new ToolFailure("question_conflict");
                return View(previous, revision);
            }
            if (basis != revision) throw new MapCore.StaleRevisionException(basis, revision);
            if (items.Count == Capacity)
            {
                var terminal = items.FindIndex(q => q.Status != "pending");
                if (terminal < 0) throw new ToolFailure("question_inbox_full");
                items.RemoveAt(terminal);
            }
            result = new(id, text, context, options, basis, "pending", null);
            items.Add(result);
        }
        else
        {
            var id = args.Identifier("question_id");
            var index = items.FindIndex(q => q.Id == id);
            if (index < 0) throw new ToolFailure("unknown_question");
            var previous = items[index];
            var status = tool == "answer_question" ? "answered" : "cancelled";
            var answer = tool == "answer_question" ? Text(args, "answer", 4000) : null;
            if (previous.Status == status && previous.Answer == answer) return View(previous, revision);
            if (previous.Status != "pending") throw new ToolFailure("question_closed");
            result = previous with { Status = status, Answer = answer };
            items[index] = result;
        }
        Save(items);
        return View(result, revision);
    }

    private static object View(Question question, long revision) => new
    {
        question_id = question.Id, question = question.QuestionText, question.Context, question.Options,
        question.BasisRevision, question.Status, question.Answer, current_revision = revision,
        stale = question.BasisRevision != revision, requires_edit_approval = true
    };

    private FileStream Lock()
    {
        var lockPath = Path.Combine(directory, ".questions-writer");
        if (new FileInfo(lockPath).LinkTarget is not null) throw new IOException();
        for (var attempt = 0; ; attempt++)
        {
            try { return new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
            catch (IOException) when (attempt < 20) { Thread.Sleep(10); }
        }
    }

    private List<Question> Load()
    {
        if (new FileInfo(path).LinkTarget is not null) throw new IOException();
        if (!File.Exists(path)) return [];
        if (new FileInfo(path).Length > 32 * 1024 * 1024) throw new InvalidDataException();
        var items = JsonSerializer.Deserialize<List<Question>>(File.ReadAllBytes(path), Json) ?? throw new InvalidDataException();
        if (items.Count > Capacity || items.Any(q => q is null) || items.Select(q => q.Id).Distinct().Count() != items.Count ||
            items.Any(q => q.Id == Guid.Empty || q.BasisRevision < 0 ||
                string.IsNullOrWhiteSpace(q.QuestionText) || q.QuestionText.Length > 2000 ||
                q.Context is null || q.Context.Length > 4000 || q.Options is null || q.Options.Length > 8 ||
                q.Options.Any(o => string.IsNullOrWhiteSpace(o) || o.Length > 200) ||
                q.Options.Distinct().Count() != q.Options.Length ||
                q.Status is not ("pending" or "answered" or "cancelled") ||
                (q.Status == "answered" ? string.IsNullOrWhiteSpace(q.Answer) || q.Answer.Length > 4000 : q.Answer is not null)))
            throw new InvalidDataException();
        return items;
    }

    private void Save(List<Question> items)
    {
        var temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                JsonSerializer.Serialize(stream, items, Json);
                stream.Flush(true);
            }
            File.Move(temporary, path, true);
        }
        finally { if (File.Exists(temporary)) File.Delete(temporary); }
    }

    private static string Text(JsonElement args, string key, int maximum)
    {
        var field = args.GetProperty(key);
        if (field.ValueKind != JsonValueKind.String || field.GetString() is not string text ||
            string.IsNullOrWhiteSpace(text) || text.Length > maximum) throw RpcError.InvalidParams();
        return text.Trim();
    }

    private static string[] Options(JsonElement args)
    {
        if (!args.TryGetProperty("options", out var field)) return [];
        if (field.ValueKind != JsonValueKind.Array || field.GetArrayLength() > 8) throw RpcError.InvalidParams();
        var values = new List<string>();
        foreach (var option in field.EnumerateArray())
        {
            if (option.ValueKind != JsonValueKind.String || option.GetString() is not string text ||
                string.IsNullOrWhiteSpace(text) || text.Length > 200) throw RpcError.InvalidParams();
            values.Add(text.Trim());
        }
        if (values.Distinct().Count() != values.Count) throw RpcError.InvalidParams();
        return values.ToArray();
    }
}
