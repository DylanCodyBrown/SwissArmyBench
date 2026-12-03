using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// The canvases' New entries (the classic workbenchPage.ts registerCanvasKinds), each offered only where the open
// project's mode names it: New Excel workbook (the Accounting feature's Excel canvas, a tab of kind workbook on this
// page, the classic openWorkbook). The palette's Workbook commands act on the workbook tab in front.
public partial class WorkbenchPage
{
    private const string NoWorkbook = "no workbook is in front";

    private string? WorkbookInFront => Front is { IsWorkbook: true } ? null : NoWorkbook;

    private IReadOnlyList<string> _canvases = [];
    private IReadOnlyList<string> _cellKinds = [];

    // The cell kinds another kernel runs, as the open project's mode declares them (none since the app builders went, 2026-12-03).
    private IReadOnlyDictionary<string, SwissArmyBench.Web.Api.App.CellRoute> _routes = new Dictionary<string, SwissArmyBench.Web.Api.App.CellRoute>();

    /// <summary>New Excel workbook: named first, as every new file is (the type the project's type adds; the
    /// server makes its design's file, and it opens as a tab).</summary>
    private Task NewWorkbookAsync() => AskNewAsync("workbook");

    /// <summary>A workbook's design (a .design.json file) opened as a tab, or brought to the front.</summary>
    private void OpenWorkbook(string path)
    {
        if (_documents.FirstOrDefault(d => d.IsWorkbook && string.Equals(d.Path, path, StringComparison.OrdinalIgnoreCase)) is { } open)
        {
            _layout.Show(open.Key);
            return;
        }
        AddDocument(new OpenDocument(++_nextKey, false) { IsWorkbook = true, Path = path });
    }

    private Task OpenWorkbookAsync(string path)
    {
        OpenWorkbook(path);
        return FollowAddressAsync();
    }

    private Task WorkbookSavedAsync(OpenDocument doc, string path)
    {
        doc.Path = path;
        doc.Dirty = false;
        return FollowAddressAsync();
    }

    private Task FrontWorkbookAsync(Func<SwissArmyBench.Web.Pages.Accounting.WorkbookPage, Task> act) =>
        Front?.WorkbookView is { } view ? act(view) : Task.CompletedTask;

    private List<PaletteCommand> WorkbookCommands() =>
    [
        new("workbook.new", "Workbook", "New Excel workbook", NewWorkbookAsync,
            WhyNot: _canvases.Contains("excel") ? null : "the open project's mode offers no Excel canvas"),
        new("workbook.play", "Workbook", "Play the workbook", () => FrontWorkbookAsync(w => w.PlayAsync()), WhyNot: WorkbookInFront),
        new("workbook.edit", "Workbook", "Edit the workbook's blocks", () => FrontWorkbookAsync(w =>
        {
            w.Edit();
            return ShowHelp("The workbook in front", w.Report());
        }), WhyNot: WorkbookInFront),
        new("workbook.report", "Workbook", "The workbook in front, as it stands", () => FrontWorkbookAsync(w => ShowHelp("The workbook in front", w.Report())), WhyNot: WorkbookInFront),
    ];
}
