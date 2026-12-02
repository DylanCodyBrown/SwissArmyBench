namespace SwissArmyBench.Web.Api.Projects;

/// <summary>One pinned document's card on Home (GET /project/pins): its title, a few lines of plain text, a to-do
/// list's tasks, its open annotations, when it changed and by whom where known; Gone when its file is not there.</summary>
public sealed record PinCard
{
    public string Path { get; init; } = string.Empty;

    public string Title { get; init; } = string.Empty;

    public bool Gone { get; init; }

    public string Excerpt { get; init; } = string.Empty;

    public int Annotations { get; init; }

    public PinTasks? Tasks { get; init; }

    /// <summary>The file's time (seconds since 1970), or null.</summary>
    public double? Changed { get; init; }

    public string? By { get; init; }

    public string Words { get; init; } = string.Empty;
}
