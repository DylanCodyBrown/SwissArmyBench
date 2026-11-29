namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>The query history (routes_query_history.py): the runs, a table's query and how out of date it is, Check
/// now, Open as script, Diff, Copy and Run again.</summary>
public sealed class QueryHistoryClient
{
    private readonly ApiClient _api;

    public QueryHistoryClient(ApiClient api)
    {
        _api = api;
    }

    /// <summary>The runs, newest first: words, filters (made, failed, agent), a connection, a table.</summary>
    public Task<HistoryListing> ListAsync(string? search = null, IEnumerable<string>? filters = null, string? connection = null, string? table = null)
    {
        var query = new List<string>();
        Add(query, "search", search);
        Add(query, "filter", filters is null ? null : string.Join(",", filters));
        Add(query, "connection", connection);
        Add(query, "table", table);
        return _api.GetAsync<HistoryListing>("/queries/history" + (query.Count > 0 ? "?" + string.Join("&", query) : string.Empty));
    }

    public Task<TableQuery> TableAsync(string table) => _api.GetAsync<TableQuery>($"/queries/table/{ApiClient.Part(table)}");

    public Task<TableQuery> CheckAsync(string table) => _api.PostAsync<TableQuery>($"/queries/table/{ApiClient.Part(table)}/check", new { });

    public Task<StaleTables> StaleAsync() => _api.GetAsync<StaleTables>("/queries/stale");

    public Task<HistoryText> CopyAsync(string id) => _api.GetAsync<HistoryText>($"/queries/history/{ApiClient.Part(id)}/copy");

    /// <summary>The run beside its script now, or beside a later run of the same table (<paramref name="against"/>).</summary>
    public Task<HistoryDiff> DiffAsync(string id, string? against = null) =>
        _api.GetAsync<HistoryDiff>($"/queries/history/diff?a={Uri.EscapeDataString(id)}" + (against is null ? string.Empty : $"&b={Uri.EscapeDataString(against)}"));

    public Task<ScriptOpened> ScriptAsync(string id) => _api.PostAsync<ScriptOpened>("/queries/history/script", new { id });

    public Task<RanAgain> RunAgainAsync(string id) => _api.PostAsync<RanAgain>("/queries/history/run", new { id });

    private static void Add(List<string> query, string key, string? value)
    {
        if (!string.IsNullOrWhiteSpace(value))
        {
            query.Add($"{key}={Uri.EscapeDataString(value)}");
        }
    }
}
