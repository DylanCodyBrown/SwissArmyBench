namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>POST /queries/history/run: the table the query made again, and its tab.</summary>
public sealed record RanAgain(string Table, string? Grid = null, int? Rows = null);
