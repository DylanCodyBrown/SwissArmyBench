using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Pages.Grids.Open;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// The Workbench's slider (the owner, 2026-12-03: "a slider at the top here and we can switch between the IDE script
// view and the output. We could do this for all scripts and just move all the script functionality to this page for
// tables and scripts and call it the workbench"; "every table should have a sql script of some kind to attach to even
// if that is a select * from"; after a run, "Flip to output"): each tab of a SQL or Power Query file, a script or a
// notebook is on its Script or its Output (Components/OutputToggle, in the band under the tabs), remembered by the
// tab. A query file's Output is its table as the Tables page drew it (the embedded GridsPage), a script's its run, a
// notebook's the tables it made. A table opened anywhere (?grid=, ?table=, a push, a file, a paste) is its script's
// tab on Output: the file that made it, else scripts/<table>.sql made by the server. Run (F5) and Ctrl+Enter flip the
// Workbench's tab to Output; a notebook's runs never flip it (its cells show their own output).
public partial class WorkbenchPage
{
    // The arrived tables settle this long before one comes forward (a project opening reads every table).
    private const int ArrivedMilliseconds = 150;
    private const string SideKey = "workbench.side.";

    private GridInfo? _tableInfo;
    private TableIntake? _intake;
    private bool _askTables;
    private string? _arrived;
    private CancellationTokenSource? _arriving;
    private IReadOnlyList<TableInfo> _madeTables = [];

    [Inject]
    private GridsClient GridsApi { get; set; } = default!;

    /// <summary>A table (its grid's id) shown on its script's tab's Output (?grid=).</summary>
    [Parameter]
    public string? Grid { get; set; }

    /// <summary>A table by its name (?table=).</summary>
    [Parameter]
    public string? Table { get; set; }

    /// <summary>Two tables side by side (?split=left,right).</summary>
    [Parameter]
    public string? Split { get; set; }

    /// <summary>The slider's side asked for (?view=script|output).</summary>
    [Parameter]
    public string? View { get; set; }

    /// <summary>The Tables list open (?tables=1).</summary>
    [Parameter]
    public bool TablesList { get; set; }

    /// <summary>This page's address word: the Workbench's, or the Notebooks page's.</summary>
    private string Route => IsNotebooks ? "notebooks" : Navigation.Areas.WorkbenchRoute;

    /// <summary>The slider moved: the tab on its Script or its Output, remembered by the tab.</summary>
    private async Task SlideAsync(OpenDocument doc, string side)
    {
        doc.Side = side == OpenDocument.OutputSide ? OpenDocument.OutputSide : OpenDocument.ScriptSide;
        if (doc.OnOutput && doc.IsNotebook)
        {
            await LoadMadeTablesAsync(doc);
        }
        if (doc.OnOutput && doc.IsQueryFile && doc.Grid is null)
        {
            await KnowGridAsync(doc);
        }
        await RememberSideAsync(doc);
        if (doc == Front)
        {
            await FollowAddressAsync();
        }
    }

    private async Task RememberSideAsync(OpenDocument doc)
    {
        if (doc.Path is { } path)
        {
            await Js.InvokeVoidAsync("sab.remember", SideKey + path, doc.Side);
        }
    }

    /// <summary>A tab just opened takes the side it was on (this browser's memory), its table looked up.</summary>
    private async Task RecallSideAsync(OpenDocument doc)
    {
        if (!doc.HasOutput || doc.Path is not { } path)
        {
            return;
        }
        if (await Js.InvokeAsync<string?>("sab.recall", SideKey + path) == OpenDocument.OutputSide)
        {
            doc.Side = OpenDocument.OutputSide;
        }
        if (doc.IsQueryFile)
        {
            await KnowGridAsync(doc);
        }
        else if (doc.IsNotebook && doc.OnOutput)
        {
            await LoadMadeTablesAsync(doc);
        }
    }

    /// <summary>A SQL file's table, when it is open already (its name is the file's): its Output shows it.</summary>
    private async Task KnowGridAsync(OpenDocument doc)
    {
        if (!doc.IsSql)
        {
            return;
        }
        try
        {
            var table = SqlHeader.TableOf(doc.Path);
            doc.Grid = (await GridsApi.ListAsync()).FirstOrDefault(t => string.Equals(t.Dataset, table, StringComparison.OrdinalIgnoreCase))?.Grid ?? doc.Grid;
        }
        catch (ApiException)
        {
            // its Output says to run it
        }
    }

