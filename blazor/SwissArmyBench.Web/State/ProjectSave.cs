using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Projects;

namespace SwissArmyBench.Web.State;

/// <summary>Save the open project, the one way every Save takes (Home's summary, the status bar, Ctrl+S on the
/// Tables page): a table with no source to read again asks Keep its rows once (data is sensitive; the layout's
/// ProjectSaveHost draws the question), then .sab/ is written and its notes said.</summary>
public sealed class ProjectSave
{
    private readonly ProjectState _project;
    private readonly ProjectsClient _projects;
    private readonly Notes _notes;
    private readonly HashSet<string> _asked = [];
    private TaskCompletionSource<Dictionary<string, bool>?>? _chosen;

    public ProjectSave(ProjectState project, ProjectsClient projects, Notes notes)
    {
        _project = project;
        _projects = projects;
        _notes = notes;
    }

    public event Action? Changed;

    /// <summary>The tables whose Keep its rows is being asked, or null.</summary>
    public IReadOnlyList<ProjectTable>? Asking { get; private set; }

    public async Task SaveAsync()
    {
        try
        {
            await SaveOrAskAsync();
        }
        catch (ApiException error)
        {
            _notes.Error(error);
        }
    }

    /// <summary>The user's ticks (null: Cancel).</summary>
    public void Chosen(Dictionary<string, bool>? chosen)
    {
        Asking = null;
        Changed?.Invoke();
        _chosen?.TrySetResult(chosen);
    }

    private async Task SaveOrAskAsync()
    {
        await _project.RefreshAsync();
        if (_project.Current is not { } project)
        {
            return;
        }
        if (project.ReadOnly is { } readOnly)
        {
            _ = _notes.SayAsync(readOnly);
            return;
        }
        var asking = project.Tables.Where(t => t.NeedsRows && !t.KeepRows && !_asked.Contains(t.Name)).ToList();
        Dictionary<string, bool> keep = [];
        if (asking.Count > 0)
        {
            _chosen = new TaskCompletionSource<Dictionary<string, bool>?>();
            Asking = asking;
            Changed?.Invoke();
            if (await _chosen.Task is not { } chosen)
            {
                return;
            }
            _asked.UnionWith(asking.Select(t => t.Name));
            keep = chosen;
        }
        var saved = await _projects.SaveAsync(keep);
        foreach (var note in saved.Notes ?? [])
        {
            _ = _notes.SayAsync(note);
        }
        await _project.RefreshAsync();
        _ = _notes.SayAsync("Saved");
    }
}
