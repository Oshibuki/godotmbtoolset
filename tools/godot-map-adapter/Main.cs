using Godot;
using System.Linq;
using System.Text.Json;

public partial class Main : Node3D
{
    private const float NativeScale = 0.1f;

    public override void _Ready()
    {
        var args = OS.GetCmdlineUserArgs();
        string snapshotPath = args.FirstOrDefault(a => a.StartsWith("--snapshot="))?
            .Substring("--snapshot=".Length) ?? "";
        if (string.IsNullOrEmpty(snapshotPath) || !FileAccess.FileExists(snapshotPath))
        {
            GD.Print("ADAPTER no snapshot path");
            return;
        }

        string json = FileAccess.GetFileAsString(snapshotPath);
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;

        int revision = root.TryGetProperty("revision", out var rev) ? rev.GetInt32() : 0;
        GD.Print($"ADAPTER revision={revision}");

        if (!root.TryGetProperty("objects", out var objects))
        {
            GD.Print("ADAPTER no objects array");
            return;
        }

        int propCount = 0;
        int sampleCount = 0;
        foreach (var obj in objects.EnumerateArray())
        {
            string kind = obj.GetProperty("kind").GetString() ?? "";
            if (kind != "Prop") continue;

            string id = obj.GetProperty("id").GetString() ?? "";
            var pos = obj.GetProperty("position");
            float nx = pos.GetProperty("x").GetSingle();
            float ny = pos.GetProperty("y").GetSingle();
            float nz = pos.GetProperty("z").GetSingle();

            var node = new Node3D { Name = $"prop_{id}" };
            node.SetMeta("object_id", id);
            node.SetMeta("native_kind", "prop");
            node.SetMeta("scene_revision", revision);

            float gx = nx * NativeScale;
            float gy = nz * NativeScale;
            float gz = ny * NativeScale;
            node.Position = new Vector3(gx, gy, gz);

            if (obj.TryGetProperty("rotation", out var rotEl) &&
                rotEl.ValueKind == JsonValueKind.Array && rotEl.EnumerateArray().Count() == 9)
            {
                var m = rotEl.EnumerateArray().ToArray();
                float sx = 1f, sy = 1f, sz = 1f;
                if (obj.TryGetProperty("scale", out var scEl) &&
                    scEl.ValueKind == JsonValueKind.Array && scEl.EnumerateArray().Count() == 3)
                {
                    var sc = scEl.EnumerateArray().ToArray();
                    sx = sc[0].GetSingle();
                    sy = sc[1].GetSingle();
                    sz = sc[2].GetSingle();
                }

                float m0 = m[0].GetSingle(), m1 = m[1].GetSingle(), m2 = m[2].GetSingle();
                float m3 = m[3].GetSingle(), m4 = m[4].GetSingle(), m5 = m[5].GetSingle();
                float m6 = m[6].GetSingle(), m7 = m[7].GetSingle(), m8 = m[8].GetSingle();

                var basis = new Basis(
                    new Vector3(m0 * sx, m2 * sz, m1 * sy),
                    new Vector3(m6 * sx, m8 * sz, m7 * sy),
                    new Vector3(m3 * sx, m5 * sz, m4 * sy));
                node.Basis = basis;
            }

            AddChild(node);
            propCount++;

            if (sampleCount < 5 && !string.IsNullOrEmpty(id))
            {
                var p = node.Position;
                var b = node.Basis;
                GD.Print($"ADAPTER_SAMPLE {id} pos={p.X:F4},{p.Y:F4},{p.Z:F4} " +
                    $"basis={b.X.X:F4},{b.X.Y:F4},{b.X.Z:F4}|{b.Y.X:F4},{b.Y.Y:F4},{b.Y.Z:F4}|{b.Z.X:F4},{b.Z.Y:F4},{b.Z.Z:F4}");
                sampleCount++;
            }
        }
        GD.Print($"ADAPTER props={propCount}");
    }
}
