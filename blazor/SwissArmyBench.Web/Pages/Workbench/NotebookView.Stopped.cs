namespace SwissArmyBench.Web.Pages.Workbench;

// A run of several cells that stopped at an error (the owner, 2026-11-29, finding 9: "Say it and mark"): one line
// under the toolbar, "Run all stopped at cell #2 (load orders): 3 cells not run", with Go to the error and Run the
// rest, and each skipped cell marked Not run until it runs.
public partial class NotebookView
{
    private RunStop? _stopped;

    /// <summary>Where the last run of several cells stopped, and the cells it did not run (null: none stopped).</summary>
    public RunStop? Stopped => _stopped;

    /// <summary>The cells in order, stopping at the first that fails; the ones after it marked Not run.</summary>
    private async Task RunInOrderAsync(IEnumerable<CellModel> cells)
    {
        var order = cells.Where(c => c.Kind != "markdown").ToList();
        foreach (var cell in _kept.Cells)
        {
            cell.NotRun = false;
        }
        _stopped = null;
        for (var i = 0; i < order.Count; i++)
        {
            await RunAsync(order[i]);
            if (order[i].Outputs.Any(o => OutputReader.Type(o) == "error"))
            {
                var rest = order.Skip(i + 1).ToList();
                foreach (var skipped in rest)
                {
                    skipped.NotRun = true;
                }
                _stopped = rest.Count > 0 ? new RunStop(order[i], rest, _runningAll) : null;
                return; // the cells after it would read what it did not make
            }
        }
    }

    /// <summary>The cells a stopped run did not run, run now in order (Run the rest).</summary>
    public Task RunTheRestAsync() => _stopped is { } stopped ? RunInOrderAsync(stopped.NotRun) : Task.CompletedTask;

    /// <summary>The cell a run stopped at, selected with its error in view.</summary>
    public Task GoToStopAsync()
    {
        if (_stopped is { } stopped)
        {
            _selected = stopped.At;
            _focusNext = stopped.At;
        }
        return Task.CompletedTask;
    }

    private void CloseStop()
    {
        _stopped = null;
    }

    private static string CellWords(CellModel cell) => cell.Name is { Length: > 0 } name ? $"#{cell.Number} ({name})" : $"#{cell.Number}";

    private string StopWords(RunStop stop) =>
        $"{(stop.All ? "Run all" : "The run")} stopped at cell {CellWords(stop.At)}: {stop.NotRun.Count} cell{(stop.NotRun.Count == 1 ? string.Empty : "s")} not run";
}
