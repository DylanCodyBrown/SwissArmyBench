namespace SwissArmyBench.Web.Pages.Workbench;

/// <summary>A run of several cells that stopped: the cell whose error stopped it, the cells it did not run, and
/// whether it was Run all.</summary>
public sealed record RunStop(CellModel At, IReadOnlyList<CellModel> NotRun, bool All);
