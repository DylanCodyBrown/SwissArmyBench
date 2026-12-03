using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// A SQL file's bar and its run's end (the owner, 2026-11-24: "should be able to select a connection in a drop down
// beside the run file button" / "then when you run the file, it adds the table and opens the grid back on the grid
// menu"): the dropdown (Open tables (DuckDB) first, then each connection that runs SQL, in its colour) writes the
// file's `-- connection:` line; a run's table shown on the tab's Output (the Workbench's slider, 2026-12-03).
public partial class WorkbenchPage
{
    private IReadOnlyList<string> _sqlConnections = [];

    [Inject]
    private ApiClient Api { get; set; } = default!;

    [Inject]
    private ConnectionColours Colours { get; set; } = default!;

    private async Task LoadSqlConnectionsAsync()
    {
        try
        {
            _sqlConnections = (await Api.GetAsync<ConnectionsListing>("/connections")).Connections
                .Where(c => c.RunsSql)
                .Select(c => c.Name)
                .OrderBy(n => n, StringComparer.OrdinalIgnoreCase)
                .ToList();
            await Colours.LoadAsync();
        }
        catch (ApiException)
        {
            _sqlConnections = []; // the open tables still run
        }
    }

    /// <summary>A run built its table: the tab's Output shows it, and the tab flips there while it is in front (the
    /// owner, 2026-12-03: "Flip to output"): a run that ends after the user moved on never takes them away.</summary>
    private Task SqlBuiltAsync(OpenDocument doc, SqlRun built) => RanAsync(doc, built.Grid);

    /// <summary>A Power Query file's run built its tables: the same, on the last one.</summary>
    private Task PowerQueryBuiltAsync(OpenDocument doc, PowerQueryRun built) => RanAsync(doc, built.Grid);

    /// <summary>Show the output (a run's line in the Script's Output): the tab's Output on that table.</summary>
    private Task ShowOutputAsync(OpenDocument doc, string grid)
    {
        doc.Grid = grid;
        return SlideAsync(doc, OpenDocument.OutputSide);
    }

    /// <summary>Export to run anywhere: the file saved first, then written with duckpq.py and run.py beside it (the
    /// project's exports/powerquery/, else a folder beside the file), where Python and duckdb alone run it.</summary>
    private async Task ExportPowerQueryAsync(OpenDocument doc)
    {
        if (doc.Dirty)
        {
            await SaveAsync(doc);
        }
        if (doc.Path is not { } path)
        {
            return;
        }
        var made = await ScriptIde.ExportPowerQueryAsync(path);
        await Notes.SayAsync($"Exported to {made.Folder}: {string.Join(", ", made.Files)}.");
    }
}
