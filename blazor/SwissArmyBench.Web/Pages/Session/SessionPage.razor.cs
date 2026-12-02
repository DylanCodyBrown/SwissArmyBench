using System.Globalization;
using System.Text.Json;

using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Api.History;
using SwissArmyBench.Web.Api.SessionLog;
using SwissArmyBench.Web.Navigation;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>History (it was the Session page): this part is this sitting's live log, Follow the agent and the
/// page's frame; SessionPage.History.cs is the tree.</summary>
public partial class SessionPage : IDisposable
{
    /// <summary>Everyone first and by default (the owner, 2026-11-29: the person's own work was hidden under The
    /// agent); the choice is remembered in this browser.</summary>
    internal const string Everyone = "both";

    internal static readonly (string Value, string Label)[] Whose = [(Everyone, "Everyone"), ("user", "Me"), ("agent", "The agent")];

    private List<SessionEntry>? _entries;
    private Exception? _error;
    private string _who = Everyone;
    private bool _changesOnly;
    private bool _follow = true;

    [Inject]
    private SessionLogClient SessionLog { get; set; } = default!;

    [Inject]
    private HistoryClient History { get; set; } = default!;

    [Inject]
    private GitClient Git { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private RailState RailState { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    [Inject]
    private ScreenState Screen { get; set; } = default!;

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    private string Heading => _view.Tree?.Project is { Length: > 0 } folder ? $"History · {ProjectName(folder)}" : "History";

    protected override async Task OnInitializedAsync()
    {
        await Js.InvokeVoidAsync("sab.setTitle", "History");
        _who = await Js.InvokeAsync<string?>("sab.recall", "sessionWho") ?? Everyone;
        Live.NoticeArrived += OnNotice;
        Screen.Show(this, ScreenPart);
        RailState.SessionSeen();
        await LogAsync();
        await LoadAsync();
    }

    private async Task LogAsync()
    {
        try
        {
            var answer = await SessionLog.ListingAsync(_who, _changesOnly);
            _entries = [.. answer.Entries];
            _follow = answer.Follow;
        }
        catch (ApiException error)
        {
            _error = error;
            _entries ??= [];
        }
    }

    private async Task WhoAsync(string who)
    {
        _who = who;
        await Js.InvokeVoidAsync("sab.remember", "sessionWho", who);
        await LogAsync();
    }

    private Task ChangesAsync(bool on)
    {
        _changesOnly = on;
        return LogAsync();
    }

    private async Task FollowAsync(ChangeEventArgs e)
    {
        try
        {
            _follow = (await SessionLog.SetFollowAsync(e.Value is true)).Follow;
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    /// <summary>The time of day an entry was made, in this computer's own time.</summary>
    internal static string TimeOf(string time) =>
        DateTimeOffset.TryParse(time, CultureInfo.InvariantCulture, DateTimeStyles.None, out var when) ? when.ToLocalTime().ToString("HH:mm:ss") : time;

    /// <summary>A release's or a session's day and time, in this computer's own time.</summary>
    internal static string DayOf(string time) =>
        DateTimeOffset.TryParse(time, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var when)
            ? when.ToLocalTime().ToString("d MMM, HH:mm", CultureInfo.CurrentCulture)
            : time;

    /// <summary>How long a session lasted: "4 min", "2 h 10 min".</summary>
    internal static string Duration(int seconds) => seconds switch
    {
        < 60 => "under a minute",
        < 3600 => $"{seconds / 60} min",
        _ => $"{seconds / 3600} h {seconds % 3600 / 60} min",
    };

    private static string ProjectName(string folder) => folder.Replace('\\', '/').TrimEnd('/').Split('/')[^1];

    /// <summary>Where an entry's link goes in this front end: its area's page, with the object named.</summary>
    internal static string? LinkOf(SessionEntry entry) => entry.Area switch
    {
        "grids" when entry.Target?.Grid is { } grid => $"tables?grid={Uri.EscapeDataString(grid)}",
        "grids" when entry.Target?.Dataset is { } dataset => $"tables?table={Uri.EscapeDataString(dataset)}",
        "connections" when entry.Target?.Connection is { } name => $"connections?name={Uri.EscapeDataString(name)}",
        "grids" => "tables",
        "connections" or "analyze" or "erd" or "environment" or "apis" or "notebooks" or "scripts" => entry.Area,
        _ => null,
    };

    internal static string EmptyWords(string who) => who switch
    {
        "user" => "What you open, change and make this sitting shows here, each line a link back to it.",
        "agent" => "What your agent opens, changes and makes this sitting shows here, each line a link back to it.",
        _ => "What you and your agent open, change and make this sitting shows here, each line a link back to it.",
    };

    /// <summary>The page an entry's area is, by its own name (the rail's), never the internal word ("grids" is
    /// Tables).</summary>
    public static string WhereOf(string? area) => PageArea(area)?.Name ?? area ?? string.Empty;

    /// <summary>The address of the page an entry's area is (Where's link), or null for none.</summary>
    internal static string? PageOf(string? area) => PageArea(area) is { } page ? (page.Route.Length > 0 ? page.Route : "./") : null;

    // The log's own areas that are not a page of their own go to the page that holds them.
    private static RailArea? PageArea(string? area)
    {
        var page = area switch
        {
            "apps" => Areas.Canvas,
            "variables" => "environment",
            "project" => "projects",
            "blades" => "scripts",
            _ => area,
        };
        return Areas.All.FirstOrDefault(a => a.Area == page);
    }

    private void OnNotice(Notice notice)
    {
        if (notice.Type == "session_follow")
        {
            _follow = notice.Flag("follow") ?? _follow;
        }
        else if (notice.Type == "session_entry" && notice.Body.TryGetProperty("entry", out var raw))
        {
            var entry = raw.Deserialize<SessionEntry>(ApiClient.Json);
            if (entry is null || _entries is null || _entries.Any(e => e.Id == entry.Id) || !Wanted(entry))
            {
                return;
            }
            _entries.Insert(0, entry);
            RailState.SessionSeen();
        }
        else if (notice.Type is "history_changed" or "project_changed" or "releases_changed")
        {
            _ = InvokeAsync(async () =>
            {
                await ReloadAsync();
                StateHasChanged();
            });
            return;
        }
        _ = InvokeAsync(StateHasChanged);
    }

    private bool Wanted(SessionEntry entry) =>
        (_who == Everyone || entry.Actor == _who) && (!_changesOnly || entry.Change is not null);

    public void Dispose()
    {
        Live.NoticeArrived -= OnNotice;
        Screen.Hide(this);
        _typing?.Dispose();
        GC.SuppressFinalize(this);
    }
}
