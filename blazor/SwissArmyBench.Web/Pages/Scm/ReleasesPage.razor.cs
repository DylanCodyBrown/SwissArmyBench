using System.Globalization;

using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Scm;

public partial class ReleasesPage
{
    private readonly HashSet<string> _opened = [];
    private ReleasesStatus? _status;
    private IReadOnlyList<ScmRepositoryChoice> _repositories = [];
    private string _repository = string.Empty;
    private string _newRepository = string.Empty;
    private Exception? _error;
    private ScmDiff? _diff;
    private RebaseAnswer? _plan;
    private string? _asked;
    private string? _shownVersion;
    private bool _releasing;
    private bool _handled;

    [Inject]
    private GitClient Git { get; set; } = default!;

    [Inject]
    private ProjectsClient Projects { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    /// <summary>A release to show with its files (a notice's See what changed: ?version=1.3.0).</summary>
    [SupplyParameterFromQuery(Name = "version")]
    public string? ShowVersion { get; set; }

    /// <summary>A release to open as a copy at once (a notice's Open as a copy: ?open=1.3.0).</summary>
    [SupplyParameterFromQuery(Name = "open")]
    public string? OpenVersion { get; set; }

    private bool CanRelease => _status is { SignedIn: true, Connected: true, Copy: null, Project: not null };

    protected override async Task OnInitializedAsync()
    {
        Live.NoticeArrived += OnNotice;
        await Js.InvokeVoidAsync("sab.setTitle", "Releases");
        await LoadAsync(true);
    }

    protected override async Task OnParametersSetAsync()
    {
        if (ShowVersion is { Length: > 0 } shown)
        {
            _shownVersion = shown;
            _opened.Add(shown);
        }
        if (OpenVersion is { Length: > 0 } version && !_handled)
        {
            _handled = true;
            await OpenCopyAsync(version);
        }
    }

    private void OnNotice(Notice notice)
    {
        if (notice.Type is "releases_changed" or "project_changed")
        {
            _ = InvokeAsync(async () =>
            {
                await LoadAsync(false);
                StateHasChanged();
            });
        }
    }

    private async Task LoadAsync(bool remote)
    {
        try
        {
            _status = await Git.ReleasesAsync(remote);
            if (_status is { SignedIn: true, Connected: false, Copy: null, Project: not null } && _repositories.Count == 0)
            {
                _repositories = (await Git.RepositoriesAsync()).Repositories;
            }
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    /// <summary>Runs one action: its error shown, the page read again after.</summary>
    private async Task<T?> CallAsync<T>(Func<Task<T>> run)
        where T : class
    {
        try
        {
            var done = await run();
            _error = null;
            return done;
        }
        catch (ApiException error)
        {
            _error = error;
            return null;
        }
    }

    private async Task DoAsync(Func<Task> run)
    {
        await CallAsync(async () =>
        {
            await run();
            return string.Empty;
        });
        await LoadAsync(false);
    }

    private Task ConnectAsync() => DoAsync(() => Git.ConnectAsync(_repository));

    private Task CreateAsync() => DoAsync(() => Git.CreateAndConnectAsync(_newRepository.Trim()));

    private Task DisconnectAsync() => DoAsync(Git.DisconnectAsync);

    private Task CheckingAsync(ChangeEventArgs e) => DoAsync(() => Git.SetCheckingAsync(e.Value is true));

    private async Task ReleasedAsync(ReleaseMade made)
    {
        _releasing = false;
        _diff = null;
        _ = Notes.SayAsync(made.Words);
        await LoadAsync(true);
    }

    private async Task RebaseAsync(bool dryRun, bool anyway = false)
    {
        _asked = null;
        try
        {
            var done = await Git.RebaseAsync(dryRun, anyway);
            _error = null;
            if (dryRun)
            {
                _plan = done;
                return;
            }
            _plan = null;
            _ = Notes.SayAsync(done.Words);
        }
        catch (ApiException error) when (!dryRun && !anyway && error.Status == 409 && error.Refusal.Error.EndsWith("rebase anyway?", StringComparison.Ordinal))
        {
            _asked = error.Refusal.Error;
            return;
        }
        catch (ApiException error)
        {
            _error = error;
        }
        await LoadAsync(false);
    }

    private Task ResolveAsync(string path, string keep) => DoAsync(() => Git.ResolveAsync(path, keep));

    private async Task DiffAsync(string path, string? version) => _diff = await CallAsync(() => Git.DiffAsync(path, version));

    private async Task ConflictDiffAsync(string path) => _diff = await CallAsync(() => Git.DiffAsync(path, null, conflict: true));

    private async Task OpenCopyAsync(string version)
    {
        if (await CallAsync(() => Git.OpenCopyAsync(version)) is not null)
        {
            _diff = null;
            await LoadAsync(false);
        }
    }

    private async Task CopyAsync(string version)
    {
        if (await CallAsync(() => Git.CopyAsync(version, null)) is { } done)
        {
            _ = Notes.SayAsync($"Copied {version} into {done.Folder}, opened as a new project.");
            await LoadAsync(false);
        }
    }

    private async Task BackAsync()
    {
        if (_status?.Project is { } working && await CallAsync(() => Projects.OpenAsync(working.Folder)) is not null)
        {
            await LoadAsync(true);
        }
    }

    private void Toggle(string version)
    {
        if (!_opened.Remove(version))
        {
            _opened.Add(version);
        }
    }

    private static string When(string date) =>
        DateTimeOffset.TryParse(date, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var at)
            ? at.ToLocalTime().ToString("d MMM yyyy, HH:mm", CultureInfo.CurrentCulture)
            : date;

    public void Dispose() => Live.NoticeArrived -= OnNotice;
}
