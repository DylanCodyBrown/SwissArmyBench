using Microsoft.AspNetCore.Components;

namespace SwissArmyBench.Web.State;

/// <summary>
/// The command palette's list (Ctrl+Shift+P) and the keyboard shortcuts sheet (?): a page in front gives its commands
/// (the classic setCommandSource); the app's own (Help) are always there; the ones used last come first. The layout
/// draws the palette or the sheet while one is open.
/// </summary>
public sealed class Commands
{
    // The recently used commands kept first, at most this many.
    private const int Remembered = 8;

    /// <summary>The command that lists every command, and the page's own answer that only says where it is.</summary>
    public const string ListCommand = "commands";
    public const string PlaceCommand = "place";

    // How long a command run from another page waits for that page to offer it, and how often it looks.
    private static readonly TimeSpan _pendingFor = TimeSpan.FromSeconds(8);
    private static readonly TimeSpan _pendingLook = TimeSpan.FromMilliseconds(150);

    private readonly List<string> _recent = [];
    private readonly NavigationManager _nav;
    private ElsewhereCommand? _pending;
    private Func<IReadOnlyList<PaletteCommand>>? _page;
    private Func<IReadOnlyList<PaletteCommand>>? _inner;
    private Func<IReadOnlyList<PaletteCommand>>? _places;
    private Func<string, System.Text.Json.JsonElement, Task<CommandAnswer?>>? _answers;

    public Commands(NavigationManager nav)
    {
        _nav = nav;
    }

    public event Action? Changed;

    /// <summary>Whether the page in front offers Find data (Ctrl+K): the grid page.</summary>
    public bool FindData { get; set; }

    /// <summary>"palette", "shortcuts", "find" (the page's Find data), or null when none is open.</summary>
    public string? Open { get; private set; }

    /// <summary>The page in front's commands (null: none), set as it opens and cleared as it closes.</summary>
    public void SetPageCommands(Func<IReadOnlyList<PaletteCommand>>? page)
    {
        _page = page;
    }

    /// <summary>The commands of a part drawn inside the page in front (the Workbench's table on Output: its Table,
    /// Column, Steps and Cell commands), offered beside the page's own; null: none.</summary>
    public void SetInnerCommands(Func<IReadOnlyList<PaletteCommand>>? inner)
    {
        _inner = inner;
    }

    /// <summary>A part that goes takes its commands back, unless another has given its own since.</summary>
    public void WithdrawInnerCommands(Func<IReadOnlyList<PaletteCommand>> inner)
    {
        if (_inner is not null && _inner.Equals(inner))
        {
            _inner = null;
        }
    }

    // The page's commands, then its inner part's.
    private IReadOnlyList<PaletteCommand> PageAndInner() => [.. _page?.Invoke() ?? [], .. _inner?.Invoke() ?? []];

    /// <summary>The app's places on every page (the rail's: Go to each built-in area, shown on the rail or not, and the
    /// ways to make one relevant, Connect to releases); null: none.</summary>
    public void SetPlaces(Func<IReadOnlyList<PaletteCommand>>? places)
    {
        _places = places;
    }

    /// <summary>A page that closes takes its commands back, unless the page now in front has already given its own
    /// (a page opened is drawn before the one it replaces goes).</summary>
    public void WithdrawPageCommands(Func<IReadOnlyList<PaletteCommand>> page)
    {
        if (_page is not null && _page.Equals(page))
        {
            _page = null;
        }
    }

    /// <summary>The page in front's own answers to the commands that take arguments or give something back (the
    /// Notebooks and Scripts pages' "documents", "file.openAt"...): null from it when the command is not one of
    /// those, and the palette's command of that id runs instead. Set as the page opens, cleared as it closes.</summary>
    public void SetPageAnswers(Func<string, System.Text.Json.JsonElement, Task<CommandAnswer?>>? page)
    {
        _answers = page;
    }

    public void WithdrawPageAnswers(Func<string, System.Text.Json.JsonElement, Task<CommandAnswer?>> page)
    {
        if (_answers is not null && _answers.Equals(page))
        {
            _answers = null;
        }
    }

