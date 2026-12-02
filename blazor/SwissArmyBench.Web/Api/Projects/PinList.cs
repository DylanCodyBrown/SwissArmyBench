namespace SwissArmyBench.Web.Api.Projects;

/// <summary>The open project's pinned documents (GET /project/pins), in their order; How says how to pin when there
/// are none; Project is the project's folder (null: none open).</summary>
public sealed record PinList
{
    public IReadOnlyList<PinCard> Pins { get; init; } = [];

    public string How { get; init; } = string.Empty;

    public string? Project { get; init; }
}
