namespace SwissArmyBench.Web.Api.Settings;

/// <summary>POST /team/find: the team folders found, the words, why it stopped early.</summary>
public sealed record TeamFind(IReadOnlyList<TeamFound> Folders, string Words, string? Stopped = null);
