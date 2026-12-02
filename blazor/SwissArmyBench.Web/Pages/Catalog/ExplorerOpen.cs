using SwissArmyBench.Web.Api.Catalog;

namespace SwissArmyBench.Web.Pages.Catalog;

/// <summary>
/// What Open does on a Data Explorer result, one rule for every kind (the owner, 2026-12-02: a result had Open only
/// when it was a table): its words, and the page it goes to, or none when the page in front opens it itself (a
/// table or a column's table as a table, a blade as a tab). The Scripts and Notebooks pages' Data Explorer draws it
/// beside Insert; the Catalog page's actions say the same words for the same kinds.
/// </summary>
public sealed record ExplorerOpen(string Label, string? Address)
{
    /// <summary>The result's Open, or null when it has nothing to open (a shared table not set up here and named
    /// only by its SQL name).</summary>
    public static ExplorerOpen? Of(SearchResult result) => result.Kind switch
    {
        "tables" when result.Source == "shared" => result.Setup && result.Connection is { } setUp
            ? new("Set up this connection", $"connections?name={Uri.EscapeDataString(setUp)}")
            : null,
        "tables" when result.Source == "api" && result.Connection is { } api => new("Open its API", ApiAddress(api)),
        "tables" when OpensAsTable(result) => new("Open as table", null),
        "columns" when result.Source == "api" && result.Connection is { } api => new("Open its API", ApiAddress(api)),
        "columns" when OpensAsTable(result) => new("Open its table", null),
        "apis" when result.Connection is { } api => new("Open its API", ApiAddress(api)),
        "structures" => new(
            (result.Pointer ?? "$") == "$" ? "Open" : "Open at this node",
            $"structures?id={Uri.EscapeDataString(result.Structure ?? result.File ?? string.Empty)}"),
        "variables" => new("Open in the Environment", $"environment?at=settings&name={Uri.EscapeDataString(result.Name)}"),
        "connections" => new("Show its tables", $"connections?name={Uri.EscapeDataString(result.Name)}"),
        "blades" => new("Open", null),
        _ => null,
    };

    /// <summary>An open table (its grid) or a connection's table (its place): it opens on the Tables page.</summary>
    public static bool OpensAsTable(SearchResult result) =>
        result.Grid is not null || (result.Connection is not null && result.Place is not null);

    private static string ApiAddress(string api) => $"apis?name={Uri.EscapeDataString(api)}";
}
