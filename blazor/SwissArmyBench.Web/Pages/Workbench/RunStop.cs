namespace SwissArmyBench.Web.Pages.Workbench;

/// <summary>A run of several cells that stopped: the cell whose error stopped it and the cells it did not run.</summary>
public sealed record RunStop(CellModel At, IReadOnlyList<CellModel> NotRun);
