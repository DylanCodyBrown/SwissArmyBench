namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>POST /connections/{name}/lake/browse {action: find}: every Delta table under a path, or the look
/// cancelled.</summary>
public sealed record LakeFound(
    string Path,
    IReadOnlyList<FoundDeltaTable> Tables,
    string Words,
    int Depth = 0,
    bool Truncated = false,
    bool Cancelled = false);
