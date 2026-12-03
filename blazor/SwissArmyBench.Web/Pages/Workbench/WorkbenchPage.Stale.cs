using System.Text.Json;

using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.QueryHistory;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

/// <summary>
/// The query history's staleness on the slider (the owner, 2026-11-29, kept by the Workbench, 2026-12-03): a table out
/// of date by its script or its source wears the ring on its tab's Output, the reason on hover, as its tab on the
/// Tables page did.
/// </summary>
public partial class WorkbenchPage
{
    private IReadOnlyDictionary<string, string> _queryStale = new Dictionary<string, string>();

    [Inject]
    private QueryHistoryClient QueryHistory { get; set; } = default!;

    /// <summary>Which tables are out of date, and why (read as the page loads; the notice keeps it after).</summary>
    private async Task LoadQueryStaleAsync()
    {
        if (IsNotebooks)
        {
            return;
        }
        try
        {
            _queryStale = (await QueryHistory.StaleAsync()).Tables;
        }
        catch (ApiException)
        {
            // The ring is a convenience: the slider works without it.
        }
    }

    /// <summary>The query_history notice carries the tables out of date as they are now.</summary>
    private void OnStaleNotice(Notice notice)
    {
        if (IsNotebooks || notice.Type != "query_history" || !notice.Body.TryGetProperty("tables", out var tables) || tables.ValueKind != JsonValueKind.Object)
        {
            return;
        }
        _queryStale = tables.EnumerateObject()
            .Where(p => p.Value.ValueKind == JsonValueKind.String)
            .ToDictionary(p => p.Name, p => p.Value.GetString() ?? string.Empty);
        _ = InvokeAsync(StateHasChanged);
    }

    /// <summary>Why a tab's table is out of date, or null: the table its Output shows, else the one its query file makes.</summary>
    private string? StaleWhy(OpenDocument doc)
    {
        var table = _tableInfo is { } shown && doc == Front && shown.Grid == doc.Grid ? shown.Dataset
            : doc.IsQueryFile ? SqlHeader.TableOf(doc.Path)
            : null;
        return table is not null && _queryStale.TryGetValue(table, out var why) ? why : null;
    }
}
