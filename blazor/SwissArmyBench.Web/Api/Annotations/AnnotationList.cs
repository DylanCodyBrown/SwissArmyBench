namespace SwissArmyBench.Web.Api.Annotations;

/// <summary>A document's annotations (GET /annotations): Kept false when no project is open (they then live on the
/// page only).</summary>
public sealed record AnnotationList
{
    public string? Path { get; init; }

    public IReadOnlyList<AnnotationNote> Notes { get; init; } = [];

    public int Open { get; init; }

    public bool Kept { get; init; }
}
