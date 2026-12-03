using Microsoft.JSInterop;

namespace SwissArmyBench.Web.Pages.Grids.Open;

/// <summary>What shell.js's fileDrop calls when a file is dropped on the page, or a table pasted: the Workbench's
/// TableIntake opens it.</summary>
public sealed class DropTarget
{
    private readonly TableIntake _intake;

    public DropTarget(TableIntake intake)
    {
        _intake = intake;
    }

    [JSInvokable]
    public Task Dropped(int id, string file) => _intake.DroppedAsync(id, file);

    [JSInvokable]
    public Task PastedTable(string text) => _intake.PastedTableAsync(text);
}