    /// <summary>A notebook's Output: the open tables it made (GET /workbench/tables, by the document).</summary>
    private async Task LoadMadeTablesAsync(OpenDocument doc)
    {
        try
        {
            _madeTables = (await Workbench.TablesAsync()).Tables;
        }
        catch (ApiException)
        {
            _madeTables = [];
        }
        var made = MadeBy(doc);
        if (doc.Grid is null || !made.Any(t => t.Grid == doc.Grid))
        {
            doc.Grid = made.FirstOrDefault()?.Grid;
        }
    }

    private IReadOnlyList<TableInfo> MadeBy(OpenDocument doc) =>
        _madeTables.Where(t => t.Grid is not null && doc.Path is { } path && string.Equals(t.Document, path, StringComparison.OrdinalIgnoreCase)).ToList();

    /// <summary>A run made the tab's output: Output from now, the ring gone; the Workbench's tab in front flips to it
    /// (the owner: "Flip to output"). A notebook never flips by a run.</summary>
    private async Task RanAsync(OpenDocument doc, string? grid)
    {
        doc.Ran = DateTimeOffset.Now;
        doc.OutputStale = false;
        doc.Grid = grid ?? doc.Grid;
        if (Front == doc && !doc.IsNotebook && !doc.OnOutput)
        {
            await SlideAsync(doc, OpenDocument.OutputSide);
        }
    }

    /// <summary>The tab's text changed since its output was made: the slider's Output wears the out-of-date ring.</summary>
    private static void MarkStale(OpenDocument doc)
    {
        if (doc.Ran is not null || doc.Grid is not null)
        {
            doc.OutputStale = true;
        }
    }

    /// <summary>?grid= or ?table= (a pushed table, a link, the Tables list): the table's script's tab, on Output
    /// (?view=script: its Script). Every table has a script (the server's: the file that made it, else
    /// scripts/&lt;table&gt;.sql made once).</summary>
    private async Task OpenTableAsync(string? grid, string? table)
    {
        IReadOnlyList<GridListItem> open;
        try
        {
            open = await GridsApi.ListAsync();
        }
        catch (ApiException error)
        {
            _error = error;
            return;
        }
        var item = grid is not null ? open.FirstOrDefault(t => t.Grid == grid) : open.FirstOrDefault(t => t.Dataset == table);
        if (item is null)
        {
            _ = Notes.SayAsync(grid is null ? $"{table} is not open." : "It is not open any more.");
            return;
        }
        var doc = _documents.FirstOrDefault(d => d.Grid == item.Grid)
            ?? _documents.FirstOrDefault(d => d.IsSql && string.Equals(SqlHeader.TableOf(d.Path), item.Dataset, StringComparison.OrdinalIgnoreCase));
        if (doc is null)
        {
            try
            {
                var file = await ScriptIde.SqlForTableAsync(item.Dataset);
                await OpenPathAsync(file.Path);
            }
            catch (ApiException error)
            {
                _error = error;
                return;
            }
            doc = _documents.FirstOrDefault(d => d.Path is { } path && string.Equals(path, FileOf(item.Dataset), StringComparison.OrdinalIgnoreCase))
                ?? Front;
        }
        if (doc is null)
        {
            return;
        }
        doc.Grid = item.Grid;
        doc.Split = Split;
        doc.Side = View == OpenDocument.ScriptSide ? OpenDocument.ScriptSide : OpenDocument.OutputSide;
        _layout.Show(doc.Key);
        await RememberSideAsync(doc);
    }

    // The script SqlForTableAsync answered (the last one opened, so the front): its path is the tab's.
    private string? FileOf(string table) => Front?.Path is { } path && SqlHeader.TableOf(path).Equals(table, StringComparison.OrdinalIgnoreCase) ? path : Front?.Path;

    /// <summary>?grid= on the Notebooks page: the notebook in front's Output on that table.</summary>
    private async Task ShowNotebookTableAsync(string grid)
    {
        if (Front is not { IsNotebook: true } doc)
        {
            return;
        }
        doc.Grid = grid;
        doc.Split = Split;
        doc.Side = OpenDocument.OutputSide;
        await LoadMadeTablesAsync(doc);
        doc.Grid = grid;
        await RememberSideAsync(doc);
    }

    /// <summary>The table's view drew its table: its name in the band.</summary>
    private void TableShown(GridInfo? info)
    {
        if (_tableInfo?.Grid != info?.Grid || _tableInfo?.Title != info?.Title)
        {
            _tableInfo = info;
            StateHasChanged();
        }
    }

