using System.ComponentModel;
using com.IvanMurzak.Godot.MCP.Connection;
using com.IvanMurzak.Godot.MCP.Runtime;
using com.IvanMurzak.McpPlugin;
using com.IvanMurzak.ReflectorNet.Utils;
using Godot;

public partial class IvanRuntime : Node
{
#if !TOOLS
    private GodotMcpRuntimeHandle runtime;

    public override async void _Ready()
    {
        if (!OS.HasFeature("release") || OS.HasFeature("editor"))
            return;

        runtime = GodotMcpRuntime.Initialize(builder =>
        {
            builder.WithConfig(config =>
            {
                config.ConnectionMode = GodotMcpConnectionMode.Custom;
                config.Host = "http://127.0.0.1:8080";
            });
            builder.WithTools(typeof(SpikeRuntimeTools));
        }).Build();
        await runtime.Connect();
    }

    public override void _ExitTree() => runtime?.Dispose();
#endif
}

#if !TOOLS
[AiToolType]
public class SpikeRuntimeTools
{
    [AiTool("spike-fixture-state", ReadOnlyHint = true, DestructiveHint = false,
        IdempotentHint = true, OpenWorldHint = false, Visible = true)]
    [Description("Read the disposable fixture's scene revision and Wall state.")]
    public string ReadState() => MainThread.Instance.Run(() =>
    {
        var root = ((SceneTree)Engine.GetMainLoop()).CurrentScene;
        var wall = root.GetNode<Node3D>("Wall");
        var p = wall.GlobalPosition;
        return Json.Stringify(new Godot.Collections.Dictionary
        {
            ["scene_revision"] = root.GetMeta("scene_revision"),
            ["object_id"] = wall.GetMeta("object_id"),
            ["position"] = new Godot.Collections.Array { p.X, p.Y, p.Z },
        });
    });
}
#endif
