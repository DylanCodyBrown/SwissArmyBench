namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>POST /connections/{name}/delta/state: the Delta table at a path as it is now, as a design (none yet:
/// Exists false; HasFiles when the folder holds files that are not a Delta table).</summary>
public sealed record DeltaState(
    string Path,
    bool Exists,
    bool HasFiles = false,
    int? Version = null,
    DeltaDesign? Design = null,
    DeltaProtocol? Protocol = null);
