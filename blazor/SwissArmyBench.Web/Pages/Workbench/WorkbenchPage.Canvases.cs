namespace SwissArmyBench.Web.Pages.Workbench;

// The open project's mode as data (the classic workbenchPage.ts registerCanvasKinds): its extra cell kinds and the
// cell kinds another kernel runs. Its canvases went: the app builders' (2026-12-03) and Accounting's Excel canvas
// (2027-01-01).
public partial class WorkbenchPage
{
    private IReadOnlyList<string> _cellKinds = [];

    // The cell kinds another kernel runs, as the open project's mode declares them.
    private IReadOnlyDictionary<string, SwissArmyBench.Web.Api.App.CellRoute> _routes = new Dictionary<string, SwissArmyBench.Web.Api.App.CellRoute>();
}
