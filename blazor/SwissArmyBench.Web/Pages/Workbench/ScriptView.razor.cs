using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

public partial class ScriptView
{
    private CellModel _console = new();
    private CodeEditor? _editor;
    private DebugPanel? _debug;
    private CellRunner? _runner;
    private string _line = string.Empty;
    private Exception? _error;

    [Inject]
    private WorkbenchClient Workbench { get; set; } = default!;

    [Inject]
    private PythonSession Session { get; set; } = default!;

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    [Parameter, EditorRequired]
    public string Text { get; set; } = string.Empty;

    /// <summary>Where it is saved (null until Save as).</summary>
    [Parameter]
    public string? Path { get; set; }

    /// <summary>The text on disk is the text on screen (Run file runs the saved file; else the text as it is).</summary>
    [Parameter]
    public bool Saved { get; set; }

    /// <summary>The console's runs, kept with its document (a tab moved keeps them).</summary>
    [Parameter]
    public CellModel? Console { get; set; }

    [Parameter]
    public EventCallback<string> OnTextChanged { get; set; }

    /// <summary>The Workbench's slider on Output (2026-12-03): the console fills the tab, the editor hidden.</summary>
    [Parameter]
    public bool Output { get; set; }

    /// <summary>A run starts (Run file, F5, or the statement at the cursor, Ctrl+Enter): the slider flips to Output.</summary>
    [Parameter]
    public EventCallback OnRun { get; set; }

    [Parameter]
    public EventCallback<string> OnPageKey { get; set; }

    /// <summary>The ghost text providers the mode declares.</summary>
    [Parameter]
    public IReadOnlyList<SwissArmyBench.Web.Api.App.InlineProvider> Inline { get; set; } = [];

    private object InlineDocument() => new { key = Path ?? "untitled", name = FilePaths.Name(Path ?? "untitled.py"), kind = "script", language = "python", text = Text };

    /// <summary>The IDE moves at the cursor (F12, Shift+F12, F2, Shift+Alt+F), for the page.</summary>
    [Parameter]
    public EventCallback<IdeMove> OnIde { get; set; }

    /// <summary>Start debugging (Ctrl+Shift+D): the script as it is on screen, under the debugger.</summary>
    public async Task DebugAsync()
    {
        if (_debug is not null && _editor is not null)
        {
            await _debug.StartAsync(await _editor.TextAsync());
        }
    }

    /// <summary>The debugger's moves for the palette: toggle at the cursor, the steps, stop.</summary>
    public DebugPanel? Debugger => _debug;

    private Task GutterAsync(GutterClick click) => _debug?.GutterAsync(click) ?? Task.CompletedTask;

    /// <summary>The cursor to a line, with the focus (a definition, a reference, a search result).</summary>
    /// <summary>Lineage of the cell the line is in (a numbered `# %%` cell).</summary>
    [Parameter]
    public EventCallback<int> OnLineage { get; set; }

    private static readonly IReadOnlyList<SwissArmyBench.Web.Components.EditorMenuAction> _lineageMenu = [new("lineage", "Lineage")];

    private string DocumentName => Path is null ? "the script" : FilePaths.Name(Path);

    private async Task MenuActionAsync(SwissArmyBench.Web.Components.EditorMenuPick pick)
    {
        if (pick.Id != "lineage")
        {
            return;
        }
        if (ScriptCells.CellAt(Text, pick.Line) is { } number)
        {
            await OnLineage.InvokeAsync(number);
        }
        else
        {
            _error = new InvalidOperationException("Lineage starts from a numbered cell (a `# %%` cell).");
        }
    }

    /// <summary>The line a numbered cell's marker is on (`# %% [7]`), for going to it.</summary>
    public Task RevealCellAsync(int number) => ScriptCells.LineOf(Text, number) is { } line ? RevealLineAsync(line) : Task.CompletedTask;

    /// <summary>F1: help on the name at the cursor.</summary>
    /// <summary>The console shown or hidden (the status bar's Console, the palette's view.toggleConsole).</summary>
    public bool ConsoleHidden { get; private set; }

    /// <summary>The script's editor (the status bar's Problems list reads its lint).</summary>
    public CodeEditor? Editor => _editor;

    public void ToggleConsole()
    {
        ConsoleHidden = !ConsoleHidden;
        StateHasChanged();
    }

    private readonly Dictionary<int, CellModel> _htmlCells = [];

    /// <summary>The script's HTML cells, each kept by its number (its design's run and size stay).</summary>
    private IReadOnlyList<CellModel> HtmlCells
    {
        get
        {
            var cells = ScriptHtml.Cells(Text, _htmlCells);
            foreach (var cell in cells)
            {
                _htmlCells[cell.Number] = cell;
            }
            return cells;
        }
    }

    /// <summary>An HTML cell run: its names filled from the script's session.</summary>
    private async Task RunHtmlAsync(CellModel cell)
    {
        if (_runner is not null)
        {
            await _runner.RunAsync(cell, new RunRequest(cell.Source, "html", Document: Path), Path, () => InvokeAsync(StateHasChanged));
        }
    }

    public Task<int> CursorLineAsync() => _editor?.CursorLineAsync() ?? Task.FromResult(0);

    public Task<string?> HelpAsync() => _editor?.HelpAtCursorAsync() ?? Task.FromResult<string?>(null);

    public Task RevealLineAsync(int line) => _editor?.RevealLineAsync(line) ?? Task.CompletedTask;

    /// <summary>The lint's problems at warning or worse, as they change (the status bar's count).</summary>
    [Parameter]
    public EventCallback<int> OnProblems { get; set; }


