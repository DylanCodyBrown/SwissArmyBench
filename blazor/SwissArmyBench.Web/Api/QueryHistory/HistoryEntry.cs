namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>One query run of the history (routes_query_history.py): its text as written, never a row or a value.</summary>
public sealed record HistoryEntry(
    string Id,
    string RanAt,
    string Text,
    string Language,
    string? Connection,
    HistorySource Source,
    string Who,
    int Ms,
    int? Rows,
    string? Error,
    string? Table,
    string FirstLine,
    string From,
    string Ago,
    bool Made);
