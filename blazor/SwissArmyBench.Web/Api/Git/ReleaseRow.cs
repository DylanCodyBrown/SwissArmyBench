namespace SwissArmyBench.Web.Api.Git;

/// <summary>One released version: its number, date, who, notes, the one before and the files changed since it.</summary>
public sealed record ReleaseRow
{
    public string Version { get; init; } = string.Empty;

    public string Tag { get; init; } = string.Empty;

    public string Date { get; init; } = string.Empty;

    public string Who { get; init; } = string.Empty;

    public string Notes { get; init; } = string.Empty;

    public string Url { get; init; } = string.Empty;

    public string? Since { get; init; }

    public IReadOnlyList<ReleaseFile> Files { get; init; } = [];

    public string Words { get; init; } = string.Empty;
}
