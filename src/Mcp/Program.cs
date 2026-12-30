using System.Text;
using System.Text.Json;
using GodotMBToolset.MapCore;
using GodotMBToolset.Mcp;

if (args.Length < 2 || args[0] != "--headless" || args[1].StartsWith("--"))
{
    Console.Error.WriteLine("Usage: Mcp --headless PROJECT [--import SOURCE.sco] [--module-root MODULE] [--questions-only]");
    return 2;
}

string? importSource = null;
string? moduleRoot = null;
var questionsOnly = false;
for (var index = 2; index < args.Length; index++)
{
    switch (args[index])
    {
        case "--import" when index + 1 < args.Length && importSource is null:
            importSource = args[++index];
            break;
        case "--module-root" when index + 1 < args.Length && moduleRoot is null:
            moduleRoot = args[++index];
            break;
        case "--questions-only" when !questionsOnly:
            questionsOnly = true;
            break;
        default:
            Console.Error.WriteLine("Usage: Mcp --headless PROJECT [--import SOURCE.sco] [--module-root MODULE] [--questions-only]");
            return 2;
    }
}

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
try
{
    if (questionsOnly && importSource is not null) throw new ArgumentException();
    var directory = Path.GetFullPath(args[1]);
    if (moduleRoot is null && importSource is not null)
        moduleRoot = ResourcePaths.FindModuleRoot(importSource);
    var project = importSource is not null ? MapProject.Import(directory, importSource) : MapProject.Open(directory);
    // Keep the file in place. The OS releases the exclusive handle even after process termination.
    var ownerFile = Path.Combine(directory, ".mcp-owner");
    if (!questionsOnly && new FileInfo(ownerFile).LinkTarget is not null) throw new IOException();
    using var lease = questionsOnly ? null : new FileStream(ownerFile, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
    using var session = new SceneSession(project, directory, lease, moduleRoot);
    var server = new RpcServer(session);
    while (Console.ReadLine() is { } line)
    {
        if (server.Respond(line) is { } response)
            Console.WriteLine(response);
    }
    return 0;
}
catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidDataException
    or JsonException or InvalidOperationException or ArgumentException or OverflowException or KeyNotFoundException)
{
    Console.Error.WriteLine("Project unavailable, invalid or already owned.");
    return 1;
}
