using System.Text.Json;

using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Layout;

public sealed partial class GuardBar : IDisposable
{
    public const string NoticeType = "project_guard";
    private const string KeepAction = "keep";
    private const string RestoreAction = "restore";

    private GuardStatus? _status;
    private GuardDiff? _diff;
    private bool _open;
    private Exception? _error;

    [Inject]
    private ProjectsClient Projects { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private ProjectState Project { get; set; } = default!;

    // The project folder last asked about: asked once per project opened, never with none open.
    private string? _asked;

    protected override async Task OnInitializedAsync()
    {
        Live.NoticeArrived += OnNotice;
        Project.Changed += OnProjectChanged;
        await AskAsync();
    }

    // The guard is asked only once a project is open (the visual review's finding 30: with none, every page logged
    // a refusal); a project closed leaves nothing to say.
    private async Task AskAsync()
    {
        var folder = Project.Current?.Path;
        if (folder is null)
        {
            _asked = null;
            _status = null;
            return;
        }
        if (folder == _asked)
        {
            return;
        }
        _asked = folder;
        try
        {
            _status = await Projects.GuardAsync();
        }
        catch (ApiException)
        {
            _status = null; // the project closed meanwhile: nothing to say
        }
    }

    private void OnProjectChanged() => _ = InvokeAsync(async () =>
    {
        await AskAsync();
        StateHasChanged();
    });

    /// <summary>One file's state in words.</summary>
    public static string StateWords(GuardFile file) => file.State switch
    {
        "deleted" => "Deleted",
        "added" => "Added",
        "changed" => file.By is { } by ? $"Changed by {by}" : "Changed",
        _ => file.State,
    };

    private void OnNotice(Notice notice)
    {
        if (notice.Type != NoticeType)
        {
            return;
        }
        _ = InvokeAsync(() =>
        {
            _status = notice.Body.Deserialize<GuardStatus>(ApiClient.Json);
            StateHasChanged();
        });
    }

    private async Task ActAsync(string action, IReadOnlyList<string> paths)
    {
        try
        {
            _status = await Projects.GuardActAsync(action, paths);
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task DiffAsync(string path)
    {
        try
        {
            _diff = await Projects.GuardDiffAsync(path);
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task RestoreFromDiffAsync(string path)
    {
        _diff = null;
        await ActAsync(RestoreAction, [path]);
    }

    private async Task KeepFromDiffAsync(string path)
    {
        _diff = null;
        await ActAsync(KeepAction, [path]);
    }

    public void Dispose()
    {
        Live.NoticeArrived -= OnNotice;
        Project.Changed -= OnProjectChanged;
    }
}
