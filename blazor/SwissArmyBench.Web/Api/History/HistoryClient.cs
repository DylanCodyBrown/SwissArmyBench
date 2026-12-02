using SwissArmyBench.Web.Api.QueryHistory;

namespace SwissArmyBench.Web.Api.History;

/// <summary>
/// The project's history (server/routes_history.py; the owner, 2026-12-02): release, session, change and comment of
/// the open project only; one search (words and meaning); comments; a session's name; Restore.
/// </summary>
public sealed class HistoryClient
{
    private readonly ApiClient _api;

    public HistoryClient(ApiClient api)
    {
        _api = api;
    }

    public Task<HistoryTree> TreeAsync() => _api.GetAsync<HistoryTree>("/history");

    public Task<HistorySessionView> SessionAsync(string id, string? release) =>
        _api.GetAsync<HistorySessionView>($"/history/sessions/{ApiClient.Part(id)}{(release is null ? string.Empty : $"?release={ApiClient.Part(release)}")}");

    public Task<HistoryChangeView> ChangeAsync(string id) => _api.GetAsync<HistoryChangeView>($"/history/changes/{ApiClient.Part(id)}");

    public Task<HistoryReleaseView> ReleaseAsync(string version) =>
        _api.GetAsync<HistoryReleaseView>($"/history/releases/{ApiClient.Part(version.Length == 0 ? "unreleased" : version)}");

    /// <summary>A file's lines, each run with its last change (the history's cache: quick).</summary>
    public Task<HistoryLines> LinesAsync(string path) => _api.GetAsync<HistoryLines>($"/history/lines?path={ApiClient.Part(path)}");

    public Task<HistorySearch> SearchAsync(string words, string mode = "hybrid") =>
        _api.GetAsync<HistorySearch>($"/history/search?q={ApiClient.Part(words)}&mode={ApiClient.Part(mode)}");

    /// <summary>A comment on a change, a session or a release (<paramref name="on"/>: change, session, release).</summary>
    public Task<HistoryComment> CommentAsync(string on, string target, string words) =>
        _api.PostAsync<HistoryComment>("/history/comments", new Dictionary<string, string> { [on] = target.Length == 0 ? "unreleased" : target, ["words"] = words });

    public Task EditCommentAsync(string id, string words) => _api.PostAsync("/history/comments/edit", new { id, words });

    public Task DeleteCommentAsync(string id) => _api.PostAsync("/history/comments/delete", new { id });

    public Task ResolveCommentAsync(string id, bool reopen) => _api.PostAsync("/history/comments/resolve", new { id, reopen });

    public Task NameSessionAsync(string session, string name) => _api.PostAsync("/history/sessions/name", new { session, name });

    public Task RestoreAsync(string change) => _api.PostAsync("/history/restore", new { change });

    /// <summary>A change's two sides as the query history's diff shows them, each labelled with when (and, after, who).</summary>
    public static HistoryDiff Labelled(HistoryChangeView view)
    {
        var sides = view.Sides;
        var by = view.Session is { } session ? (session.Agent ? $"{session.Who} · agent" : session.Who) : string.Empty;
        var before = sides.Left.When is { Length: > 0 } was ? $"Before, {Clock(was)}" : "Before";
        var after = string.Join(", ", new[] { "After", Clock(sides.Right.When ?? string.Empty), by }.Where(p => p.Length > 0));
        return sides with { Left = sides.Left with { Label = before, When = null }, Right = sides.Right with { Label = after, When = null } };
    }

    private static string Clock(string when) =>
        DateTimeOffset.TryParse(when, System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.AssumeUniversal, out var at)
            ? at.ToLocalTime().ToString("HH:mm", System.Globalization.CultureInfo.InvariantCulture)
            : string.Empty;
}
