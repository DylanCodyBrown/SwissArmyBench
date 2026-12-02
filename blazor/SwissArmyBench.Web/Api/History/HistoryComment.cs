using SwissArmyBench.Web.Api.Annotations;

namespace SwissArmyBench.Web.Api.History;

/// <summary>A comment on a release, a session or a change: its words, its author (the agent's is its model's name),
/// open or resolved, and whether it is this person's own.</summary>
public sealed record HistoryComment(
    string Id,
    string On,
    string Target,
    string Words,
    AnnotationAuthor Author,
    bool Agent = false,
    string Time = "",
    string Edited = "",
    string Status = "open",
    bool Mine = false);
