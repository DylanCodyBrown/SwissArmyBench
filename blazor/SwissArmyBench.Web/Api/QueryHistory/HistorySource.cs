namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>Where a query run came from: a file and its line, a notebook's cell, the agent, a reopening...</summary>
public sealed record HistorySource(
    string Kind,
    string? Path = null,
    int? Line = null,
    int? Cell = null,
    string? Table = null);