    protected override void OnInitialized()
    {
        _runner = new CellRunner(Workbench, Session);
        _console = Console ?? new CellModel();
    }

    /// <summary>A blade's line put in at the cursor.</summary>
    public Task InsertAsync(string text) => _editor?.InsertAsync(text) ?? Task.CompletedTask;

    private IntelContext IntelFor() => new(Session.Kernel, Path, Session.Python, false, [], [], Path ?? "untitled.py", null);

    private Task TextChangedAsync(string text) => OnTextChanged.InvokeAsync(text);

    private async Task KeyAsync(EditorKey key)
    {
        await OnTextChanged.InvokeAsync(key.Text);
        switch (key.Name)
        {
            case "save" or "saveAs":
                await OnPageKey.InvokeAsync(key.Name);
                break;
            case "toggleBreakpoint" when _debug is not null:
                await _debug.ToggleAtCursorAsync();
                break;
            case "stepOver" when _debug is not null:
                await _debug.StepAsync("over");
                break;
            case "stepOut" when _debug is not null:
                await _debug.StepAsync("out");
                break;
            case "stopDebugging" when _debug is not null:
                await _debug.StopAsync();
                break;
            case "runFile" when _debug?.Paused == true:
                await _debug.StepAsync("continue"); // paused: F5 continues
                break;
            case "runFile":
                await RunFileAsync();
                break;
            case "runHere" or "run":
                await RunSelectionAsync();
                break;
            default:
                break;
        }
    }

    /// <summary>The script as `python script.py` runs it (its own __main__ and __file__): the saved file when it
    /// is saved, else the text on screen.</summary>
    public async Task RunFileAsync()
    {
        // The editor's text as it is now: typing not yet told to the page runs too.
        var text = _editor is null ? Text : await _editor.TextAsync();
        await OnRun.InvokeAsync();
        var request = Saved && Path is not null && text == Text
            ? new RunRequest(string.Empty, "file", Path: Path, Document: Path)
            : new RunRequest(text, "file", Document: Path);
        await RunAsync(request);
    }

    /// <summary>Run statement: the selected lines, else the cursor's line (Ctrl+Enter).</summary>
    public async Task RunSelectionAsync()
    {
        if (_editor is not null)
        {
            var selected = await _editor.SelectionAsync();
            await OnRun.InvokeAsync();
            await RunAsync(new RunRequest(selected, Document: Path));
        }
    }

    private async Task RunLineAsync()
    {
        var line = _line;
        _line = string.Empty;
        if (line.Trim().Length > 0)
        {
            await RunAsync(new RunRequest(line, Document: Path));
        }
    }

    private async Task RunAsync(RunRequest request)
    {
        if (_runner is null)
        {
            return;
        }
        try
        {
            await _runner.RunAsync(_console, request, Path, () => InvokeAsync(StateHasChanged));
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    /// <summary>Clear the console (the palette's).</summary>
    public void ClearConsole() => Clear();

    /// <summary>The console's line takes the focus (Go to the console).</summary>
    public Task FocusConsoleAsync() => Js.InvokeVoidAsync("sab.focus", ".wb-console-line input").AsTask();

    /// <summary>Run code in the console, as if typed there.</summary>
    public Task RunInConsoleAsync(string code) => RunAsync(new RunRequest(code, Document: Path));

    /// <summary>What the console shows, as text.</summary>
    public string ConsoleText => string.Join('\n', _console.Outputs.Select(o => OutputReader.Plain(OutputReader.Text(o, "text"))));

    /// <summary>The code's size (the palette's Code size): 13 px is 100%.</summary>
    public Task SetCodeSizeAsync(int px) => _editor?.SetFontSizeAsync(px) ?? Task.CompletedTask;

    private void Clear()
    {
        _console.Outputs.Clear();
        _console.ErrorDetail = null;
    }

    /// <summary>An error's frame in this script: its line shown.</summary>
    private Task GoToAsync(RunErrorFrame frame) =>
        frame.Where is "cell" or "file" && _editor is not null ? _editor.RevealLineAsync(frame.Line) : Task.CompletedTask;

    /// <summary>An error panel's fix on the script's text: a text replaced, an import line added at the top, the
    /// first line that uses a name shown (a script has no cell to run).</summary>
    private Task FixAsync(RunErrorFix fix)
    {
        if (fix is { Kind: "goto", Name: { } name })
        {
            return FirstUse(Text, name) is { } line && _editor is not null ? _editor.RevealLineAsync(line) : Task.CompletedTask;
        }
        var text = fix switch
        {
            { Kind: "replace", Target: { } target, Text: { } by } when Text.Contains(target, StringComparison.Ordinal) =>
                string.Concat(Text.AsSpan(0, Text.IndexOf(target, StringComparison.Ordinal)), by, Text.AsSpan(Text.IndexOf(target, StringComparison.Ordinal) + target.Length)),
            { Kind: "import", Line: { } line } => $"{line}\n{Text}",
            _ => null,
        };
        return text is null ? Task.CompletedTask : OnTextChanged.InvokeAsync(text);
    }

    /// <summary>The first line (from 1) where a name stands as a word, or null.</summary>
    public static int? FirstUse(string text, string name)
    {
        var word = new System.Text.RegularExpressions.Regex($@"(?<![A-Za-z0-9_]){System.Text.RegularExpressions.Regex.Escape(name)}(?![A-Za-z0-9_])");
        var lines = text.Split('\n');
        var at = Array.FindIndex(lines, l => word.IsMatch(l));
        return at < 0 ? null : at + 1;
    }

    private Task AnswerAsync(string line) => _runner?.AnswerAsync(_console, line) ?? Task.CompletedTask;
}
