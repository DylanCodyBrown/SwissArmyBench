namespace SwissArmyBench.Web.Api.Git;

/// <summary>The Releases page (GET /git/releases): signed in, the open project, a copy's own line, the repository,
/// the base and the latest release, the releases, the unreleased changes, behind, the next numbers.</summary>
public sealed record ReleasesStatus
{
    public bool SignedIn { get; init; }

    public string? Account { get; init; }

    public bool Device { get; init; }

    public IReadOnlyList<string> TokenSteps { get; init; } = [];

    public IReadOnlyList<string> LeftOut { get; init; } = [];

    public bool Checking { get; init; } = true;

    public ReleaseProject? Project { get; init; }

    public ReleaseCopy? Copy { get; init; }

    public bool Connected { get; init; }

    public string? Repository { get; init; }

    public string? Url { get; init; }

    public string? Version { get; init; }

    public string? Base { get; init; }

    public IReadOnlyDictionary<string, string> Next { get; init; } = new Dictionary<string, string>();

    public string Default { get; init; } = "patch";

    public bool First { get; init; }

    public IReadOnlyList<ReleaseRow> Releases { get; init; } = [];

    public Unreleased? Unreleased { get; init; }

    public Behind? Behind { get; init; }

    public IReadOnlyList<string> Conflicts { get; init; } = [];

    public string? Top { get; init; }

    public string? Error { get; init; }

    /// <summary>A project not connected to GitHub releases here: its version and the history's record only.</summary>
    public bool Local { get; init; }

    /// <summary>The notes to start from: the app's own summary of the unreleased changes (the person edits them).</summary>
    public string? Draft { get; init; }
}
