namespace SwissArmyBench.Web.Api.Settings;

/// <summary>The team folder this computer has joined, on a share: its name, folder, whether it answers and the one
/// line said while it does not.</summary>
public sealed record TeamJoined(
    string Kind = "folder",
    string? Name = null,
    string? Folder = null,
    bool Reachable = true,
    string? Words = null,
    string? Offline = null)
{
    /// <summary>The team's name as the box shows it.</summary>
    public string Title => Name ?? Folder ?? "";
}
