using System.Text.Json;

using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Web;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Api.History;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>History's tree: what is open (remembered per project in this browser, a convenience only), a session's
/// changes and a node's comments read as it unfolds, the search that opens the branches holding a match, a change
/// opened beside the tree, the keyboard, Release a new version.</summary>
public partial class SessionPage
{
    private const int TypingPause = 300;

    private readonly HistoryView _view = new();
    private string _query = string.Empty;
    private string _mode = "hybrid";
    private IReadOnlyList<string> _terms = [];
    private HashSet<string> _matched = [];
    private string? _focus;
    private HistoryChangeView? _shown;
    private ReleasesStatus? _release;
    private bool _releasing;
    private Timer? _typing;

    private string RememberKey => $"history.open:{_view.Tree?.Project ?? string.Empty}";

    private async Task LoadAsync()
    {
        try
        {
            _view.Tree = await History.TreeAsync();
            _view.Defaults();
            _focus ??= _view.Tree.Releases.Count > 0 ? HistoryView.ReleaseKey(_view.Tree.Releases[0]) : null;
            if (await Js.InvokeAsync<string?>("sab.recall", RememberKey) is { Length: > 0 } kept)
            {
                foreach (var key in JsonSerializer.Deserialize<string[]>(kept) ?? [])
                {
                    _view.Opened.Add(key);
                }
            }
            await ReadOpenedAsync();
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
        await ReleaseStatusAsync();
        Report();
    }

    private async Task ReloadAsync()
    {
        try
        {
            _view.Tree = await History.TreeAsync();
            if (_view.Searching)
            {
                await SearchAsync();
                return;
            }
            await ReadOpenedAsync();
        }
        catch (ApiException error)
        {
            _error = error;
        }
        await ReleaseStatusAsync();
    }

    private async Task ReleaseStatusAsync()
    {
        try
        {
            _release = _view.Tree?.Project is null ? null : await Git.ReleasesAsync();
        }
        catch (ApiException)
        {
            _release = null; // no Releases here: no button
        }
    }

    /// <summary>Every open session's changes and every open node's comments read (again).</summary>
    private async Task ReadOpenedAsync()
    {
        foreach (var release in _view.Releases())
        {
            if (_view.IsOpen(HistoryView.ReleaseKey(release)))
            {
                _view.Comments[HistoryView.ReleaseKey(release)] = (await History.ReleaseAsync(release.Id.Length == 0 ? string.Empty : release.Version)).Comments;
            }
            foreach (var session in release.Sessions ?? [])
            {
                if (_view.IsOpen(HistoryView.SessionKey(session, release)))
                {
                    await ReadSessionAsync(session, release);
                }
            }
        }
    }

    private async Task ReadSessionAsync(HistorySession session, HistoryRelease release)
    {
        var view = await History.SessionAsync(session.Id, release.Id.Length == 0 ? "unreleased" : release.Version);
        var key = HistoryView.SessionKey(session, release);
        if (!_view.Searching)
        {
            _view.Changes[key] = view.Changes;
        }
        _view.Comments[key] = view.Comments;
    }

    private async Task RememberAsync()
    {
        if (!_view.Searching)
        {
            await Js.InvokeVoidAsync("sab.remember", RememberKey, JsonSerializer.Serialize(_view.Opened));
        }
        Report();
    }

    private async Task ToggleAsync(HistoryRow row)
    {
        _focus = row.Key;
        _view.Toggle(row.Key);
        var opening = _view.IsOpen(row.Key);
        try
        {
            if (opening && row is { Kind: "release", Release: { } release })
            {
                _view.Comments[row.Key] = (await History.ReleaseAsync(release.Id.Length == 0 ? string.Empty : release.Version)).Comments;
            }
            else if (opening && row is { Kind: "session", Session: { } session, Release: { } under })
            {
                await ReadSessionAsync(session, under);
            }
            else if (row is { Kind: "change", Change: { } change })
            {
                await (opening ? OpenChangeAsync(change) : Task.CompletedTask);
            }
        }
        catch (ApiException error)
        {
            _error = error;
        }
        await RememberAsync();
    }

    private async Task OpenChangeAsync(HistoryChange change)
    {
        _shown = await History.ChangeAsync(change.Id);
        _view.Comments[HistoryView.ChangeKey(change)] = _shown.Comments;
        _view.Opened.Add(HistoryView.ChangeKey(change));
    }

    private void CloseChange() => _shown = null;

    private int CommentCount(string key) => _view.Comments.GetValueOrDefault(key)?.Count ?? 0;

    private IReadOnlyList<HistoryComment> CommentsOf(string key) => _view.Comments.GetValueOrDefault(key) ?? [];

    // ===== comments =====

    private static (string On, string Target) Target(HistoryRow row) => row switch
    {
        { Change: { } change } => ("change", change.Id),
        { Session: { } session } => ("session", session.Id),
        { Release: { } release } => ("release", release.Id),
        _ => ("release", string.Empty),
    };

    private async Task CommentDoneAsync(HistoryRow row, Func<Task> work)
    {
        try
        {
            await work();
            await RefreshCommentsAsync(row);
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task RefreshCommentsAsync(HistoryRow row)
    {
        var (on, target) = Target(row);
        _view.Comments[row.Parent] = on switch
        {
            "change" => (await History.ChangeAsync(target)).Comments,
            "session" => (await History.SessionAsync(target, null)).Comments,
            _ => (await History.ReleaseAsync(row.Release is { Id.Length: > 0 } r ? r.Version : string.Empty)).Comments,
        };
    }

    private Task CommentAsync(HistoryRow row, string words) =>
        CommentDoneAsync(row, () => History.CommentAsync(Target(row).On, Target(row).Target, words));

    private Task EditCommentAsync(HistoryRow row, (string Id, string Words) edit) =>
        CommentDoneAsync(row, () => History.EditCommentAsync(edit.Id, edit.Words));

    private Task ResolveCommentAsync(HistoryRow row, (string Id, bool Reopen) resolve) =>
        CommentDoneAsync(row, () => History.ResolveCommentAsync(resolve.Id, resolve.Reopen));

    private Task DeleteCommentAsync(HistoryRow row, string id) => CommentDoneAsync(row, () => History.DeleteCommentAsync(id));

    // ===== the search =====

    private void QueryAsync(ChangeEventArgs e)
    {
        _query = e.Value?.ToString() ?? string.Empty;
        _typing?.Dispose();
        _typing = new Timer(_ => InvokeAsync(async () =>
        {
            await SearchAsync();
            StateHasChanged();
        }), null, TypingPause, Timeout.Infinite);
    }

    private async Task SearchKeyAsync(KeyboardEventArgs e)
    {
        if (e.Key == "Enter")
        {
            _typing?.Dispose();
            await SearchAsync();
        }
        else if (e.Key == "Escape")
        {
            await ClearSearchAsync();
        }
    }

    private async Task SearchAsync()
    {
        if (_query.Trim().Length == 0)
        {
            await ClearSearchAsync();
            return;
        }
        try
        {
            var found = await History.SearchAsync(_query.Trim(), _mode);
            _view.Search(found);
            _terms = HistoryMarks.Terms(_query);
            _matched = _view.Matched();
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
        Report();
    }

    private async Task ClearSearchAsync()
    {
        _query = string.Empty;
        _terms = [];
        _matched = [];
        _view.ClearSearch();
        await ReadOpenedAsync();
        Report();
    }

    private Task ModeAsync(ChangeEventArgs e)
    {
        _mode = e.Value?.ToString() ?? "hybrid";
        return _query.Trim().Length > 0 ? SearchAsync() : Task.CompletedTask;
    }

    private async Task ShowAllAsync(ChangeEventArgs e)
    {
        _view.ShowAll = e.Value is true;
        await ReadOpenedAsync();
    }

    private static string FoundWords(HistorySearch found) =>
        found.Count == 0 ? "Nothing in this project's history matches." : $"{found.Count} {(found.Count == 1 ? "change matches" : "changes match")}.";

    private async Task ExpandAllAsync()
    {
        _view.ExpandAll();
        await ReadOpenedAsync();
        await RememberAsync();
    }

    private async Task CollapseAllAsync()
    {
        _view.CollapseAll();
        await RememberAsync();
    }

    // ===== the keyboard: arrows move, Left and Right fold and unfold, Enter opens a change, Escape clears =====

    private async Task TreeKeyAsync(KeyboardEventArgs e)
    {
        var rows = _view.Rows(_view.Tree?.Project is not null).Where(r => r.Kind is "release" or "session" or "change").ToList();
        if (rows.Count == 0)
        {
            return;
        }
        var at = Math.Max(0, rows.FindIndex(r => r.Key == _focus));
        var row = rows[at];
        switch (e.Key)
        {
            case "ArrowDown":
                _focus = rows[Math.Min(at + 1, rows.Count - 1)].Key;
                break;
            case "ArrowUp":
                _focus = rows[Math.Max(at - 1, 0)].Key;
                break;
            case "ArrowRight" when !_view.IsOpen(row.Key):
            case "ArrowLeft" when _view.IsOpen(row.Key):
                await ToggleAsync(row);
                break;
            case "Enter" when row.Change is { } change:
                await OpenChangeAsync(change);
                break;
            case "Escape":
                await ClearSearchAsync();
                break;
            default:
                return;
        }
        await Js.InvokeVoidAsync("sab.focus", $".history-tree [data-key='{_focus}']");
    }

    private async Task NameAsync(HistorySession session, string name)
    {
        try
        {
            await History.NameSessionAsync(session.Id, name);
            await ReloadAsync();
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    // ===== restore, release =====

    private async Task RestoreAsync(string change)
    {
        try
        {
            await History.RestoreAsync(change);
            _ = Notes.SayAsync("Restored: the file is as it was before that change.");
            _shown = null;
            await ReloadAsync();
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task ReleasedAsync(ReleaseMade made)
    {
        _releasing = false;
        _ = Notes.SayAsync(made.Words);
        await ReloadAsync();
    }

    /// <summary>What the page shows may have changed (app_screen reads ScreenPart when it next sends).</summary>
    private void Report() => Screen.Touch();

    /// <summary>What the page shows, for the agent's app_screen: the groups open, the search's match count and
    /// mode (never its words), the change shown.</summary>
    private Dictionary<string, object?> ScreenPart() => new()
    {
        ["history"] = new Dictionary<string, object?>
        {
            ["project"] = _view.Tree?.Project is { } folder ? ProjectName(folder) : null,
            ["open"] = _view.OpenNames(),
            ["searching"] = _view.Searching,
            ["matches"] = _view.Found?.Count,
            ["mode"] = _mode,
            ["change"] = _shown?.Change.Id,
            ["diff"] = _shown is not null,
            ["follow"] = _follow,
            ["note"] = _view.Found?.Note is { Length: > 0 } ? "keywords only" : null,
        },
    };
}
