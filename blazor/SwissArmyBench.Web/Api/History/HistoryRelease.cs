namespace SwissArmyBench.Web.Api.History;

/// <summary>A release (Unreleased has no id) with the sessions that made its changes. In a search's answer each
/// session carries only what was found.</summary>
public sealed record HistoryRelease(
    string Version,
    string Id,
    string Notes = "",
    string Who = "",
    bool Agent = false,
    string Time = "",
    string Github = "",
    int Changes = 0,
    IReadOnlyList<HistorySession>? Sessions = null);
