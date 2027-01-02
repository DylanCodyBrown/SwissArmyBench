namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>POST /connections/{name}/delta/plan and /apply: the dry run in words (each change, each refusal, the
/// notes on who can still read it), whether it is ready to apply, and, after Apply, whether it was written.</summary>
public sealed record DeltaPlan(
    string Path,
    bool Creating,
    int Version,
    IReadOnlyList<string> Changes,
    IReadOnlyList<string> Refused,
    IReadOnlyList<string> Notes,
    IReadOnlyList<DeltaCheck> Checks,
    bool Ready,
    string Summary,
    int? Rows = null,
    bool? Applied = null);
