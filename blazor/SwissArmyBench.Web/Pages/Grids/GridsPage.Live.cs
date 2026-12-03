using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>The live notices a table's view follows (the classic main.ts onLiveNotice): a table opened, closed or
/// renamed elsewhere (the list again), a grid changed by the agent or another window (its view again, said), a
/// compare started by the Key Finder or the agent (the two grids side by side).</summary>
public partial class GridsPage
{
    // The tab row read again once the notices settle: many come together (a project opening reads every table;
    // each read the tabs and drew the page again: 2026-12-01).
    private const int SettleMilliseconds = 120;

    private CancellationTokenSource? _settling;

    private async Task SettleAsync()
    {
        _settling?.Cancel();
        _settling = new CancellationTokenSource();
        try
        {
            await Task.Delay(SettleMilliseconds, _settling.Token);
        }
        catch (TaskCanceledException)
        {
            return;
        }
        await LoadAsync();
        StateHasChanged();
    }

    private void OnNotice(Notice notice)
    {
        FollowDiskMark(notice);
        HeardHistory(notice);
        HeardSwap(notice);
        var mine = notice.Text("grid") is { } grid && _infos.ContainsKey(grid);
        if (notice.Type == "grid_shown")
        {
            // A table arrived (its script's tab comes forward on the Workbench, its host's): the list of tables
            // again, for Compare with….
            _ = InvokeAsync(SettleAsync);
        }
        else if (notice.Type.StartsWith("dataset_", StringComparison.Ordinal) || notice.Type is "grid_closed" or "table_connection")
        {
            if (notice.Type == "dataset_updated" && notice.Text("dataset") is { } dataset && _info?.Dataset == dataset)
            {
                _ = Notes.SayAsync($"{dataset} updated to version {notice.Number("version")}.");
            }
            _ = InvokeAsync(SettleAsync);
        }
        else if (notice.Type == "grid_updated" && mine && notice.Text("by") != ApiClient.ClientId)
        {
            _ = InvokeAsync(async () =>
            {
                await ReloadInfoAsync();
                foreach (var (id, pane) in Panes.Where(p => _infos.ContainsKey(p.Key)))
                {
                    await (pane.Grid?.RefreshAsync(_infos[id].Columns) ?? Task.CompletedTask);
                }
                if (notice.Text("by") == "agent")
                {
                    _ = Notes.SayAsync("The agent changed this table's view.");
                }
                await RecountCompareAsync();
            });
        }
        else if (notice.Type is "file_changed" or "sandbox_changed" or "project_changed")
        {
            _ = InvokeAsync(async () =>
            {
                await LoadMarksAsync();
                StateHasChanged();
            });
        }
        else if (notice.Type == "process_error")
        {
            // A Python session's table that did not arrive (the classic openMenu.ts): said, with its reason.
            var from = notice.Text("label") is { Length: > 0 } label ? label : "Python";
            _ = Notes.SayAsync($"{notice.Text("name") ?? "A table"} did not open from {from}: {notice.Text("message") ?? "no reason given"}");
        }
        else if (notice.Type == "compare_shown" && notice.Text("compare") is { } shown)
        {
            _ = InvokeAsync(() => ShowCompareAsync(shown));
        }
    }
}
