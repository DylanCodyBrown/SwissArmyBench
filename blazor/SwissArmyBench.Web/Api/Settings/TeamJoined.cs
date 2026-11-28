namespace SwissArmyBench.Web.Api.Settings;

/// <summary>The team this computer has joined: a repository (its address on GitHub and sync words) or a team folder
/// on a share (its name, folder, whether it answers and the one line said while it does not).</summary>
public sealed record TeamJoined(
    string? Repository = null,
    string? Url = null,
    TeamSync? Sync = null,
    string Kind = "repository",
    string? Name = null,
    string? Folder = null,
    bool Reachable = true,
    string? Words = null,
    string? Offline = null)
{
    /// <summary>A team folder on a share (no Pull, no Push).</summary>
    public bool IsFolder => Kind == "folder";

    /// <summary>The team's name as the box shows it.</summary>
    public string Title => (IsFolder ? Name : Repository) ?? Folder ?? "";
}
