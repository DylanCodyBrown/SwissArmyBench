using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.History;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Components;

/// <summary>Each line's last change in the editor of a project's file (the owner, 2026-12-02: per-line history):
/// the gutter's hover says who (the agent's model name, marked), when, the change's line, the session's title and its
/// comments; a click opens the change in History, the tree unfolded to it; "Show who changed each line" tints the
/// lines by session. Read from the history's cache, again when the history changes. A notebook is left out (its
/// file's lines are its JSON, not its cells').</summary>
public partial class CodeEditor
{
    private bool _lines;

    /// <summary>The project's file this editor shows (a script, a .sql or .pq file, a Markdown file's source): its
    /// lines' last changes in the gutter. Null: none (a cell, a blade, a structure).</summary>
    [Parameter]
    public string? HistoryPath { get; set; }

    [Inject]
    private HistoryClient LinesHistory { get; set; } = default!;

    [Inject]
    private LineHistory LineSwitch { get; set; } = default!;

    [Inject]
    private LiveUpdates LinesLive { get; set; } = default!;

    [Inject]
    private NavigationManager LinesNavigation { get; set; } = default!;

    private bool HasLines => HistoryPath is { Length: > 0 } path && !path.EndsWith(".ipynb", StringComparison.OrdinalIgnoreCase);

    private async Task AttachLinesAsync()
    {
        if (!HasLines || _lines)
        {
            return;
        }
        _lines = true;
        LineSwitch.Changed += OnLineSwitch;
        LinesLive.NoticeArrived += OnLinesNotice;
        await ShowLinesAsync();
    }

    private void DetachLines()
    {
        if (_lines)
        {
            LineSwitch.Changed -= OnLineSwitch;
            LinesLive.NoticeArrived -= OnLinesNotice;
        }
    }

    private void OnLineSwitch() => _ = InvokeAsync(ShowLinesAsync);

    private void OnLinesNotice(Notice notice)
    {
        if (notice.Type == "history_changed")
        {
            _ = InvokeAsync(ShowLinesAsync);
        }
    }

    private async Task ShowLinesAsync()
    {
        if (_editor is null || HistoryPath is not { Length: > 0 } path)
        {
            return;
        }
        try
        {
            var found = await LinesHistory.LinesAsync(path);
            await _editor.InvokeVoidAsync("setBlame", found.Lines, LineSwitch.Show);
        }
        catch (ApiException)
        {
            // No project, or a file outside it: no line history to show.
        }
        catch (JSDisconnectedException)
        {
            // The page is closing.
        }
    }

    /// <summary>The gutter's mark or the hover's link: the change opened in History, the tree unfolded to it.</summary>
    [JSInvokable]
    public void OpenHistoryChange(string change) => LinesNavigation.NavigateTo($"history?change={Uri.EscapeDataString(change)}");
}
