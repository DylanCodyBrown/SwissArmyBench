namespace SwissArmyBench.Web.Api.Git;

/// <summary>One file of a rebase: taken, kept, merged, deleted or conflict.</summary>
public sealed record RebaseFile(string Path, string Action);
