using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.History;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench.Docs;

/// <summary>A block's last change in the rendered Markdown (the Scripts page's Read view and a pinned document full
/// screen; per-line history, 2026-12-02): hovering a block says who last changed it (the agent's model name, marked),
/// when, the change's line and its session, from the history's cache, read again as the history changes.</summary>
public partial class MarkdownReader
{
    private IReadOnlyList<HistoryLineRange> _lineRanges = [];
    private bool _linesFollowed;

    [Inject]
    private HistoryClient LinesHistory { get; set; } = default!;

    [Inject]
    private LiveUpdates LinesLive { get; set; } = default!;

    private async Task ReadLinesAsync()
    {
        if (!_linesFollowed)
        {
            _linesFollowed = true;
            LinesLive.NoticeArrived += OnLinesNotice;
        }
        if (Path is not { Length: > 0 } path)
        {
            return;
        }
        try
        {
            _lineRanges = (await LinesHistory.LinesAsync(path)).Lines;
        }
        catch (ApiException)
        {
            _lineRanges = []; // no project, or a file outside it
        }
    }

    private void OnLinesNotice(Notice notice)
    {
        if (notice.Type == "history_changed")
        {
            _ = InvokeAsync(async () =>
            {
                await ReadLinesAsync();
                StateHasChanged();
            });
        }
    }

    private void UnfollowLines()
    {
        if (_linesFollowed)
        {
            LinesLive.NoticeArrived -= OnLinesNotice;
        }
    }

    /// <summary>A block's hover: its newest last change among its lines.</summary>
    private string? LastChangeOf(MarkdownBlock block)
    {
        var end = EndOf(block);
        var newest = _lineRanges
            .Where(r => r.To >= block.Line && r.From <= end)
            .OrderByDescending(r => r.When ?? string.Empty, StringComparer.Ordinal)
            .FirstOrDefault();
        if (newest is null)
        {
            return null;
        }
        var who = newest.Agent ? $"{newest.Who} · agent" : newest.Who;
        var when = DateTimeOffset.TryParse(newest.When, out var at) ? $", {TimeAgo.Exact(at)}" : string.Empty;
        return $"Last changed by {who}{when}: {newest.Words} (session: {newest.Title})";
    }
}
