using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>
/// A table read from a file that changed on disk (the classic fileChanged.ts: its tab's dot, its pane's Changed on
/// disk with Reload and Not now). (A sandbox table's grid, its bar and its cells edited in place, went with the data
/// sandbox, 2027-01-01.)
/// </summary>
public partial class GridsPage
{
    private HashSet<string> _changedOnDisk = [];
    private bool _diskMarksRead;

    /// <summary>Which files changed on disk, once, as the page opens: the notices keep the marks after that
    /// (file_changed sets or clears one; a table read again clears its own).</summary>
    private async Task LoadMarksAsync()
    {
        try
        {
            var listing = await Api.GetAsync<DatasetsAnswer>("/datasets");
            Status.SetBudget(listing.Budget.Warn ? $"{listing.Budget.Used} of {listing.Budget.Total} of data" : null,
                listing.Budget.TotalBytes > 0 ? (int)Math.Round(100.0 * listing.Budget.UsedBytes / listing.Budget.TotalBytes) : 0);
            if (!_diskMarksRead)
            {
                _changedOnDisk = listing.Datasets.Where(d => d.ChangedOnDisk).Select(d => d.Name).ToHashSet();
                _diskMarksRead = true;
            }
        }
        catch (ApiException)
        {
            // The marks are a convenience: the grids work without them.
        }
        await LoadStaleAsync();
        await LoadReadingAsync();
    }

    /// <summary>A notice about a table's file: its mark set or cleared.</summary>
    private void FollowDiskMark(Notice notice)
    {
        if (notice.Text("dataset") is not { } dataset)
        {
            return;
        }
        if (notice.Type == "file_changed" && notice.Flag("changed") == true)
        {
            _changedOnDisk.Add(dataset);
        }
        else if (notice.Type is "file_changed" or "dataset_updated" or "dataset_closed")
        {
            _changedOnDisk.Remove(dataset);
        }
    }

    /// <summary>Reload: the table read again from its file, its grids and their steps kept; Not now leaves it.</summary>
    private async Task ReloadFromDiskAsync(string dataset, bool notNow)
    {
        try
        {
            await Api.PostAsync($"/datasets/{ApiClient.Part(dataset)}/reload", notNow ? new { not_now = true } : new { });
            if (notNow)
            {
                _changedOnDisk.Remove(dataset);
            }
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }
}
