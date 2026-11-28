namespace SwissArmyBench.Web.Api.Projects;

/// <summary>Show the difference: the version the app last saved (mine) and the file now (theirs).</summary>
public sealed record GuardDiff(string Path, string? Mine = null, string? Theirs = null, string? By = null);
