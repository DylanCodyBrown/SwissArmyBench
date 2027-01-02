namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A column of a Delta table's design: its name, its type in DuckDB's words, whether it may be empty, its
/// comment, and the name it had before (a rename).</summary>
public sealed record DeltaColumn(
    string Name,
    string Type,
    bool Nullable = true,
    string Comment = "",
    string? Was = null);
