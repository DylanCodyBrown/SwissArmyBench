using SwissArmyBench.Web.Api.History;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>One row of History's tree as drawn: a release, a session, a change, a node's comments, or this sitting's
/// live log. Its key names it (r:, s:, c:, m:, live) and its level indents it.</summary>
public sealed record HistoryRow(
    string Key,
    string Kind,
    int Level,
    HistoryRelease? Release = null,
    HistorySession? Session = null,
    HistoryChange? Change = null,
    string Parent = "");