    /// <summary>A table arrived (a push, a file opened, a paste, the agent): its script's tab comes forward on Output,
    /// the last of many arriving together. One a query tab here just made is that tab's already; a script running in
    /// front keeps its own output, and the table is offered instead.</summary>
    private void OnTableNotice(Notice notice)
    {
        if (IsNotebooks)
        {
            if (notice.Type is "grid_shown" or "grid_closed" && Front is { IsNotebook: true, OnOutput: true } shown)
            {
                _ = InvokeAsync(async () =>
                {
                    await LoadMadeTablesAsync(shown);
                    StateHasChanged();
                });
            }
            return;
        }
        if (notice.Type == "grid_closed")
        {
            _ = InvokeAsync(ForgetClosedAsync);
            return;
        }
        if (notice.Type != "grid_shown" || notice.Text("grid") is not { } grid || PopOuts.Own is not null)
        {
            return;
        }
        _arrived = grid;
        _arriving?.Cancel();
        _arriving = new CancellationTokenSource();
        var token = _arriving.Token;
        _ = InvokeAsync(async () =>
        {
            try
            {
                await Task.Delay(ArrivedMilliseconds, token);
            }
            catch (TaskCanceledException)
            {
                return;
            }
            await ArrivedAsync(notice.Text("dataset"));
        });
    }

    private async Task ArrivedAsync(string? dataset)
    {
        if (_arrived is not { } grid)
        {
            return;
        }
        _arrived = null;
        if (_documents.FirstOrDefault(d => d.Grid == grid || (d.IsSql && dataset is not null && string.Equals(SqlHeader.TableOf(d.Path), dataset, StringComparison.OrdinalIgnoreCase))) is { } mine)
        {
            mine.Grid = grid; // its own run's table: the run's end flips it
            StateHasChanged();
            return;
        }
        // A table comes forward only while no document is being worked on (none in front, or a table's Output);
        // else it is said, with Show: a table that arrives never takes the user away from a script.
        if (Front is { } working && !(working.OnOutput && working.Grid is not null))
        {
            await Notes.SayAsync($"{dataset ?? "A table"} is open.", "Show", () =>
            {
                Nav.NavigateTo($"{Route}?grid={Uri.EscapeDataString(grid)}");
                return Task.CompletedTask;
            });
            return;
        }
        Nav.NavigateTo($"{Route}?grid={Uri.EscapeDataString(grid)}");
    }

    /// <summary>A table closed: a tab whose Output showed it says to run its script again.</summary>
    private async Task ForgetClosedAsync()
    {
        try
        {
            var open = (await GridsApi.ListAsync()).Select(t => t.Grid).ToHashSet();
            foreach (var doc in _documents.Where(d => d.Grid is { } g && !open.Contains(g)))
            {
                doc.Grid = null;
                doc.Ran = null;
            }
            StateHasChanged();
        }
        catch (ApiException)
        {
            // the next look puts it right
        }
    }

    /// <summary>The band's Table button: the table's menu (Compare with…, Rename…, Pop out, Close).</summary>
    private Task TableMenuAsync(Microsoft.AspNetCore.Components.Web.MouseEventArgs at)
    {
        Front?.Output?.View?.ShowTableMenu(at.ClientX, at.ClientY + 4);
        return Task.CompletedTask;
    }

    /// <summary>A notebook's Output: one of the tables it made chosen.</summary>
    private Task PickMadeAsync(OpenDocument doc, string grid)
    {
        doc.Grid = grid;
        return FollowAddressAsync();
    }

    private void StopTables()
    {
        _arriving?.Cancel();
        _arriving?.Dispose();
    }

    /// <summary>The Workbench's Open… (the Tables page's header went into it, 2026-12-03): a file, a file as a table
    /// (asked once: a live connection to it, or imported into the project's data/), a paste, an open table.</summary>
    private (string Title, IReadOnlyList<MenuEntry> Entries) OpenMenu() =>
        ("Open", [
            new MenuEntry("Open a file…", "folder", OpenAsync, Keys: "Ctrl+O", Id: "open-file"),
            new MenuEntry("Open a file as a table…", "table", () => _intake?.OpenFileAsync() ?? Task.CompletedTask, Id: "open-table-file"),
            new MenuEntry("Paste data…", "copy", () => Toggle(() => _intake?.ShowPaste()), Id: "paste-data"),
            new MenuEntry("Tables…", "table", () => Toggle(() => _intake?.ShowTables()), Id: "tables-list"),
        ]);

    /// <summary>A table the intake opened (a file, a paste, the Tables list): its script's tab on Output.</summary>
    private Task ShowTableNamedAsync(string name)
    {
        Nav.NavigateTo($"{Route}?table={Uri.EscapeDataString(name)}");
        return Task.CompletedTask;
    }
}
