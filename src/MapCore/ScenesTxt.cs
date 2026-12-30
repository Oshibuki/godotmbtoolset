using System.Globalization;

namespace GodotMBToolset.MapCore;

public sealed record TerrainCodeLookup(
    bool Found, string Status, string Scene, string? Code, string Source, string Reason);

// Read-only lookup of a scene's terrain code from a module scenes.txt file.
// Only the fixed module-root/scenes.txt file is read; the scene name is validated.
public static class ScenesTxt
{
    public static TerrainCodeLookup Lookup(string? moduleRoot, string sceneName)
    {
        if (moduleRoot is null)
            return new(false, "scenes_txt_unavailable", sceneName, null, "module_scenes_txt",
                "The module root is unavailable, so scenes.txt terrain code data cannot be read.");
        if (string.IsNullOrWhiteSpace(sceneName) || sceneName.Length > 128 ||
            !sceneName.All(c => char.IsAsciiLetterOrDigit(c) || c is '_' or '-' or '.'))
            throw new TerrainCodeException("invalid_scene_name");
        var path = Path.Combine(moduleRoot, "scenes.txt");
        if (!File.Exists(path))
            return new(false, "scenes_txt_unavailable", sceneName, null, "module_scenes_txt",
                "The module scenes.txt file is missing.");
        string[] lines;
        try
        {
            lines = File.ReadAllLines(path);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return new(false, "scenes_txt_unavailable", sceneName, null, "module_scenes_txt",
                "The module scenes.txt file is not readable.");
        }
        foreach (var line in lines)
        {
            var trimmed = line.Trim();
            if (!trimmed.StartsWith("scn_", StringComparison.Ordinal)) continue;
            var tokens = trimmed.Split([' ', '\t'], StringSplitOptions.RemoveEmptyEntries);
            if (tokens.Length < 11) continue;
            if (!string.Equals(tokens[0], sceneName, StringComparison.Ordinal) &&
                !string.Equals(tokens[1], sceneName, StringComparison.Ordinal)) continue;
            var code = tokens.FirstOrDefault(token => token.StartsWith("0x", StringComparison.OrdinalIgnoreCase));
            if (code is null) continue;
            return new(true, "found", sceneName, code, "module_scenes_txt",
                "Terrain code read from the module scenes.txt row; decoding remains advisory.");
        }
        return new(false, "scene_not_found", sceneName, null, "module_scenes_txt",
            $"No scenes.txt row names scene '{sceneName}'.");
    }
}