namespace SwissArmyBench.Web.Api.Git;

/// <summary>A release newer than the base: its number, the words ("Behind 1.4.0: rebase needed ..."), the line under
/// them, what it changed and the files you changed too.</summary>
public sealed record Behind
{
    public string Version { get; init; } = string.Empty;

    public string? Base { get; init; }

    public string Words { get; init; } = string.Empty;

    public string Line { get; init; } = string.Empty;

    public IReadOnlyList<ReleaseFile> Files { get; init; } = [];

    public IReadOnlyList<string> Overlap { get; init; } = [];
}
