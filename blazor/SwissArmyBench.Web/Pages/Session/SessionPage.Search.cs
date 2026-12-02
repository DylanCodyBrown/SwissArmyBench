using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.History;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>History's comments (add, edit, resolve, delete; each node's read again after) and its one search box
/// (typed or Enter, Escape clears; the tree opens to the matches and back again).</summary>
public partial class SessionPage
{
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
}
