namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>GET /queries/stale (and the query_history notice): each open table out of date, with the reason.</summary>
public sealed record StaleTables(IReadOnlyDictionary<string, string> Tables);
