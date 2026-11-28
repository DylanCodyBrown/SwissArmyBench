namespace SwissArmyBench.Web.Api.Git;

/// <summary>The signed-in user's repositories (Connect to a GitHub repository's list).</summary>
public sealed record ScmRepositories
{
    public IReadOnlyList<ScmRepositoryChoice> Repositories { get; init; } = [];
}
