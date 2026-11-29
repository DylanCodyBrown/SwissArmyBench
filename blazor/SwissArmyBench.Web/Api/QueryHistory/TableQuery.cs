namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>GET /queries/table/{name}: a table's last making run, who made it, and how out of date it is.</summary>
public sealed record TableQuery(
    string Table,
    HistoryEntry Entry,
    string Formatted,
    string Maker,
    string? Script,
    string? CheckedAt,
    int Runs,
    IReadOnlyList<StaleLine> Lines,
    bool Stale,
    string Reason);
