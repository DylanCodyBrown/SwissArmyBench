using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Lakes;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Connections;

public partial class BrowseLake
{
    private const int DefaultDepth = 6;

    private readonly HashSet<string> _ticked = [];
    private LakeFound? _found;
    private Exception? _error;
    private string _path = string.Empty;
    private int _depth = DefaultDepth;
    private bool _looking;
    private bool _adding;
    private bool _added;

    [Inject]
    private LakesClient Lakes { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    /// <summary>The lake connection browsed.</summary>
    [Parameter, EditorRequired]
    public string Name { get; set; } = string.Empty;

    /// <summary>Closed: whether any table was added (the detail is drawn again).</summary>
    [Parameter]
    public EventCallback<bool> OnClose { get; set; }

    private IReadOnlyList<FoundDeltaTable> Addable => (_found?.Tables ?? []).Where(t => !t.Listed).ToList();

    private IReadOnlyList<string> Ticked => Addable.Where(t => _ticked.Contains(t.Path)).Select(t => t.Path).ToList();

    private bool AllTicked => Addable.Count > 0 && Addable.All(t => _ticked.Contains(t.Path));

    private string AddWords => Ticked.Count > 0 ? $"Add {Ticked.Count} to {Name}" : $"Add to {Name}";

    private async Task FindAsync()
    {
        _looking = true;
        _error = null;
        try
        {
            _found = await Lakes.FindAsync(Name, _path.Trim(), _depth);
            _ticked.Clear();
        }
        catch (ApiException error)
        {
            _error = error;
        }
        _looking = false;
    }

    // Cancelled: the look's child process ends; the answer says so.
    private Task CancelAsync() => Lakes.CancelAsync(Name);

    private void Tick(string path, bool on)
    {
        if (on)
        {
            _ticked.Add(path);
        }
        else
        {
            _ticked.Remove(path);
        }
    }

    private void SelectAll(bool on)
    {
        foreach (var table in Addable)
        {
            Tick(table.Path, on);
        }
    }

    private async Task AddAsync()
    {
        if (Ticked.Count == 0)
        {
            return;
        }
        _adding = true;
        try
        {
            var done = await Lakes.AddAsync(Name, Ticked);
            _added = _added || done.Added.Count > 0;
            _ = Notes.SayAsync(done.Words);
            await FindAsync();
        }
        catch (ApiException error)
        {
            _error = error;
        }
        _adding = false;
    }
}
