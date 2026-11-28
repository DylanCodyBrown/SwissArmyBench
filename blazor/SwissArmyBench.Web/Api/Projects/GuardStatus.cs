namespace SwissArmyBench.Web.Api.Projects;

/// <summary>GET /project/guard (and the project_guard notice): the files changed outside Swiss Army Bench and the
/// one line that says so (null: nothing).</summary>
public sealed record GuardStatus(string? Project = null, IReadOnlyList<GuardFile>? Files = null, string? Words = null)
{
    public IReadOnlyList<GuardFile> Listed => Files ?? [];
}
