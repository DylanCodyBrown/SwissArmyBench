namespace SwissArmyBench.Web.Api.Settings;

/// <summary>A team folder Find team folders found (or one joined before that does not answer).</summary>
public sealed record TeamFound(
    string Path,
    string Name,
    string Kind,
    bool Reachable,
    int Projects,
    string Why = "",
    bool Joined = false);
