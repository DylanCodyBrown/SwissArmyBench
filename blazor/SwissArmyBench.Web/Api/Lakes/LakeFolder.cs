namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A folder under a lake path: its path, its name, and whether it is a Delta table.</summary>
public sealed record LakeFolder(string Path, string Name, bool Delta);
