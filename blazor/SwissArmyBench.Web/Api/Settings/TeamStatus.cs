namespace SwissArmyBench.Web.Api.Settings;

/// <summary>GET /team: Settings' Team box (no team, or a team folder joined), the folders, and the one sentence
/// said once after an older GitHub team was put away.</summary>
public sealed record TeamStatus(
    string State,
    string LocalProjects,
    bool LocalProjectsDefault,
    string LibraryFolder,
    bool LibraryDefault,
    string? SharedFolder,
    TeamJoined? Team = null,
    string? Moved = null);
