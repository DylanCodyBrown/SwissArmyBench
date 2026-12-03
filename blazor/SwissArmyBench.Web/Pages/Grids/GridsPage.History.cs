using System.Text.Json;

using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.QueryHistory;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>
/// The query history on the Tables page (the owner, 2026-11-29): each tab of a table out of date (its script changed
/// since it ran, or its source has newer data) carries a small mark with the reason on hover; the table in front's
/// query panel says who made it and how out of date it is (QueryShown), and the agent's app_screen reads both.
/// </summary>
public partial class GridsPage
{
    private IReadOnlyDictionary<string, string> _stale = new Dictionary<string, string>();
    private TableQuery? _made;

    [Inject]
    private QueryHistoryClient QueryHistory { get; set; } = default!;

    /// <summary>Which tables are out of date, and why (read as the page loads; the notice keeps it after).</summary>
    private async Task LoadStaleAsync()
    {
        try
        {
            _stale = (await QueryHistory.StaleAsync()).Tables;
        }
        catch (ApiException)
        {
            // The marks are a convenience: the tabs work without them.
        }
    }

    /// <summary>The query_history notice carries the tables out of date as they are now.</summary>
    private void HeardHistory(Notice notice)
    {
        if (notice.Type != "query_history" || !notice.Body.TryGetProperty("tables", out var tables) || tables.ValueKind != JsonValueKind.Object)
        {
            return;
        }
        _stale = tables.EnumerateObject().Where(p => p.Value.ValueKind == JsonValueKind.String).ToDictionary(p => p.Name, p => p.Value.GetString() ?? string.Empty);
        _ = InvokeAsync(StateHasChanged);
    }

    private void MadeShown(TableQuery? made)
    {
        _made = made;
        Screen.Touch();
    }

    /// <summary>The table in front's query in words (the screen's `query`), never its text.</summary>
    private Dictionary<string, object?>? QueryScreen() => _made is { } made && _info?.Dataset == made.Table
        ? new() { ["maker"] = made.Maker, ["lines"] = made.Lines.Select(l => l.Words).ToList(), ["stale"] = made.Stale }
        : null;

    /// <summary>The palette's Diff: the table's query beside its script now (the history's panel has the same).</summary>
    private (string Table, HistoryDiff Diff)? _queryDiff;

    /// <summary>The table in front's query in the palette: the history's actions, as its panel has them.</summary>
    private IEnumerable<PaletteCommand> QueryCommands(string dataset)
    {
        var made = _made is { } m && m.Table == dataset ? m : null;
        var why = made is null ? "This table has no query in the history" : null;
        yield return new("query.open-as-script", "Query", $"Open {dataset}'s query as a script", () => QueryActAsync(made, "script"), WhyNot: why);
        var diffable = made is { Entry.Source.Kind: "file" or "reopen" } ? null : "Its query came from no file to compare with";
        yield return new("query.diff", "Query", $"Diff {dataset}'s query with its script now", () => QueryActAsync(made, "diff"), WhyNot: why ?? diffable);
        yield return new("query.copy", "Query", $"Copy {dataset}'s query", () => QueryActAsync(made, "copy"), WhyNot: why);
        yield return new("query.run-again", "Query", $"Run {dataset}'s query again", () => QueryActAsync(made, "run"), WhyNot: why);
        yield return new("query.check", "Query", $"Check whether {dataset} is out of date", () => QueryActAsync(made, "check"), WhyNot: why);
        yield return new("query.history", "Query", $"{dataset}'s query history", () => QueryActAsync(made, "history"), WhyNot: why);
    }

    private async Task QueryActAsync(TableQuery? made, string action)
    {
        if (made is null)
        {
            return;
        }
        try
        {
            switch (action)
            {
                case "script":
                    var opened = await QueryHistory.ScriptAsync(made.Entry.Id);
                    await Navigate($"workbench?path={Uri.EscapeDataString(opened.Path)}&line={opened.Line}");
                    break;
                case "diff":
                    _queryDiff = (made.Table, await QueryHistory.DiffAsync(made.Entry.Id));
                    StateHasChanged(); // the palette ran it: this page draws its dialog
                    break;
                case "copy":
                    await Js.InvokeAsync<bool>("sab.copy", (await QueryHistory.CopyAsync(made.Entry.Id)).Text);
                    _ = Notes.SayAsync("Copied the query");
                    break;
                case "run":
                    await QueryHistory.RunAgainAsync(made.Entry.Id);
                    break;
                case "check":
                    MadeShown(await QueryHistory.CheckAsync(made.Table));
                    break;
                default:
                    await Js.InvokeAsync<bool>("sab.openWindow", $"connections?queries=&history={Uri.EscapeDataString(made.Table)}", "sab-queries-all", "popup,width=1120,height=720");
                    break;
            }
        }
        catch (ApiException error)
        {
            Notes.Error(error);
        }
    }
}
