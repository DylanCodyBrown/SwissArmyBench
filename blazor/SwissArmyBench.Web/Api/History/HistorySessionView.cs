namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history/sessions/{id}: the session, its changes in time order, its comments.</summary>
public sealed record HistorySessionView(
    HistorySession Session,
    IReadOnlyList<HistoryChange> Changes,
    IReadOnlyList<HistoryComment> Comments);
