namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>What a Delta table should be (domain/delta_tables.py Design): its columns, partition columns, CHECK
/// constraints, and whether column mapping and type widening are turned on.</summary>
public sealed record DeltaDesign(
    IReadOnlyList<DeltaColumn> Columns,
    IReadOnlyList<string> Partitions,
    IReadOnlyList<DeltaConstraint> Constraints,
    bool ColumnMapping = false,
    bool TypeWidening = false);
