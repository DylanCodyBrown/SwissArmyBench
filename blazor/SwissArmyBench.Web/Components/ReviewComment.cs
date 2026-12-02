using SwissArmyBench.Web.Api.Annotations;

namespace SwissArmyBench.Web.Components;

/// <summary>One annotation on an open document (the owner, 2026-11-27; saved and shared since 2026-12-02): the lines
/// it covers as the edits have left them, the text there, what was said, who said it and when, open or resolved.
/// Key is its id in the project's .sab/annotations/ (null: one kept on this page only, for a file outside the open
/// project). It is never text of the file.</summary>
public sealed class ReviewComment
{
    public ReviewComment(int id, string part, string text, bool byAgent)
    {
        Id = id;
        Part = part;
        Text = text;
        ByAgent = byAgent;
    }

    /// <summary>This page's number for it (the editor's decoration names it).</summary>
    public int Id { get; }

    /// <summary>Which editor of the document it is on: a notebook's "cell 3"; empty for a file of one editor.</summary>
    public string Part { get; }

    public string Text { get; set; }

    /// <summary>A note the agent left, signed with its model's name, marked as the agent's.</summary>
    public bool ByAgent { get; private set; }

    public string? Key { get; private set; }

    /// <summary>Who wrote it: a person's name, or the agent's model's name.</summary>
    public string Author { get; private set; } = string.Empty;

    /// <summary>When it was written, UTC as the server keeps it.</summary>
    public string When { get; private set; } = string.Empty;

    public bool Resolved { get; set; }

    public string ResolvedBy { get; private set; } = string.Empty;

    /// <summary>Its text is no longer in the file: listed, never drawn.</summary>
    public bool Gone { get; private set; }

    /// <summary>This computer's person wrote it: Edit and Delete are theirs.</summary>
    public bool Mine { get; private set; } = true;

    public bool Sent { get; set; }

    /// <summary>Drawn on its editor: open, and its text still there.</summary>
    public bool Drawn => !Resolved && !Gone;

    /// <summary>Delete is its author's: a person's own note, or an agent's note (any person may take it away).</summary>
    public bool Deletable => Mine || ByAgent;

    public int Line { get; set; }

    public int Column { get; set; }

    public int End { get; set; }

    public int EndColumn { get; set; }

    /// <summary>The text it covers, as last read from the editor (or the text it was made on).</summary>
    public string Code { get; set; } = string.Empty;

    /// <summary>"line 12", "lines 12-15", "cell 3, line 2".</summary>
    public string Where
    {
        get
        {
            var lines = End > Line ? $"lines {Line}-{End}" : $"line {Line}";
            return Part.Length > 0 ? $"{Part}, {lines}" : lines;
        }
    }

    /// <summary>"Claude Opus 5.5 · agent", "Avery Lin".</summary>
    public string Byline => ByAgent ? $"{Author} · agent" : Author;

    public void Place(ReviewPlace place)
    {
        Line = place.Line;
        Column = place.Column;
        End = place.End;
        EndColumn = place.EndColumn;
        Code = place.Code;
    }

    /// <summary>Its facts as the server read them; its place too when `placed` (else the editor's stays).</summary>
    public void Take(AnnotationNote note, bool placed)
    {
        (Key, Text, Author, When, ByAgent, Mine) = (note.Id, note.Words, note.Author.Name, note.Time, note.Agent, note.Mine);
        (Resolved, ResolvedBy, Gone, Sent) = (note.Status == "resolved", note.ResolvedBy, note.Gone, note.Sent.Length > 0);
        if (placed || Line == 0)
        {
            (Line, Column, End, EndColumn, Code) = (note.Line, Math.Max(1, note.Column), Math.Max(note.Line, note.End), note.EndColumn, note.Quote);
        }
    }
}
