namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>GET /queries/history/{id}/copy: the query's text as written (a ${NAME} never resolved).</summary>
public sealed record HistoryText(string Id, string Text, string Language);
