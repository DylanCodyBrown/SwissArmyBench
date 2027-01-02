namespace SwissArmyBench.Web.Api.Connections;

/// <summary>One saved connection as GET /connections lists it: what the detail's tools ask (its kind, dialect, a catalog, a starter's,
/// and its kind's facts: the actions its detail offers beside the usual).</summary>
public sealed record ListedConnection(
    string Name,
    string Connection,
    string Dialect = "",
    string? Template = null,
    string Type = "",
    bool HasCatalog = false,
    string Source = "saved",
    string? TablesKind = null,
    ListedFacts? Facts = null)
{
    /// <summary>Whether its kind's record offers this action on its detail ("browse_lake", "delta_tables").</summary>
    public bool Offers(string action) => Facts?.Actions?.Contains(action) == true;
}
