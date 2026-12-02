namespace SwissArmyBench.Web.Api.History;

/// <summary>A run of lines (1-based, inclusive) last changed by one change: who (the agent's model name, marked),
/// when, the change's line, its session's title, the comments on it. No change: older than the history.</summary>
public sealed record HistoryLineRange(
    int From,
    int To,
    string? Change = null,
    string Who = "",
    bool Agent = false,
    string? Session = null,
    string Title = "",
    string? When = null,
    string Words = "",
    int Comments = 0);
