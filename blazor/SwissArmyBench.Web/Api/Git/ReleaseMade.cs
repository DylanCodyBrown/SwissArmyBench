namespace SwissArmyBench.Web.Api.Git;

/// <summary>A release made: its number, tag, page and words.</summary>
public sealed record ReleaseMade
{
    public string Version { get; init; } = string.Empty;

    public string Tag { get; init; } = string.Empty;

    public string Url { get; init; } = string.Empty;

    public string Words { get; init; } = string.Empty;
}
