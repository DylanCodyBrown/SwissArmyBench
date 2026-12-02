namespace SwissArmyBench.Web.Api.Annotations;

/// <summary>One annotation as the server reads it from the project's .sab/annotations/ (GET /annotations): its words,
/// the text it was made on, who and when, open or resolved, and where it stands in the file now (or that its text is
/// gone). Never a row or a value: only what someone wrote and the text they selected.</summary>
public sealed record AnnotationNote
{
    public string Id { get; init; } = string.Empty;

    public string Path { get; init; } = string.Empty;

    public int? Cell { get; init; }

    public string Words { get; init; } = string.Empty;

    public string Quote { get; init; } = string.Empty;

    public AnnotationAuthor Author { get; init; } = new(string.Empty, string.Empty);

    public string Time { get; init; } = string.Empty;

    public string Edited { get; init; } = string.Empty;

    /// <summary>open or resolved.</summary>
    public string Status { get; init; } = "open";

    public string ResolvedBy { get; init; } = string.Empty;

    public string Sent { get; init; } = string.Empty;

    /// <summary>Its text is no longer in the file: still listed, resolvable and deletable.</summary>
    public bool Gone { get; init; }

    /// <summary>This computer's person wrote it.</summary>
    public bool Mine { get; init; }

    public bool Agent { get; init; }

    public int Line { get; init; }

    public int Column { get; init; }

    public int End { get; init; }

    public int EndColumn { get; init; }
}
