using SwissArmyBench.Web.Api.History;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>
/// History's one collapsible tree (the owner, 2026-12-02: "It should be collapsible based on the groupings I gave
/// you. And open up those groupings when the search finds something"): release, session, change, comment. What is
/// open is a set of keys; the rows drawn are the open branches flattened in order, so the keyboard moves through
/// the same list the page shows. A search opens exactly the branches that hold a match; clearing it puts back what
/// was open before.
/// </summary>
public sealed class HistoryView
{
    public const string Live = "live";

    private HashSet<string>? _beforeSearch;

    public HistoryTree? Tree { get; set; }

    public HistorySearch? Found { get; private set; }

    public HashSet<string> Opened { get; private set; } = [];

    /// <summary>Each session's changes as loaded, by its key (its id and the release it is drawn under).</summary>
    public Dictionary<string, IReadOnlyList<HistoryChange>> Changes { get; } = [];

    /// <summary>Each node's comments as loaded (r:, s:, c: keys).</summary>
    public Dictionary<string, IReadOnlyList<HistoryComment>> Comments { get; } = [];

    /// <summary>During a search: every group shown (the matches' branches open), not only the matching ones.</summary>
    public bool ShowAll { get; set; }

    public bool Searching => Found is not null;

    public static string ReleaseKey(HistoryRelease release) => $"r:{release.Id}";

    public static string SessionKey(HistorySession session, HistoryRelease release) => $"s:{session.Id}@{release.Id}";

    public static string ChangeKey(HistoryChange change) => $"c:{change.Id}";

    public bool IsOpen(string key) => Opened.Contains(key);

    /// <summary>The default: Unreleased and the sessions open now, and this sitting's log.</summary>
    public void Defaults()
    {
        Opened = [Live];
        if (Tree?.Releases is { Count: > 0 } releases)
        {
            var unreleased = releases[0];
            Opened.Add(ReleaseKey(unreleased));
            foreach (var session in unreleased.Sessions ?? [])
            {
                if (Tree.Open?.Contains(session.Id) == true)
                {
                    Opened.Add(SessionKey(session, unreleased));
                }
            }
        }
    }

    public void Toggle(string key)
    {
        if (!Opened.Remove(key))
        {
            Opened.Add(key);
        }
    }

    public void ExpandAll()
    {
        foreach (var release in Releases())
        {
            Opened.Add(ReleaseKey(release));
            foreach (var session in release.Sessions ?? [])
            {
                Opened.Add(SessionKey(session, release));
            }
        }
        Opened.Add(Live);
    }

    public void CollapseAll() => Opened.Clear();

    /// <summary>A search's answer: exactly the branches holding a match open; what was open before kept to put back.</summary>
    public void Search(HistorySearch found)
    {
        _beforeSearch ??= [.. Opened];
        Found = found;
        Opened = [];
        foreach (var release in found.Results)
        {
            Opened.Add(ReleaseKey(release));
            foreach (var session in release.Sessions ?? [])
            {
                Opened.Add(SessionKey(session, release));
                Changes[SessionKey(session, release)] = session.Found ?? [];
            }
        }
    }

    /// <summary>The search cleared: the tree as it was before it.</summary>
    public void ClearSearch()
    {
        if (_beforeSearch is { } before)
        {
            Opened = before;
        }
        _beforeSearch = null;
        Found = null;
        ShowAll = false;
        foreach (var key in Changes.Keys.ToList())
        {
            Changes.Remove(key);
        }
    }

    /// <summary>The releases drawn: the search's (only the matching groups), else the whole tree.</summary>
    public IReadOnlyList<HistoryRelease> Releases() => Found is { } found && !ShowAll ? found.Results : Tree?.Releases ?? [];

    /// <summary>Every row drawn, in order: the open branches flattened (the keyboard moves through this list).</summary>
    public List<HistoryRow> Rows(bool live)
    {
        var rows = new List<HistoryRow>();
        foreach (var release in Releases())
        {
            var key = ReleaseKey(release);
            rows.Add(new HistoryRow(key, "release", 1, release));
            if (!IsOpen(key))
            {
                continue;
            }
            if (live && release.Id.Length == 0 && !Searching)
            {
                rows.Add(new HistoryRow(Live, "live", 2));
            }
            rows.Add(new HistoryRow($"m:{key}", "comments", 2, release, Parent: key));
            foreach (var session in release.Sessions ?? [])
            {
                AddSession(rows, release, session);
            }
        }
        return rows;
    }

    private void AddSession(List<HistoryRow> rows, HistoryRelease release, HistorySession session)
    {
        var key = SessionKey(session, release);
        rows.Add(new HistoryRow(key, "session", 2, release, session));
        if (!IsOpen(key))
        {
            return;
        }
        rows.Add(new HistoryRow($"m:{key}", "comments", 3, release, session, Parent: key));
        foreach (var change in Changes.GetValueOrDefault(key) ?? [])
        {
            var changeKey = ChangeKey(change);
            rows.Add(new HistoryRow(changeKey, "change", 3, release, session, change));
            if (IsOpen(changeKey))
            {
                rows.Add(new HistoryRow($"m:{changeKey}", "comments", 4, release, session, change, changeKey));
            }
        }
    }

    /// <summary>The matching changes' ids during a search (their lines marked).</summary>
    public HashSet<string> Matched() =>
        [.. (Found?.Results ?? []).SelectMany(r => r.Sessions ?? []).SelectMany(s => s.Found ?? []).Select(c => c.Id)];

    /// <summary>The open groups' names for the screen's state (release versions, session and change ids).</summary>
    public IReadOnlyList<string> OpenNames() => [.. Opened.Where(k => k != Live).Order(StringComparer.Ordinal).Take(50)];
}
