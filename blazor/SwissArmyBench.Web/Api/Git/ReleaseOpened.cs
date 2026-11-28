namespace SwissArmyBench.Web.Api.Git;

/// <summary>A released version written as a copy or a new project: its folder, version and file count.</summary>
public sealed record ReleaseOpened
{
    public string Folder { get; init; } = string.Empty;

    public string Version { get; init; } = string.Empty;

    public int Files { get; init; }
}
