namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history/releases/{version}: the release and its comments.</summary>
public sealed record HistoryReleaseView(string Version, string Id, IReadOnlyList<HistoryComment> Comments);
