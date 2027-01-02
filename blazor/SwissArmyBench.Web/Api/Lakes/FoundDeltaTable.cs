namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A Delta table Browse lakes found: its path and name, what its log says (version, last commit, columns,
/// partitions), its files' size where the listing gives it, its words, and whether the connection lists it.</summary>
public sealed record FoundDeltaTable(
    string Path,
    string Name,
    string Words,
    bool Listed,
    int? Version = null,
    long? Timestamp = null,
    int? Columns = null,
    long? Size = null,
    IReadOnlyList<string>? Partitions = null);
