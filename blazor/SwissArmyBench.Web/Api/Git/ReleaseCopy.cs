namespace SwissArmyBench.Web.Api.Git;

/// <summary>A released version open as a read-only copy: its version, its working project and its line.</summary>
public sealed record ReleaseCopy
{
    public string Version { get; init; } = string.Empty;

    public string Project { get; init; } = string.Empty;

    public string Repository { get; init; } = string.Empty;

    public string Words { get; init; } = string.Empty;
}
