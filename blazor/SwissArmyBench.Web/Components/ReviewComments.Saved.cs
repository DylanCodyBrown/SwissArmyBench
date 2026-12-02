using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Annotations;

namespace SwissArmyBench.Web.Components;

// The annotations saved with the project (the owner, 2026-12-02: "One kind, saved"): read from the server, a new one
// written there (the server anchors it on the selected text and places it again whenever the file is read), its
// words, resolve and delete written there too; a teammate's note arrives with the annotations_changed notice. The
// hover (the notes on a range: who, when, what) is one per document, drawn by its Annotations bar.
public sealed partial class ReviewComments
{
    private const string CellPrefix = "cell ";

    /// <summary>The server's door to the notes; null: this page's own (a test, or nothing bound yet).</summary>
    public AnnotationsClient? Client { get; private set; }

    /// <summary>The document's path as the server knows it.</summary>
    public string? Path { get; private set; }

    /// <summary>The notes are the project's (saved, shared): false for a file outside the open project.</summary>
    public bool Kept { get; private set; }

    private bool Bound => Client is not null && Path is not null && Kept;

    /// <summary>The notes the pointer is over (their ids), and where: the hover shows who, when and what.</summary>
    public IReadOnlyList<int> Hovered { get; private set; } = [];

    public double HoverX { get; private set; }

    public double HoverY { get; private set; }

    /// <summary>Bind the document's notes to the server (its path), then read them.</summary>
    public async Task BindAsync(AnnotationsClient client, string path)
    {
        (Client, Path) = (client, path);
        await LoadAsync(placed: true);
    }

    /// <summary>The document's notes read again: a new one drawn, a resolved or deleted one taken away. `placed`:
    /// each takes the server's place (the file read again); otherwise a drawn one keeps where its editor moved it.</summary>
    public async Task LoadAsync(bool placed = false)
    {
        if (Client is null || Path is null)
        {
            return;
        }
        AnnotationList list;
        try
        {
            list = await Client.ListAsync(Path);
        }
        catch (ApiException)
        {
            Said(kept: false); // a file outside the open project: its notes stay on this page
            return;
        }
        catch (HttpRequestException)
        {
            return;
        }
        if (list.Kept && (list.Notes.Count > 0 || _items.Any(c => c.Key is not null)))
        {
            await TakeAsync(list.Notes, placed);
            Kept = true;
            Changed?.Invoke();
            return;
        }
        Said(list.Kept);
    }

    /// <summary>Whether the notes are the project's, said only when it changed (nothing drawn again otherwise).</summary>
    private void Said(bool kept)
    {
        if (Kept != kept)
        {
            Kept = kept;
            Changed?.Invoke();
        }
    }

    private async Task TakeAsync(IReadOnlyList<AnnotationNote> notes, bool placed)
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        foreach (var note in notes)
        {
            seen.Add(note.Id);
            var found = _items.FirstOrDefault(c => c.Key == note.Id);
            (bool Drawn, int Line, int Column, int End, int EndColumn, string Text)? before = found is null ? null : (found.Drawn, found.Line, found.Column, found.End, found.EndColumn, found.Text);
            if (found is null)
            {
                found = new ReviewComment(++_ids, PartOf(note.Cell), note.Words, note.Agent);
                _items.Add(found);
            }
            found.Take(note, placed || before is not { Drawn: true });
            if (before != (found.Drawn, found.Line, found.Column, found.End, found.EndColumn, found.Text))
            {
                await EraseAsync(found);
                await DrawAsync(found);
            }
        }
        foreach (var gone in _items.Where(c => c.Key is not null && !seen.Contains(c.Key)).ToList())
        {
            _items.Remove(gone);
            await EraseAsync(gone);
        }
    }

    /// <summary>A note on a selection of the rendered Markdown: the source it came from (`source`, lines line..end)
    /// and the words selected; the server finds them past the Markdown's marks.</summary>
    public Task<ReviewComment?> AddRenderedAsync(string source, int line, int end, string selected, string text) =>
        Bound ? SaveNewAsync(string.Empty, new(source, line, 1, end, 1, selected), text) : Task.FromResult<ReviewComment?>(null);

    private async Task<ReviewComment?> SaveNewAsync(string part, AnnotationSelection at, string text)
    {
        try
        {
            Error = null;
            var note = await Client!.AddAsync(Path!, CellOf(part), text.Trim(), at);
            var made = new ReviewComment(++_ids, part, note.Words, note.Agent);
            made.Take(note, placed: true);
            _items.Add(made);
            await DrawAsync(made);
            Changed?.Invoke();
            return made;
        }
        catch (ApiException error)
        {
            Error = error.Refusal.Error;
        }
        catch (HttpRequestException)
        {
            Error = "The app's server did not answer: the annotation was not saved.";
        }
        Changed?.Invoke();
        return null;
    }

    /// <summary>A change written to the server first (a note of this page's own: nothing to write). False: refused,
    /// said in Error.</summary>
    private async Task<bool> SavedAsync(ReviewComment found, Func<string, Task> write)
    {
        if (found.Key is null || Client is null)
        {
            return true;
        }
        try
        {
            Error = null;
            await write(found.Key);
            return true;
        }
        catch (ApiException error)
        {
            Error = error.Refusal.Error;
        }
        catch (HttpRequestException)
        {
            Error = "The app's server did not answer: nothing changed.";
        }
        Changed?.Invoke();
        return false;
    }

    /// <summary>Send to agent went: the notes it sent are marked sent (they stay open until someone resolves them).</summary>
    public async Task MarkSentAsync(IReadOnlyList<ReviewComment> sent)
    {
        var keys = sent.Where(c => c.Key is not null).Select(c => c.Key!).ToList();
        if (Client is not null && keys.Count > 0)
        {
            await Client.SentAsync(keys);
        }
        foreach (var comment in sent)
        {
            comment.Sent = true;
        }
        Changed?.Invoke();
    }

    /// <summary>The pointer is over these notes (an editor's range, a highlight of the rendered Markdown).</summary>
    public void Hover(IReadOnlyList<int> ids, double x, double y)
    {
        var shown = ids.Where(id => Find(id) is { Drawn: true }).ToList();
        if (shown.SequenceEqual(Hovered))
        {
            return;
        }
        (Hovered, HoverX, HoverY) = (shown, x, y);
        Changed?.Invoke();
    }

    /// <summary>The pointer is on the hover itself: it stays (its Resolve and Delete within reach).</summary>
    public bool HoverHeld { get; set; }

    public void Unhover(bool force = false)
    {
        if (HoverHeld && !force)
        {
            return;
        }
        HoverHeld = false;
        if (Hovered.Count > 0)
        {
            Hovered = [];
            Changed?.Invoke();
        }
    }

    public void ClearError()
    {
        Error = null;
        Changed?.Invoke();
    }

    private static string PartOf(int? cell) => cell is { } number ? $"{CellPrefix}{number}" : string.Empty;

    private static int? CellOf(string part) =>
        part.StartsWith(CellPrefix, StringComparison.Ordinal) && int.TryParse(part[CellPrefix.Length..], out var number) ? number : null;
}
