using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Pages.Workbench.Tabs;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// The page's menus (the classic workbenchBars.ts and workbenchPage.ts): the top bar's "…", a group's "+" New tab and a
// tab's right click, "+ Cell", and a document's "…"; and the project's actions the palette runs (the menus hold none:
// Home's summary is their one place, the owner 2026-12-02).
public partial class WorkbenchPage
{
    private ExplorerAnswer? _newProject;
    private MouseEventArgs _lastClick = new();

    private bool CanSplit(OpenDocument? doc) => doc is not null && _layout.CanSplit(doc.Key);

    private MenuEntry SplitEntry(OpenDocument? doc, SplitSide side, string? keys = null) =>
        new(side == SplitSide.Right ? "Split right" : "Split down", side == SplitSide.Right ? "splitRight" : "splitDown",
            () => SplitAsync(doc, side), CanSplit(doc) ? null : SplitWhy, keys);

    /// <summary>The top bar's "…": the layout and the page's commands only (the owner, 2026-12-02: one place for each
    /// thing). A new document is the top bar's New and a group's "+"; a document's own actions its "…"; the project's
    /// actions Home's summary.</summary>
    private (string, IReadOnlyList<MenuEntry>) TopMenu() => ("Workbench menu",
    [
        SplitEntry(Front, SplitSide.Right, "Ctrl+\\"),
        SplitEntry(Front, SplitSide.Down),
        MenuEntry.Separator,
        new("Layout: source only", "max", () => LayoutAsync(false), Keys: "Ctrl+Shift+1"),
        new("Layout: standard", "restore", () => LayoutAsync(true)),
        new(_showExplorer ? "Close the Data Explorer" : "Data Explorer", "data", ToggleExplorerAsync, Keys: "Ctrl+Shift+E"),
        MenuEntry.Separator,
        new("Commands…", "steps", () => ShowPalette(), Keys: "Ctrl+Shift+P"),
        new("Settings…", "cog", () => Go("settings")),
    ]);

    /// <summary>In this project…: the documents of the page's kind opened lately, each opened on its click.</summary>
    private async Task InThisProjectAsync(MouseEventArgs at)
    {
        string[] extensions = IsNotebooks ? [".ipynb"] : [".py", ".sql", ".pq", ".m"];
        _recent = await RecentAsync();
        List<MenuEntry> entries = _recent
            .Where(r => r.Exists && extensions.Any(e => r.Path.EndsWith(e, StringComparison.OrdinalIgnoreCase)))
            .Select(r => new MenuEntry(FilePaths.Name(r.Path), IsNotebooks ? "notebook" : r.Path.EndsWith(".sql", StringComparison.OrdinalIgnoreCase) ? "sql" : PowerQueryFileView.IsFile(r.Path) ? "powerquery" : "code", async () =>
            {
                await OpenPathAsync(r.Path);
                await FollowAddressAsync();
            }))
            .ToList();
        await ShowMenuAsync(at, ("In this project", entries.Count > 0 ? entries : [new("Nothing opened lately", "more", () => Task.CompletedTask, "Nothing opened lately")]));
    }

    /// <summary>What a group's "+" offers: the New file types (the top bar's New's own list), then Open… and the
    /// two ways to bring a document in.</summary>
    private List<MenuEntry> NewEntries() =>
    [
        .. NewFileEntries(),
        .. CanvasEntries(),
        .. LanguageEntries(),
        MenuEntry.Separator,
        new("Open…", "folder", OpenAsync, Keys: "Ctrl+O"),
        new("In this project…", "more", () => InThisProjectAsync(_lastClick)),
        new("Import…", "import", () => Toggle(() => _importKind = "documents"), Project.Current is null ? NoProject : null),
    ];

    private (string, IReadOnlyList<MenuEntry>) NewTabMenu() => ("New tab", NewEntries());

