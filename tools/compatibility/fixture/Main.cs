using Godot;

public partial class Main : Node3D
{
    public override void _Ready()
    {
        var wall = GetNode<Node3D>("Wall");
        GD.Print($"SPIKE ready {GetMeta("scene_revision")} {wall.GetMeta("object_id")} {wall.Position}");
        if (System.Array.IndexOf(OS.GetCmdlineUserArgs(), "--spike-headless-move") >= 0)
        {
            if (DisplayServer.GetName() != "headless" || GetTree().Root.GetChildCount() != 1)
            {
                GetTree().Quit(1);
                return;
            }
            wall.Position = new Vector3(2, 0, 0);
            SetMeta("scene_revision", 8);
            GD.Print($"SPIKE headless {GetMeta("scene_revision")} {wall.GetMeta("object_id")} {wall.Position}");
        }
    }

    public override void _Input(InputEvent input)
    {
        if (input is InputEventKey { Pressed: true, Keycode: Key.Space })
        {
            GetNode<Node3D>("Wall").Position = Vector3.Up;
            GD.Print("SPIKE space");
        }
    }
}
