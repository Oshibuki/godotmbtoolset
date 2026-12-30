namespace GodotMBToolset.MapCore;

public enum NavMeshEditKind
{
    SetVertex,
    SetEdge,
    SetFace
}

// Bounded AI mesh edit. Only vertex coordinates, edge endpoint vertex indices,
// and face vertex/edge indices are editable; unknown edge fields and face flags
// stay verbatim so the serializer can preserve them.
public sealed record NavMeshEdit(
    NavMeshEditKind Kind, int Index,
    float X = 0, float Y = 0, float Z = 0,
    int VertexA = 0, int VertexB = 0,
    uint[]? VertexIndices = null, uint[]? EdgeIndices = null);

public sealed class NavMeshException(string code) : Exception(code)
{
    public string Code { get; } = code;
}