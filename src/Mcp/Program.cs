using System.Text;
using System.Text.Json;
using GodotMBToolset.MapCore;
using GodotMBToolset.Mcp;

if (args is not ["--headless", _] and not ["--headless", _, "--import", _])
{
    Console.Error.WriteLine("Usage: Mcp --headless PROJECT [--import SOURCE.sco]");
    return 2;
}

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
try
{
    var directory = Path.GetFullPath(args[1]);
    var project = args.Length == 4 ? MapProject.Import(directory, args[3]) : MapProject.Open(directory);
    // Keep the file in place. The OS releases the exclusive handle even after process termination.
    var ownerFile = Path.Combine(directory, ".mcp-owner");
    if (new FileInfo(ownerFile).LinkTarget is not null) throw new IOException();
    using var lease = new FileStream(ownerFile, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
    using var session = new SceneSession(project, directory, lease);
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
