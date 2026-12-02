namespace SwissArmyBench.Web.Api.Annotations;

/// <summary>Where a new annotation is made: a selection of an editor's text (Source and its lines and columns), or of
/// the rendered Markdown (Rendered: the blocks' lines in Source and the words selected). The server anchors it.</summary>
public sealed record AnnotationSelection(
    string Source,
    int Line,
    int Column,
    int End,
    int EndColumn,
    string? Rendered = null);
