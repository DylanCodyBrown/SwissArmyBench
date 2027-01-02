namespace SwissArmyBench.Web.Pages.Connections;

/// <summary>A CHECK constraint of the Delta tables dialog as the user edits it.</summary>
public sealed class DeltaConstraintRow
{
    public string Name { get; set; } = string.Empty;

    public string Check { get; set; } = string.Empty;
}