    /// <summary>A tab's right click: its moves, and Close.</summary>
    private (string, IReadOnlyList<MenuEntry>) TabMenu(int key)
    {
        var doc = _byKey[key];
        var collaborate = doc.Path is { } path
            ? Collaboration.Entry(CollaborationState.FileAnchor(path))
            : Collaboration.Entry(CollaborationState.FileAnchor(doc.Title), "Save it first: a note names a file of the project");
        return ("Tab menu", TabMenus.Entries(doc, SplitEntry(doc, SplitSide.Right), SplitEntry(doc, SplitSide.Down), () => RenameTabAsync(key), () => CloseAsync(key), collaborate));
    }

    /// <summary>"+ Cell": the kinds a notebook's cell can be.</summary>
    private (string, IReadOnlyList<MenuEntry>) CellMenu(OpenDocument doc)
    {
        var view = doc.NotebookView;
        Func<Task> add(string kind) => () => view?.AddCellAsync(kind) ?? Task.CompletedTask;
        return ("Cell kinds",
        [
            new("Python", "code", add("code"), Keys: "B"),
            new("SQL", "sql", add("sql")),
            new("DAX", "group", add("dax")),
            new("HTML", "image", add("html")),
            new("Markdown", "edit", add("markdown")),
            .. ModeCellEntries(),
        ]);
    }

    private static readonly string[] _baseCellKinds = ["code", "python", "sql", "dax", "html", "markdown"];

    private static readonly Dictionary<string, string> _languageWords = new() { ["typescript"] = "TypeScript", ["tsx"] = "TSX", ["javascript"] = "JavaScript" };

    /// <summary>The open project's mode's own cell kinds (a code app's TypeScript and TSX): run in the classic data
    /// notebook's kernel, so offered here as coming.</summary>
    private IEnumerable<MenuEntry> ModeCellEntries() => _cellKinds
        .Where(k => !_baseCellKinds.Contains(k))
        .Select(k => new MenuEntry($"{_languageWords.GetValueOrDefault(k, k)} (coming)", "code", () => Task.CompletedTask, "Coming: a later version runs these cells"));

    /// <summary>A text document's "…" (Markdown, HTML, a diagram): a Markdown file of the project pinned to its Home or
    /// unpinned, Rename…, its own window, Close.</summary>
    private (string, IReadOnlyList<MenuEntry>) TextDocumentMenu(OpenDocument doc)
    {
        List<MenuEntry> entries = PinEntry(doc) is { } pin ? [pin, MenuEntry.Separator] : [];
        entries.AddRange(
        [
            LinesEntry(),
            new("Rename…", "edit", () => RenameTabAsync(doc.Key), Keys: "F2"),
            new("Open in its own window", "popout", () => PopOutAsync(doc), doc.Path is null ? "Save it first: its own window opens its file" : null),
            new("Close", "close", () => CloseAsync(doc.Key)),
        ]);
        return ("Document menu", entries);
    }

    /// <summary>A group's "…": only what acts on the document in front (its Save and Save as… are the top bar's).</summary>
    private (string, IReadOnlyList<MenuEntry>) DocumentMenu(OpenDocument doc)
    {
        List<MenuEntry> entries = doc.IsNotebook
            ? [new("Clear every output", "clean", () => Toggle(() => doc.NotebookView?.ClearAll()))]
            : doc.IsPowerQuery
                ?
                [
                    new("Run query", "play", () => doc.PowerQueryView?.RunQueryAsync() ?? Task.CompletedTask, Keys: "Ctrl+Enter"),
                    new("Show as SQL", "sql", () => doc.PowerQueryView?.ShowSqlAsync() ?? Task.CompletedTask),
                    new("Export to run anywhere…", "export", () => GuardAsync(() => ExportPowerQueryAsync(doc))),
                ]
            : doc.IsSql
                ? [new("Run selection", "play", () => doc.SqlView?.RunSelectionAsync() ?? Task.CompletedTask, Keys: "Ctrl+Enter")]
                : [new("Run statement", "play", () => doc.ScriptView?.RunSelectionAsync() ?? Task.CompletedTask, Keys: "Ctrl+Enter")];
        entries.AddRange(
        [
            MenuEntry.Separator,
            doc.IsNotebook ? MenuEntry.Separator : LinesEntry(),
            new("Rename…", "edit", () => RenameTabAsync(doc.Key), Keys: "F2"),
            .. ExportEntries(doc),
            MenuEntry.Separator,
            .. doc.IsQueryFile ? [] : SessionEntries(),
            MenuEntry.Separator,
            SplitEntry(doc, SplitSide.Right, "Ctrl+\\"),
            SplitEntry(doc, SplitSide.Down),
            new("Open in its own window", "popout", () => PopOutAsync(doc), doc.Path is null ? "Save it first: its own window opens its file" : null),
            _popped ? new("Move to the main window", "back", () => MoveToMainAsync(doc)) : MenuEntry.Separator,
            new("Close", "close", () => CloseAsync(doc.Key)),
        ]);
        return ("Document menu", entries);
    }

