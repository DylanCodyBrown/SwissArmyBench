namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>GET /queries/history/diff: the query as it ran beside its script now (or a later run), with Git's count.</summary>
public sealed record HistoryDiff(
    DiffSide Left,
    DiffSide Right,
    string File,
    string Language,
    int Added,
    int Removed,
    string Words);
