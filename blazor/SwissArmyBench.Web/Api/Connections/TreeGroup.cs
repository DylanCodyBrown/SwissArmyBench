namespace SwissArmyBench.Web.Api.Connections;

/// <summary>One schema's (or a Power BI dataset's) tables in a connection's tree. <c>Loaded</c> false: a schema listed
/// but not read from its source yet (its count from the source, no tables): opening it reads it.</summary>
public sealed record TreeGroup(
    IReadOnlyList<TreeTable> Tables,
    string? Database = null,
    string? Schema = null,
    string? Dataset = null,
    int Count = 0,
    bool Loaded = true,
    string? Fresh = null);
