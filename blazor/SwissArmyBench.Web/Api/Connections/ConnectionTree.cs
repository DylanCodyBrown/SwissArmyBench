namespace SwissArmyBench.Web.Api.Connections;

/// <summary>GET /connections/{name}/tree: its tables as a tree, and its catalog's state. <c>Known</c> "shared": the
/// names are the library's shared catalog's, not read from the source yet.</summary>
public sealed record ConnectionTree(
    string Connection,
    string Kind,
    IReadOnlyList<TreeGroup> Groups,
    CatalogState? State = null,
    string? Known = null);
