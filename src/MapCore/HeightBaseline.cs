using System.Buffers.Binary;
using System.Security.Cryptography;

namespace GodotMBToolset.MapCore;

public sealed record HeightBaselineSummary(double Min, double Max, double Mean, int NonZeroCells, string Fingerprint);

public sealed record HeightBaselineResult(
    string Code, int Width, int Height, int Step, float[] Heights,
    HeightBaselineSummary Summary, bool Advisory, bool Estimated, bool Deterministic,
    string AdvisoryScope);

public sealed class HeightBaselineConfirmationException(string code) : Exception(code)
{
    public string Code { get; } = code;
}

// Independent, deterministic numeric height baseline derived from a decoded
// scenes.txt terrain code. It uses only publicly documented terrain-code field
// semantics and a clean-room hash noise stream; it copies no license-restricted
// numeric tables. The result is advisory only and never enters canonical SCO
// state, object numbering, placement, navmesh, or collision.
public static class HeightBaseline
{
    public const string AdvisoryScope =
        "Advisory deterministic numeric baseline estimated from the scenes.txt terrain code; "
        + "it is not canonical SCO state and never enters object numbering, placement, navmesh, or collision.";

    public static HeightBaselineResult GenerateConfirmed(
        string code, string? confirmedCode, TerrainSummary? groundGrid = null)
    {
        var decoded = TerrainCode.Decode(code, groundGrid);
        if (confirmedCode is null)
            throw new HeightBaselineConfirmationException("confirmation_required");
        string normalizedConfirmed;
        try
        {
            normalizedConfirmed = TerrainCode.NormalizeCode(confirmedCode);
        }
        catch (TerrainCodeException)
        {
            throw new HeightBaselineConfirmationException("confirmation_mismatch");
        }
        if (!string.Equals(normalizedConfirmed, decoded.Code, StringComparison.Ordinal))
            throw new HeightBaselineConfirmationException("confirmation_mismatch");
        return Generate(decoded);
    }

    public static HeightBaselineResult Generate(TerrainCodeDecode decoded)
    {
        var fields = decoded.Fields;
        var width = decoded.Grid.SamplesX;
        var height = decoded.Grid.SamplesY;
        var step = decoded.Grid.Step;
        var heights = new float[checked(width * height)];

        var seed = Mix(fields.TerrainSeed, fields.RiverSeed, fields.FloraSeed);
        var regionBoost = fields.RegionType switch
        {
            4 or 12 => 1.25, // snow
            5 or 13 => 0.9,  // desert
            10 or 11 => 0.85, // forest
            _ => 1.0
        };
        var amplitude = (1.0 + fields.HillHeight / 127.0 * 4.0 + fields.Ruggedness / 127.0 * 2.0)
            * regionBoost;
        var valleyStrength = fields.ValleySize / 127.0;
        var hillCount = 2 + (fields.Ruggedness % 5) + (fields.HillHeight % 3);
        var hills = new (double Cx, double Cy, double Radius, double Height)[hillCount];
        var hillState = seed ^ 0x51ED270B5F3C2A19UL;
        for (var i = 0; i < hillCount; i++)
        {
            hillState = SplitMix(hillState);
            var cx = (hillState >> 11) * (1.0 / (1UL << 53));
            hillState = SplitMix(hillState);
            var cy = (hillState >> 11) * (1.0 / (1UL << 53));
            hillState = SplitMix(hillState);
            var r = 0.12 + (hillState >> 11) * (1.0 / (1UL << 53)) * 0.28;
            hillState = SplitMix(hillState);
            var h = 0.4 + (hillState >> 11) * (1.0 / (1UL << 53)) * 0.8;
            hills[i] = (cx, cy, r, h);
        }
        var riverPhase = (fields.RegionDetail & 3) + 2.0;

        var raw = new double[heights.Length];
        var minimum = double.MaxValue;
        for (var y = 0; y < height; y++)
        {
            var v = height <= 1 ? 0.0 : (double)y / (height - 1);
            for (var x = 0; x < width; x++)
            {
                var u = width <= 1 ? 0.0 : (double)x / (width - 1);
                var n1 = ValueNoise(seed, u * 4.0, v * 4.0);
                var n2 = ValueNoise(seed ^ 0x9E3779B97F4A7C15UL, u * 9.0, v * 9.0);
                var noise = 0.65 * n1 + 0.35 * n2;

                var center = 0.5 + 0.15 * Math.Sin(v * Math.PI * riverPhase)
                    + 0.08 * (ValueNoise(seed ^ 0xD1B54A32D192ED03UL, 0.0, v * 3.0) - 0.5);
                var distance = Math.Abs(u - center);
                var valleyWidth = 0.1 + 0.2 * valleyStrength;
                var valley = valleyStrength <= 0
                    ? 1.0
                    : 1.0 - valleyStrength * Math.Exp(-(distance / valleyWidth) * (distance / valleyWidth));

                var hillField = 0.0;
                foreach (var (cx, cy, radius, h) in hills)
                {
                    var dx = u - cx;
                    var dy = v - cy;
                    hillField += h * Math.Exp(-(dx * dx + dy * dy) / (2.0 * radius * radius));
                }
                var hillHeight = fields.HillHeight / 127.0 * hillField * valley;

                var edgeDistance = Math.Min(Math.Min(u, 1.0 - u), Math.Min(v, 1.0 - v));
                var edge = 1.0 - Math.Min(1.0, edgeDistance * 4.0);
                var rim = edge * edge * (0.3 + 0.4 * fields.HillHeight / 127.0);

                var river = 0.0;
                if (fields.PlaceRiver)
                {
                    var riverCenter = 0.5 + 0.25 * Math.Sin(v * Math.PI * (2.0 + fields.RegionDetail));
                    var riverDistance = Math.Abs(u - riverCenter);
                    var riverWidth = fields.DeepWater ? 0.09 : 0.06;
                    river = Math.Exp(-(riverDistance / riverWidth) * (riverDistance / riverWidth))
                        * (fields.DeepWater ? 0.9 : 0.5);
                }

                var value = (noise * amplitude * (0.4 + 0.6 * fields.Vegetation / 127.0) + hillHeight + rim - river)
                    * amplitude * 0.1;
                // A tiny deterministic micro-relief for bare/low-vegetation ground.
                if (fields.Vegetation < 24)
                    value += 0.01 * (ValueNoise(seed ^ 0xA24BAED4963EE407UL, u * 17.0, v * 17.0) - 0.5);
                raw[y * width + x] = value;
                if (value < minimum) minimum = value;
            }
        }
        // Normalize so the minimum is zero (documented pipeline step).
        double sum = 0;
        var nonZero = 0;
        for (var i = 0; i < raw.Length; i++)
        {
            var normalized = Math.Max(0.0, raw[i] - minimum);
            var f = (float)normalized;
            heights[i] = f;
            if (f != 0f) nonZero++;
            sum += f;
        }
        var minFloat = heights.Length == 0 ? 0.0 : heights.Min();
        var maxFloat = heights.Length == 0 ? 0.0 : heights.Max();
        var mean = heights.Length == 0 ? 0.0 : sum / heights.Length;
        var fingerprint = Fingerprint(heights);
        return new HeightBaselineResult(
            decoded.Code, width, height, step, heights,
            new HeightBaselineSummary(minFloat, maxFloat, mean, nonZero, fingerprint),
            true, true, true, AdvisoryScope);
    }

