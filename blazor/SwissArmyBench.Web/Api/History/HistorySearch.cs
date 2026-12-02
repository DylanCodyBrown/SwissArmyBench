namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history/search: the open project's results grouped release, session, change; the note when the
/// meaning model is not here (keywords only).</summary>
public sealed record HistorySearch(
    string? Project,
    string Mode,
    IReadOnlyList<HistoryRelease> Results,
    int Count,
    string Note = "");
