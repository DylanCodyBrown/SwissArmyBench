namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history: the open project's releases, Unreleased first, each with its sessions; the notes a release
/// would start from; the sessions open now.</summary>
public sealed record HistoryTree(
    string? Project,
    IReadOnlyList<HistoryRelease> Releases,
    int Unreleased = 0,
    string Draft = "",
    IReadOnlyList<string>? Open = null,
    string Version = "");
