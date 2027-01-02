namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>POST /connections/{name}/lake/browse {action: list}: the folders under a path.</summary>
public sealed record LakeFolders(string Path, bool Delta, IReadOnlyList<LakeFolder> Folders);
