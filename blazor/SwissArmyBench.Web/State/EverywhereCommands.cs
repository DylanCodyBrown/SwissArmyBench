namespace SwissArmyBench.Web.State;

/// <summary>
/// The commands the palette offers on every page (the owner, 2026-11-29: "One palette everywhere: every command on
/// every page, the page in front's first, shortcuts shown; a command needing another page goes there and does it"):
/// each is another page's own command, by that page's id; from elsewhere the palette goes to its page and runs it
/// there once the page offers it (Commands' pending run). On its own page the page's command is the one listed.
/// </summary>
public static class EverywhereCommands
{
    public const string NewProject = "project.new";
    public const string OpenProject = "project.open";
    public const string CloseProject = "project.close";
    public const string OpenTable = "tables.open-file";
    public const string PasteData = "tables.paste";

    private const string Home = "./?view=projects";
    // The Workbench (2026-12-03: the Scripts and Tables pages in one).
    private const string Scripts = "workbench";
    private const string Notebooks = "notebooks";
    private const string Tables = Scripts;

    /// <summary>Each command: its palette id here, its group and words, the page it runs on, that page's command id,
    /// and its keys there.</summary>
    public static readonly IReadOnlyList<ElsewhereCommand> All =
    [
        new("everywhere.new-file", "File", "New file… (pick its type, then its name)", Scripts, "tabs.new-query", "Ctrl+N"),
        new("everywhere.new-sql", "File", "New SQL file…", Scripts, "file.newSql"),
        new("everywhere.new-power-query", "File", "New Power Query file…", Scripts, "file.newPowerQuery"),
        new("everywhere.new-notebook", "File", "New notebook…", Notebooks, "file.new"),
        new("everywhere.open-document", "File", "Open a notebook or script…", Scripts, "file.open", "Ctrl+O"),
        new("everywhere.new-project", "Project", "New project…", Home, NewProject),
        new("everywhere.open-project", "Project", "Open project…", Home, OpenProject),
        new("everywhere.close-project", "Project", "Close the project", Home, CloseProject),
        new("everywhere.open-table", "Tables", "Open a file as a table…", Tables, OpenTable),
        new("everywhere.paste-data", "Tables", "Paste data…", Tables, PasteData),
        new("everywhere.find-data", "Tables", "Find data…", Tables, "application.find-data", "Ctrl+K"),
    ];

    /// <summary>The page an address is (its first part: "" is Home), to tell a command's own page.</summary>
    public static string PageOf(string relative)
    {
        var first = relative.Split('?', '#')[0].Split('/')[0];
        return first is "" or "." ? string.Empty : first is "grids" or "tables" or "scripts" ? Scripts : first;
    }
}
