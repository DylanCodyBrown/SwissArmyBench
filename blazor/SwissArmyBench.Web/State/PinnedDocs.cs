using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Projects;

namespace SwissArmyBench.Web.State;

/// <summary>
/// The open project's pinned Markdown documents (the owner, 2026-12-02: "pin markdown files in the project ... to the
/// project home page"; "it could be a card that pops out"): the cards Home draws, which file is pinned (the Files
/// pane's and a tab's Pin or Unpin), pin, unpin and move, and the one document read full screen now (the agent's
/// app_screen says it). It reads the cards again on the notices that change them: pins_changed, annotations_changed,
/// a file changed, a project opened or closed. Its value raises one Changed.
/// </summary>
public sealed class PinnedDocs : IDisposable
{
    private static readonly HashSet<string> _followed =
    [
        "pins_changed", "annotations_changed", "file_changed", "code_file_moved",
        "project_opened", "project_closed", "project_changed",
    ];

    private readonly PinsClient _client;
    private readonly LiveUpdates _live;
    private readonly Notes _notes;
    private readonly Dictionary<string, string> _views = new(StringComparer.OrdinalIgnoreCase);
    private PinList _list = new();

    public PinnedDocs(PinsClient client, LiveUpdates live, Notes notes)
    {
        _client = client;
        _live = live;
        _notes = notes;
        _live.NoticeArrived += OnNotice;
    }

    public event Action? Changed;

    public IReadOnlyList<PinCard> Cards => _list.Pins;

    /// <summary>How to pin, in words, when nothing is pinned (no button: the Files pane's and a tab's menus pin).</summary>
    public string How => _list.How;

    /// <summary>The open project's folder, or null.</summary>
    public string? Project => _list.Project;

    /// <summary>The pinned document open full screen now (its path relative to the project), or null.</summary>
    public string? Reading { get; private set; }

    public bool Loaded { get; private set; }

    public async Task RefreshAsync()
    {
        try
        {
            Take(await _client.ListAsync());
        }
        catch (ApiException)
        {
            Take(new PinList());
        }
        catch (HttpRequestException)
        {
            // the server is away: the cards stay as they were
        }
    }

    /// <summary>The file's path relative to the project when it is a Markdown file inside it; null otherwise.</summary>
    public string? RelativeOf(string? path)
    {
        if (string.IsNullOrEmpty(path) || Project is not { Length: > 0 } project || !path.EndsWith(".md", StringComparison.OrdinalIgnoreCase))
        {
            return null;
        }
        var top = project.Replace('\\', '/').TrimEnd('/') + "/";
        var whole = path.Replace('\\', '/');
        if (whole.StartsWith(top, StringComparison.OrdinalIgnoreCase))
        {
            return whole[top.Length..];
        }
        return whole.StartsWith('/') || whole.Contains(':', StringComparison.Ordinal) ? null : whole;
    }

    /// <summary>The whole path of a pinned document (its path relative to the project).</summary>
    public string WholeOf(string relative) => Project is { Length: > 0 } project ? $"{project.Replace('\\', '/').TrimEnd('/')}/{relative}" : relative;

    public bool IsPinned(string? path) => RelativeOf(path) is { } relative && Cards.Any(c => string.Equals(c.Path, relative, StringComparison.OrdinalIgnoreCase));

    public Task PinAsync(string path) => ChangeAsync(() => _client.PinAsync(path), $"Pinned {FileName(path)} to the project's Home.");

    public Task UnpinAsync(string path) => ChangeAsync(() => _client.UnpinAsync(path), $"Unpinned {FileName(path)}.");

    public Task MoveAsync(string path, string to) => ChangeAsync(() => _client.MoveAsync(path, to), null);

    /// <summary>The view a pinned document was last read in (Read, Split or Source: preview, split, source).</summary>
    public string ViewOf(string relative) => _views.GetValueOrDefault(relative, "preview");

    public void Remember(string relative, string view)
    {
        _views[relative] = view;
        Changed?.Invoke();
    }

    /// <summary>A pinned document read full screen (null: none), for the screen state.</summary>
    public void Read(string? relative)
    {
        Reading = relative;
        Changed?.Invoke();
    }

    private async Task ChangeAsync(Func<Task<PinList>> change, string? said)
    {
        try
        {
            Take(await change());
            if (said is not null)
            {
                await _notes.SayAsync(said);
            }
        }
        catch (ApiException error)
        {
            await _notes.SayAsync(error.Refusal.Error);
        }
    }

    private static string FileName(string path) => path.Replace('\\', '/').Split('/')[^1];

    private void Take(PinList list)
    {
        (_list, Loaded) = (list, true);
        Changed?.Invoke();
    }

    private void OnNotice(Notice notice)
    {
        if (_followed.Contains(notice.Type) && (notice.Type != "file_changed" || notice.Text("path")?.EndsWith(".md", StringComparison.OrdinalIgnoreCase) == true))
        {
            _ = RefreshAsync();
        }
    }

    public void Dispose() => _live.NoticeArrived -= OnNotice;
}
