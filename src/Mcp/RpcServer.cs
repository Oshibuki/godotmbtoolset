using System.Text.Json;
using GodotMBToolset.Export;
using GodotMBToolset.MapCore;

namespace GodotMBToolset.Mcp;

internal sealed class RpcError(int code, string message) : Exception(message)
{
    public int Code => code;
    public static RpcError InvalidParams() => new(-32602, "Invalid parameters");
}

internal sealed class RpcServer(SceneSession session)
{
    private enum Phase { New, Initializing, Ready }
    private Phase phase;
    private static readonly JsonElement Empty = JsonSerializer.SerializeToElement(new { });
    private static readonly JsonSerializerOptions DomainJson = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };

    public string? Respond(string line)
    {
        object? requestId = null;
        try
        {
            using var document = JsonDocument.Parse(line);
            var request = document.RootElement;
            if (!request.HasFields(["jsonrpc", "method"], "id", "params"))
                return Error(null, -32600, "Invalid request");
            var version = request.GetProperty("jsonrpc");
            var method = request.GetProperty("method");
            if (version.ValueKind != JsonValueKind.String || !version.ValueEquals("2.0") ||
                method.ValueKind != JsonValueKind.String)
                return Error(null, -32600, "Invalid request");

            var parameters = request.TryGetProperty("params", out var value) ? value : Empty;
            if (!request.TryGetProperty("id", out var id))
            {
                if (method.ValueEquals("notifications/initialized") && phase == Phase.Initializing &&
                    parameters.ValueKind == JsonValueKind.Object)
                    phase = Phase.Ready;
                return null;
            }
            if (id.ValueKind == JsonValueKind.String)
                requestId = id.GetString();
            else if (id.ValueKind == JsonValueKind.Number && id.TryGetInt64(out var number))
                requestId = number;
            else
                return Error(null, -32600, "Invalid request");
            var result = Dispatch(method.GetString()!, parameters);
            return JsonSerializer.Serialize(new { jsonrpc = "2.0", id, result });
        }
        catch (JsonException) { return Error(null, -32700, "Parse error"); }
        catch (InvalidOperationException) { return Error(null, -32600, "Invalid request"); }
        catch (RpcError ex) { return Error(requestId, ex.Code, ex.Message); }
    }

    private object Dispatch(string method, JsonElement parameters)
    {
        if (method == "initialize")
        {
            if (phase != Phase.New) throw new RpcError(-32600, "Already initialized");
            parameters.CheckFields(["protocolVersion", "capabilities", "clientInfo"], "_meta");
            if (parameters.GetProperty("protocolVersion").ValueKind != JsonValueKind.String ||
                parameters.GetProperty("capabilities").ValueKind != JsonValueKind.Object ||
                parameters.GetProperty("clientInfo").ValueKind != JsonValueKind.Object)
                throw RpcError.InvalidParams();
            phase = Phase.Initializing;
            return new
            {
                protocolVersion = "2025-06-18", capabilities = new { tools = new { } },
                serverInfo = new { name = "GodotMBToolset", version = "1.0.0" }
            };
        }
        if (phase != Phase.Ready) throw new RpcError(-32002, "Server not initialized");
        if (method == "tools/list")
        {
            parameters.CheckFields([], "_meta");
            return Tools.List();
        }
        if (method != "tools/call") throw new RpcError(-32601, "Method not found");

        parameters.CheckFields(["name"], "arguments", "_meta");
        var name = parameters.GetProperty("name");
        if (name.ValueKind != JsonValueKind.String) throw RpcError.InvalidParams();
        var args = parameters.TryGetProperty("arguments", out var arguments) ? arguments : Empty;
        var tool = name.GetString()!;
        Tools.CheckArguments(tool, args);
        try { return Result(session.Call(tool, args)); }
        catch (StaleRevisionException ex)
        {
            return Result(new { code = "stale_revision", expected_revision = ex.Expected, actual_revision = ex.Actual }, true);
        }
        catch (ToolFailure ex) { return Failure(ex.Message); }
        catch (StagedParseException) { return Failure("staged_parse_failed"); }
        catch (ExportBlockedException) { return Failure("export_blocked"); }
        catch (KeyNotFoundException) { return Failure("unknown_object"); }
        catch (TerrainCodeException ex) { return Failure(ex.Code); }
        catch (HeightBaselineConfirmationException ex) { return Failure(ex.Code); }
        catch (TerrainBrushException ex) { return Failure(ex.Code); }
        catch (NavMeshException ex) { return Failure(ex.Code); }
        catch (ArgumentOutOfRangeException) when (tool == "preview") { return Failure("invalid_position"); }
        catch (InvalidOperationException)
        {
            return Failure("invalid_operation");
        }
        catch (Exception ex) when (ex is InvalidDataException or JsonException or OverflowException)
        {
            return Failure("invalid_data");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentOutOfRangeException)
        {
            return Failure("io_error");
        }
    }

    private static string Error(object? id, int code, string message) =>
        JsonSerializer.Serialize(new { jsonrpc = "2.0", id, error = new { code, message } });

    private static object Failure(string code) => Result(new { code }, true);

    private static object Result(object value, bool isError = false)
    {
        var structuredContent = JsonSerializer.SerializeToElement(value, DomainJson);
        return new { isError, structuredContent, content = new[] { new { type = "text", text = structuredContent.GetRawText() } } };
    }
}
