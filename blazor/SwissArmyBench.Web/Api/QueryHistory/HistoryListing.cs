namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>GET /queries/history: the runs, newest first; how many are kept, where (project or memory).</summary>
public sealed record HistoryListing(
    IReadOnlyList<HistoryEntry> Entries,
    int Count,
    string KeptIn,
    IReadOnlyList<string> Connections);
