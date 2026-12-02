using SwissArmyBench.Web.Api.QueryHistory;

namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history/changes/{id}: the change, its two sides (the query history's diff's shape), a data file's
/// fingerprints instead, its session, its release, its comments.</summary>
public sealed record HistoryChangeView(
    HistoryChange Change,
    HistoryDiff Sides,
    HistorySession? Session,
    string Release,
    IReadOnlyList<HistoryComment> Comments,
    IReadOnlyDictionary<string, System.Text.Json.JsonElement>? Fingerprints = null);