    /// <summary>
    /// A command the agent sent this window (the workbench_command notice), run as the palette runs it: "commands"
    /// lists every command of the page in front; the page's own answer when it has one; else the palette's command of
    /// that id. A command that cannot run now, or that the page does not have, is an InvalidOperationException
    /// carrying the reason in plain words.
    /// </summary>
    public async Task<CommandAnswer> AnswerAsync(string command, System.Text.Json.JsonElement args)
    {
        if (command == ListCommand)
        {
            return new CommandAnswer(new { commands = All().Select(c => new { id = c.Id, group = c.Group, title = c.Title, keys = c.Keys, why_not = c.WhyNot }).ToList() });
        }
        if (_answers is not null && await _answers(command, args) is { } own)
        {
            return own;
        }
        if (All().FirstOrDefault(c => c.Id == command) is not { } found)
        {
            throw new InvalidOperationException($"This page has no command \"{command}\": \"{ListCommand}\" lists them.");
        }
        if (found.WhyNot is { } why)
        {
            throw new InvalidOperationException(why);
        }
        await found.Run();
        var where = _answers is null ? null : await _answers(PlaceCommand, default);
        return new CommandAnswer(new { ran = command }, where?.Path, where?.Title, where?.Cell);
    }

    public void Show(string which)
    {
        Open = which;
        Changed?.Invoke();
    }

    public void Close()
    {
        Open = null;
        Changed?.Invoke();
    }

    /// <summary>Every command, the recently used first, then the page's, then the ones of other pages the palette
    /// offers everywhere (State/EverywhereCommands), then the app's.</summary>
    public IReadOnlyList<PaletteCommand> All()
    {
        var page = PageAndInner();
        var all = page.Concat(Elsewhere(page)).Concat(_places?.Invoke() ?? []).Concat(Help()).ToList();
        return all
            .DistinctBy(c => c.Id)
            .OrderBy(c => _recent.IndexOf(c.Id) is var at && at >= 0 ? at : int.MaxValue)
            .ToList();
    }

    // Another page's commands: listed unless this page is that page (its own command is listed instead).
    private IEnumerable<PaletteCommand> Elsewhere(IReadOnlyList<PaletteCommand> page)
    {
        var here = EverywhereCommands.PageOf(_nav.ToBaseRelativePath(_nav.Uri));
        return EverywhereCommands.All
            .Where(e => e.PageName != here || page.All(c => c.Id != e.Runs))
            .Select(e => new PaletteCommand(e.Id, e.Group, e.Title, () => GoAndRun(e), e.Keys));
    }

    private Task GoAndRun(ElsewhereCommand command)
    {
        _pending = command;
        _nav.NavigateTo(command.Page);
        _ = RunPendingAsync();
        return Task.CompletedTask;
    }

    // The command asked for on another page, run once that page offers it (and it can run), else let go.
    private async Task RunPendingAsync()
    {
        var until = DateTime.UtcNow + _pendingFor;
        while (_pending is { } pending && DateTime.UtcNow < until)
        {
            var there = EverywhereCommands.PageOf(_nav.ToBaseRelativePath(_nav.Uri)) == pending.PageName;
            if (there && PageAndInner().FirstOrDefault(c => c.Id == pending.Runs) is { WhyNot: null } found)
            {
                _pending = null;
                await found.Run();
                return;
            }
            await Task.Delay(_pendingLook);
        }
        _pending = null;
    }

    public async Task RunAsync(PaletteCommand command)
    {
        Close();
        if (command.WhyNot is not null)
        {
            return;
        }
        _recent.Remove(command.Id);
        _recent.Insert(0, command.Id);
        if (_recent.Count > Remembered)
        {
            _recent.RemoveAt(_recent.Count - 1);
        }
        await command.Run();
    }

    /// <summary>A command of the page in front by its id, run when it can be (the desktop app's keys); false when the
    /// page has none of that id or it cannot run now.</summary>
    public async Task<bool> RunIdAsync(string id)
    {
        if (All().FirstOrDefault(c => c.Id == id) is not { WhyNot: null } command)
        {
            return false;
        }
        await RunAsync(command);
        return true;
    }

    private IEnumerable<PaletteCommand> Help() =>
    [
        new("help.palette", "Help", "Show every command", () => { Show("palette"); return Task.CompletedTask; }, "Ctrl+Shift+P"),
        new("help.shortcuts", "Help", "Keyboard shortcuts", () => { Show("shortcuts"); return Task.CompletedTask; }, "?"),
    ];
}
