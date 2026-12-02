using Microsoft.JSInterop;

using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;

namespace SwissArmyBench.Web.Pages.Workbench.Docs;

// Annotations in the rendered Markdown (the owner, 2026-12-02: "Collaborators can annotate markdown file by
// highlighting and right clicking and when I hover over the annotation you can see the comments left"): the open ones
// highlighted on their text (documents.js marks: its words found past the Markdown's marks, else its whole block),
// the pointer over one shows its notes (the document's Annotations bar draws the hover), and a selection's right
// click has Annotate…: the note anchors on the source text it came from (the server finds it).
public partial class MarkdownReader
{
    private ReviewComments? _following;
    private (double X, double Y, int Line, int End, string Selected)? _annotateMenu;
    private (double X, double Y, int Line, int End, string Selected, string Where)? _asking;

    /// <summary>The open document's annotations (the page that holds it hands them down); null: none to show.</summary>
    [Microsoft.AspNetCore.Components.CascadingParameter]
    public ReviewComments? Review { get; set; }

    /// <summary>A selection here can be annotated: the notes are the project's.</summary>
    private bool Annotatable => Review is { Kept: true };

    private static int EndOf(MarkdownBlock block) => block.Line + Math.Max(1, block.Lines) - 1;

    /// <summary>The selection's menu (built as it is drawn, so its entry keeps the selection after the menu closes).</summary>
    private IReadOnlyList<MenuEntry> AnnotateEntries => _annotateMenu is { } at
        ?
        [
            new("Annotate…", "chat", () =>
            {
                var where = at.End > at.Line ? $"lines {at.Line}-{at.End}" : $"line {at.Line}";
                _asking = (at.X, at.Y, at.Line, at.End, at.Selected, where);
                StateHasChanged();
                return Task.CompletedTask;
            }, Keys: "Ctrl+Alt+M"),
        ]
        : [];

    private void Follow()
    {
        if (ReferenceEquals(_following, Review))
        {
            return;
        }
        Unfollow();
        _following = Review;
        if (_following is not null)
        {
            _following.Changed += OnReviewChanged;
        }
    }

    private void Unfollow()
    {
        if (_following is not null)
        {
            _following.Changed -= OnReviewChanged;
        }
        _following = null;
    }

    private void OnReviewChanged() => _ = InvokeAsync(StateHasChanged);

    /// <summary>The open notes highlighted on the text drawn (documents.js draws them again only when they, the
    /// text or the blocks Blazor drew changed).</summary>
    private async Task MarkAsync()
    {
        if (_module is null || Review is null)
        {
            return;
        }
        var notes = Review.Open.Where(c => c.Part.Length == 0).Select(c => new { id = c.Id, line = c.Line, end = Math.Max(c.Line, c.End), text = c.Code }).ToList();
        var key = $"{_readFor?.GetHashCode()}|{_blocks.Count}|{_read}|{_editing}|{string.Join(';', notes.Select(n => $"{n.id}:{n.line}:{n.end}:{n.text}"))}";
        await _module.InvokeVoidAsync("marks", _host, notes, key);
    }

    /// <summary>A right click on a selection of the rendered text: its blocks' lines and the words selected.</summary>
    [JSInvokable]
    public Task AnnotateAsk(int line, int end, string selected, double x, double y) => InvokeAsync(() =>
    {
        _annotateMenu = (x, y, line, end, selected);
        StateHasChanged();
    });

    /// <summary>The pointer over highlighted notes (their ids; none: it left them).</summary>
    [JSInvokable]
    public void MarkHover(List<int> ids, double x, double y)
    {
        if (ids.Count == 0)
        {
            Review?.Unhover();
            return;
        }
        Review?.Hover(ids, x, y);
    }

    private async Task AnnotatedAsync(string words)
    {
        if (_asking is not { } asking || Review is null)
        {
            return;
        }
        _asking = null;
        await Review.AddRenderedAsync(_readFor ?? Text, asking.Line, asking.End, asking.Selected, words);
    }
}
