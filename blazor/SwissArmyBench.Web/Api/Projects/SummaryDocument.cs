namespace SwissArmyBench.Web.Api.Projects;

/// <summary>One of the project's documents on Home's summary: its kind (notebook, script, sql, powerquery, structure, text: the
/// Files pane's groups), the page it opens on and its whole path (<see cref="Full"/>).</summary>
public sealed record SummaryDocument(
    string Name,
    string Path,
    string Full,
    string Kind,
    string Page);
