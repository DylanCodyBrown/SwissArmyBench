namespace SwissArmyBench.Web.Api.Git;

/// <summary>A file a version changed: its path, added, changed or removed, its letter, its line counts (none for a
/// file that is not text).</summary>
public sealed record ReleaseFile
{
    public string Path { get; init; } = string.Empty;

    public string Change { get; init; } = string.Empty;

    public string Letter { get; init; } = string.Empty;

    public int? Added { get; init; }

    public int? Removed { get; init; }
}
