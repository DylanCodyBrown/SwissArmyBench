namespace SwissArmyBench.Web.Navigation;

/// <summary>
/// The rail's areas in the order of the work (the classic rail.ts AREAS; domain/navigation.py holds the same): where
/// the data comes from, getting and shaping it, building, presenting, then the log. Extensions and Settings sit at
/// the bottom. A built-in feature's own areas
/// (GET /app/areas) go before History.
/// </summary>
public static class Areas
{
    public const string Session = "session";
    public const string Extensions = "extensions";

    /// <summary>The Workbench's area (the owner, 2026-12-03: "just move all the script functionality to this page for
    /// tables and scripts and call it the workbench"): the Scripts page and the Tables page in one; its id stays
    /// scripts.</summary>
    public const string Workbench = "scripts";

    /// <summary>The Workbench's address.</summary>
    public const string WorkbenchRoute = "workbench";

    /// <summary>The Workbench's older addresses (the Scripts page, the Tables page, Grids before it): they land there,
    /// marked as the Workbench.</summary>
    public static readonly IReadOnlyList<string> OldWorkbenchRoutes = ["scripts", "tables", "grids"];

    /// <summary>The Session page's old address (History, renamed 2026-12-02): it still lands there.</summary>
    public const string OldSessionRoute = "session";

    public static readonly IReadOnlyList<RailArea> All =
    [
        new("projects", "Home", "home", "", Keys: "Alt+Home"),
        new("connections", "Connections", "plug", "connections"),
        new("apis", "APIs", "apis", "apis"),
        new("environment", "Environment", "environment", "environment"),
        new("data", "Catalog", "data", "catalog"),
        new("erd", "ERD", "diagram", "erd"),
        new(Workbench, "Workbench", "code", WorkbenchRoute, Kind: "script"),
        new("notebooks", "Notebooks", "notebook", "notebooks", Kind: "notebook"),
        new("analyze", "Analyze", "sandbox", "analyze"),
        // History (the owner, 2026-12-02: "Change session page to history"): the area id stays session.
        new(Session, "History", "history", "history"),
        new(Extensions, "My extensions", "extensions", "extensions"),
        new("settings", "Settings", "cog", "settings"),
    ];

    /// <summary>The structures viewer (off the rail: the Environment's rows open into it), marked as Environment.</summary>
    public static readonly RailArea Structures = new("structures", "Structures", "structures", "structures");

    /// <summary>The area an address of this app belongs to (its first part), for the rail's mark.</summary>
    public static string? AreaOfPath(string relativePath)
    {
        var first = relativePath.Split('?', '#')[0].Split('/')[0];
        if (OldWorkbenchRoutes.Contains(first))
        {
            return Workbench;
        }
        if (first == OldSessionRoute)
        {
            return Session;
        }
        if (first == Structures.Route)
        {
            return "environment";
        }
        return All.FirstOrDefault(a => a.Route == first)?.Area ?? (first.StartsWith("x-", StringComparison.Ordinal) ? first[2..] : null);
    }
}
