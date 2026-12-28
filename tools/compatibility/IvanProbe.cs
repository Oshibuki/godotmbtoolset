using com.IvanMurzak.Godot.MCP.MainThreadDispatch;
using com.IvanMurzak.Godot.MCP.Runtime;
using Godot;

public partial class IvanProbe : Node
{
    public Godot.Collections.Dictionary ReadRuntime() => new()
    {
        ["initialize_available"] = typeof(GodotMcpRuntime).GetMethod(nameof(GodotMcpRuntime.Initialize)) != null,
        ["dispatcher_installed"] = MainThreadDispatcher.Instance != null,
    };
}
