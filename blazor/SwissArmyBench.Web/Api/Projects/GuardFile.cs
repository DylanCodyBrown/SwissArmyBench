namespace SwissArmyBench.Web.Api.Projects;

/// <summary>One file outside the app's word: changed, deleted or added; whether it can be put back or compared;
/// who saved it when a teammate's presence says so.</summary>
public sealed record GuardFile(string Path, string State, bool Restore = false, bool Diff = false, string? By = null)
{
    /// <summary>The file's name, as the notice names it.</summary>
    public string Name => Path.Contains('/') ? Path[(Path.LastIndexOf('/') + 1)..] : Path;
}