    /// <summary>"Show who changed each line" (off by default): every editor's lines tinted by the session that last
    /// changed them (the gutter's hover says who and why either way). A notebook's cells are left out.</summary>
    private MenuEntry LinesEntry() =>
        new(LineSwitch.Show ? "Hide who changed each line" : "Show who changed each line", "history", () =>
        {
            LineSwitch.Toggle();
            return Task.CompletedTask;
        });

    /// <summary>A notebook's or a script's exports (a SQL or Power Query file has none: its run is its tables).</summary>
    private List<MenuEntry> ExportEntries(OpenDocument doc) => doc.IsQueryFile ? [] :
    [
        new("Export as one Python script…", "export", () => GuardAsync(() => ExportDocumentAsync(doc, "script"))),
        new("Export as one notebook…", "export", () => GuardAsync(() => ExportDocumentAsync(doc, "notebook"))),
    ];

    /// <summary>The session's entries: for a project's document they say whose they are, with its Libraries….</summary>
    private List<MenuEntry> SessionEntries() => Session.Shared is null
        ? [new("Interrupt", "stop", InterruptAsync), new("Restart", "back", RestartAsync)]
        :
        [
            new("Interrupt the project's Python session", "stop", InterruptAsync),
            new("Restart the project's Python session", "back", RestartAsync),
            new("Libraries…", "settings", () => Go("environment?at=libraries")),
        ];

    private Task Go(string address)
    {
        Nav.NavigateTo(address);
        return Task.CompletedTask;
    }

    private async Task NewProjectAsync()
    {
        try
        {
            _newProject = await ProjectsApi.ExplorerAsync(string.Empty, string.Empty, string.Empty);
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task NewProjectDoneAsync(bool made)
    {
        _newProject = null;
        if (made)
        {
            await Project.RefreshAsync();
            await LoadTreeAsync();
        }
    }

    private async Task OpenProjectAsync()
    {
        var listing = await ProjectsApi.ExplorerAsync(string.Empty, string.Empty, string.Empty);
        if (await Files.ChooseAsync("folder", "Open project", listing.Folder, "project") is not { } path)
        {
            return;
        }
        try
        {
            await ProjectsApi.OpenAsync(path);
        }
        catch (ApiException error) when (error.Status == ConflictStatus)
        {
            if (!await Dialogs.AskYesNoAsync("Open project", error.Refusal.Error, "Discard and open", danger: true))
            {
                return;
            }
            await ProjectsApi.OpenAsync(path, discard: true);
        }
        await Project.RefreshAsync();
        await LoadTreeAsync();
    }

    private async Task CloseProjectAsync()
    {
        try
        {
            await ProjectsApi.CloseAsync();
        }
        catch (ApiException error) when (error.Status == ConflictStatus)
        {
            if (!await Dialogs.AskYesNoAsync("Close project", error.Refusal.Error, "Close without saving", danger: true))
            {
                return;
            }
            await ProjectsApi.CloseAsync(discard: true);
        }
        await Project.RefreshAsync();
        await LoadTreeAsync();
    }
}
