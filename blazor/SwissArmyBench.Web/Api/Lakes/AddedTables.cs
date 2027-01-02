namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>POST /connections/{name}/lake/add: the Delta tables added now, every one the connection has added, and
/// the words.</summary>
public sealed record AddedTables(IReadOnlyList<string> Added, IReadOnlyList<string> Tables, string Words);
