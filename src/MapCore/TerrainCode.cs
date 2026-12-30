using System.Globalization;

namespace GodotMBToolset.MapCore;

public sealed class TerrainCodeException(string code) : Exception(code)
{
    public string Code { get; } = code;
}

public sealed record TerrainCodeFields(
    uint TerrainSeed, uint RiverSeed, uint FloraSeed,
    bool DeepWater, bool PlaceRiver, bool ShadeOccluded, bool DisableGrass,
    int SizeX, int SizeY, int ValleySize, int HillHeight, int Ruggedness,
    int Vegetation, int RegionType, string Biome, int RegionDetail);

public sealed record TerrainCodeGrid(
    int Step, int SamplesX, int SamplesY, int SamplingMin, int SamplingMax,
    int PhysicalX, int PhysicalY);

public sealed record TerrainCodeCompatibility(
    string Code, TerrainSummary? ScoGroundGrid, bool GridsAgree, string StepAgreement,
    bool PreviewOnly, string Reason);

public sealed record TerrainCodeDecode(
    string Code, uint[] Words, TerrainCodeFields Fields,
    TerrainCodeGrid Grid, TerrainCodeCompatibility Compatibility);

// Independent decoding of the documented six-word Warband Terrain code.
// Decoding is advisory and never derives or generates a height field.
public static class TerrainCode
{
    private const int SamplingMin = 40;
    private const int SamplingMax = 250;

    public static TerrainCodeDecode Decode(string code, TerrainSummary? scoGroundGrid = null)
    {
        var hex = Normalize(code);
        var words = new uint[6];
        for (var i = 0; i < words.Length; i++)
            words[i] = uint.Parse(hex.AsSpan((5 - i) * 8, 8), NumberStyles.HexNumber, CultureInfo.InvariantCulture);

        var sizeX = (int)(words[3] & 0x3FFu);
        var sizeY = (int)((words[3] >> 10) & 0x3FFu);
        var regionType = (int)((words[4] >> 28) & 0xFu);
        var regionDetail = (int)(words[5] & 3u);

        var biome = regionType switch
        {
            2 => "steppe",
            3 => "plain",
            4 => "snow",
            5 => "desert",
            10 => "forest_steppe",
            11 => "forest_plain",
            12 => "forest_snow",
            13 => "forest_desert",
            _ => throw new TerrainCodeException("unsupported_terrain_code")
        };
        if (sizeX < 1 || sizeY < 1) throw new TerrainCodeException("unsupported_terrain_code");

        var fields = new TerrainCodeFields(
            words[0] & 0x7FFF_FFFFu, words[1] & 0x7FFF_FFFFu, words[2] & 0x7FFF_FFFFu,
            (words[1] >> 31) != 0, (words[3] >> 31) != 0, ((words[3] >> 30) & 1u) != 0,
            ((words[5] >> 2) & 1u) != 0,
            sizeX, sizeY,
            (int)(words[4] & 0x7Fu), (int)((words[4] >> 7) & 0x7Fu),
            (int)((words[4] >> 14) & 0x7Fu), (int)((words[4] >> 21) & 0x7Fu),
            regionType, biome, regionDetail);

        var step = (regionDetail & 3) + 2;
        var samplesX = SampleCount(sizeX, step);
        var samplesY = SampleCount(sizeY, step);
        var grid = new TerrainCodeGrid(step, samplesX, samplesY, SamplingMin, SamplingMax,
            (samplesX - 1) * step, (samplesY - 1) * step);

        var normalizedCode = "0x" + hex;
        var compatibility = Compatibility(normalizedCode, scoGroundGrid, samplesX, samplesY);
        return new TerrainCodeDecode(normalizedCode, words, fields, grid, compatibility);
    }

    private static string Normalize(string code)
    {
        if (code is null) throw new TerrainCodeException("invalid_terrain_code");
        var raw = code.StartsWith("0x", StringComparison.OrdinalIgnoreCase) ? code[2..] : code;
        if (raw.Length is < 40 or > 48 || !raw.All(char.IsAsciiHexDigit))
            throw new TerrainCodeException("invalid_terrain_code");
        return raw.ToLowerInvariant().PadLeft(48, '0');
    }

    internal static string NormalizeCode(string code) => "0x" + Normalize(code);

    private static int SampleCount(int size, int step) =>
        Math.Clamp(size / step, SamplingMin, SamplingMax) + 1;

    private static TerrainCodeCompatibility Compatibility(string code, TerrainSummary? ground,
        int samplesX, int samplesY)
    {
        if (ground is null)
            return new(code, null, false, "missing_ground_grid", true,
                "Committed SCO has no ground grid; terrain-code grid agreement cannot be established.");
        if (ground.Width == (uint)samplesX && ground.Height == (uint)samplesY)
            return new(code, ground, true, "unverified", false,
                "Decoded grid dimensions match the committed SCO ground grid; the SCO ground section does not record a step, so step agreement remains unverified.");
        return new(code, ground, false, "unverified", true,
            "Decoded grid dimensions disagree with the committed SCO ground grid; the terrain-code surface is preview-only.");
    }
}
