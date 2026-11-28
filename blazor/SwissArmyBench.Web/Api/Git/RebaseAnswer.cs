namespace SwissArmyBench.Web.Api.Git;

/// <summary>A rebase's plan or what it did: each file's action, the conflicts, the backup's folder, who else has
/// the project open, and the words.</summary>
public sealed record RebaseAnswer
{
    public string? Version { get; init; }

    public IReadOnlyList<RebaseFile> Files { get; init; } = [];

    public IReadOnlyList<string> Conflicts { get; init; } = [];

    public IReadOnlyList<string> Others { get; init; } = [];

    public string? Backup { get; init; }

    public bool DryRun { get; init; }

    public string Words { get; init; } = string.Empty;
}
