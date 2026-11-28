using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Files;
using SwissArmyBench.Web.Api.Settings;

namespace SwissArmyBench.Web.Pages.Settings;

public sealed partial class TeamFolderDialog
{
    private const string Join = "join";

    private string _folder = string.Empty;
    private string _name = string.Empty;
    private string? _question;
    private string? _joined;
    private string? _busyWords;
    private bool _finding;
    private TeamFind? _found;
    private Exception? _error;

    [Inject]
    private SettingsClient Settings { get; set; } = default!;

    [Inject]
    private FileChooser Files { get; set; } = default!;

    /// <summary>"join" or "start".</summary>
    [Parameter, EditorRequired]
    public string Action { get; set; } = Join;

    /// <summary>Join: look for team folders as the dialog opens (the Team box's Find team folders).</summary>
    [Parameter]
    public bool FindAtOnce { get; set; }

    [Parameter]
    public EventCallback OnClose { get; set; }

    private bool IsJoin => Action == Join;

    protected override async Task OnInitializedAsync()
    {
        if (IsJoin && FindAtOnce)
        {
            await FindAsync();
        }
    }

    /// <summary>A found folder's facts in a few words: its projects, where it was found, or that it does not answer.</summary>
    public static string Facts(TeamFound found)
    {
        if (!found.Reachable)
        {
            return "Can't be reached now";
        }
        var projects = found.Projects == 1 ? "1 project" : $"{found.Projects} projects";
        return string.IsNullOrEmpty(found.Why) ? projects : $"{projects} · {found.Why}";
    }

    private async Task BrowseAsync()
    {
        if (await Files.ChooseAsync("folder", "The team folder", string.IsNullOrWhiteSpace(_folder) ? null : _folder, "team") is { } picked)
        {
            _folder = picked;
        }
    }

    private async Task FindAsync()
    {
        _finding = true;
        try
        {
            _found = await Settings.TeamFindAsync();
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
        _finding = false;
    }

    private async Task CancelFindAsync()
    {
        try
        {
            await Settings.TeamFindCancelAsync();
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private Task JoinAsync(string folder) => GuardAsync($"Joining {folder}…", async () =>
    {
        var done = await Settings.TeamJoinFolderAsync(folder.Trim());
        _joined = $"Team folder: {done.Joined ?? folder}";
    });

    private Task StartAsync(bool? copy) => GuardAsync($"Starting {_name.Trim()}…", async () =>
    {
        var done = await Settings.TeamStartFolderAsync(_folder.Trim(), _name.Trim(), copy);
        if (done.Ask is { } ask)
        {
            _question = ask.Question;
            return;
        }
        (_question, _joined) = (null, $"Team folder: {done.Started ?? _name.Trim()}");
    });

    private async Task GuardAsync(string words, Func<Task> work)
    {
        _busyWords = words;
        try
        {
            await work();
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
        _busyWords = null;
    }
}