    public static string Fingerprint(float[] heights)
    {
        var bytes = new byte[heights.Length * 4];
        for (var i = 0; i < heights.Length; i++)
            BinaryPrimitives.WriteSingleLittleEndian(bytes.AsSpan(i * 4, 4), heights[i]);
        return Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    }

    private static ulong Mix(uint a, uint b, uint c)
    {
        var bytes = new byte[12];
        BinaryPrimitives.WriteUInt32LittleEndian(bytes.AsSpan(0, 4), a);
        BinaryPrimitives.WriteUInt32LittleEndian(bytes.AsSpan(4, 4), b);
        BinaryPrimitives.WriteUInt32LittleEndian(bytes.AsSpan(8, 4), c);
        return BinaryPrimitives.ReadUInt64LittleEndian(SHA256.HashData(bytes).AsSpan(0, 8));
    }

    private static ulong SplitMix(ulong state)
    {
        var z = state + 0x9E3779B97F4A7C15UL;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9UL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBUL;
        return z ^ (z >> 31);
    }

    private static double Lattice(ulong seed, int ix, int iy)
    {
        var h = seed ^ ((ulong)(uint)ix * 0x9E3779B97F4A7C15UL) ^ ((ulong)(uint)iy * 0xC2B2AE3D27D4EB4FUL);
        h = SplitMix(h);
        return (h >> 11) * (1.0 / (1UL << 53));
    }

    private static double ValueNoise(ulong seed, double x, double y)
    {
        var ix = (int)Math.Floor(x);
        var iy = (int)Math.Floor(y);
        var fx = x - ix;
        var fy = y - iy;
        var tx = fx * fx * (3.0 - 2.0 * fx);
        var ty = fy * fy * (3.0 - 2.0 * fy);
        var v00 = Lattice(seed, ix, iy);
        var v10 = Lattice(seed, ix + 1, iy);
        var v01 = Lattice(seed, ix, iy + 1);
        var v11 = Lattice(seed, ix + 1, iy + 1);
        var a = v00 + (v10 - v00) * tx;
        var b = v01 + (v11 - v01) * tx;
        return a + (b - a) * ty;
    }
}