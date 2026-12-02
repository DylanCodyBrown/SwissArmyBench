using SwissArmyBench.Web.Api.Catalog;

namespace SwissArmyBench.Web.Pages.Catalog;

// What each kind of Data Explorer result offers on the Catalog page (split out of DataExplorer.razor.cs, 2026-12-02,
// to keep it under the page code limit).
public partial class DataExplorer
{
    /// <summary>What each kind of result offers: an API or an API's column first goes to its API, the same Open as the
    /// Scripts and Notebooks pages' Data Explorer (ExplorerOpen, 2026-12-02); then the kind's own actions.</summary>
    private IReadOnlyList<ExplorerAction> Actions(SearchResult r)
    {
        var own = KindActions(r);
        return r.Kind is "apis" or "columns" && ExplorerOpen.Of(r) is { Address: { } address } open
            && own.All(a => a.Label != open.Label)
            ? [new(open.Label, "link", () => GoAsync(address)), .. own]
            : own;
    }

    /// <summary>Each kind's own actions (the classic dataExplorer.ts actions).</summary>
    private IReadOnlyList<ExplorerAction> KindActions(SearchResult r)
    {
        switch (r.Kind)
        {
            case "connections":
                List<ExplorerAction> connection = [new("Show its tables", "table", () => ShowTablesOfAsync(r.Name))];
                if (r.Loaded == false)
                {
                    connection.Add(new("Load its catalog", "import", () => LoadCatalogAsync(r.Name)));
                }
                connection.Add(new("Copy name", "copy", () => CopyAsync(r.Name, r.Name)));
                return connection;
            case "tables" when r.Source == "shared":
                var sqlName = r.Sql ?? r.Name;
                List<ExplorerAction> shared = r.Setup && r.Connection is { } setUp ? [new("Set up this connection", "plug", () => GoAsync($"connections?name={Uri.EscapeDataString(setUp)}"))] : [];
                shared.Add(new("Copy SQL name", "copy", () => CopyAsync(sqlName, sqlName), sqlName));
                return shared;
            case "tables":
                var sql = r.Source == "grid" ? r.Variable ?? r.Name : r.Sql ?? r.Name;
                var opens = r.Source == "grid" || (r.Connection is not null && r.Place is not null);
                List<ExplorerAction> table = opens ? [new("Open as table", "rows", () => OpenTableAsync(r)), new("Preview", "eye", () => PreviewAsync(r))] : [];
                table.Add(new("Copy SQL name", "copy", () => CopyAsync(sql, sql), sql));
                var query = r.Source == "grid" ? r.Variable ?? r.Name : r.Sql;
                if (query is not null)
                {
                    table.Add(new("Query in a notebook", "notebook", () => QueryInNotebookAsync(query)));
                }
                return table;
            case "columns":
                return [new("Copy name", "copy", () => CopyAsync(r.Name, r.Name)), new("Show tables with this column", "link", () => ColumnAsync(r.Name))];
            case "structures":
                var pointer = r.Pointer ?? "$";
                return [new(pointer == "$" ? "Open" : "Open at this node", "structures", () => GoAsync($"structures?id={Uri.EscapeDataString(r.Structure ?? r.File ?? string.Empty)}")), new("Copy path", "copy", () => CopyAsync(pointer, pointer), pointer)];
            case "apis":
                var apiSql = r.Sql ?? r.Name;
                List<ExplorerAction> api = [new("Copy SQL name", "copy", () => CopyAsync(apiSql, apiSql), apiSql)];
                if (r.Sql is { } apiQuery)
                {
                    api.Add(new("Query in a notebook", "notebook", () => QueryInNotebookAsync(apiQuery)));
                }
                return api;
            case "variables":
                return [new("Open in the Environment", "settings", () => GoAsync($"environment?at=settings&name={Uri.EscapeDataString(r.Name)}")), new("Copy name", "copy", () => CopyAsync(r.Name, r.Name))];
            case "blades":
                return [new("Copy its call", "copy", () => CopyAsync(r.Insert?.Python ?? r.Name, "the call"))];
            default:
                return [new("Copy name", "copy", () => CopyAsync(r.Name, r.Name))];
        }
    }
}
