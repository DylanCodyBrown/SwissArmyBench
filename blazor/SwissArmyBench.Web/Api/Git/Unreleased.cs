namespace SwissArmyBench.Web.Api.Git;

/// <summary>The changes since the base: their count, files and words ("4 files changed since 1.2.0"), and how many
/// files a release takes.</summary>
public sealed record Unreleased
{
    public int Count { get; init; }

    public IReadOnlyList<ReleaseFile> Files { get; init; } = [];

    public string Words { get; init; } = string.Empty;

    public int Going { get; init; }

    public IReadOnlyList<string> Large { get; init; } = [];
}
