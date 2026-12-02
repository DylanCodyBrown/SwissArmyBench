using System.Text.Json;

using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// Annotations on the open documents (the owner, 2026-11-27; saved with the project and shared since 2026-12-02): each
// document's own (OpenDocument.Review, drawn by its editors and its ReviewPanel); here the tab's count following them
// and the palette's commands. A tab closes without asking about them: nothing is lost any more. The agent's
// "comments", "comments.add" and "comments.remove" are answered by the server (services/workbench_window.py), signed
// with its model's name; a window asked them answers what it shows, and the send is the user's only.
public partial class WorkbenchPage
{
    private const string OnlyTheUserSends = "Only the user sends annotations (Send to agent on the document): what they send reaches you through agent_inbox.";
    private const string TheServerAnswers = "Annotations are the project's: workbench_window \"comments.add\" and \"comments.remove\" with a path are answered by the app's server.";

    private const string NotPinnable = "Only a Markdown file of the open project is pinned to its Home";

    /// <summary>The project's pinned documents (a Markdown document's "…" and the palette pin or unpin it).</summary>
    [Inject]
    private PinnedDocs Pins { get; set; } = default!;

    /// <summary>Pin to project home, or Unpin from project home, for a Markdown file of the open project.</summary>
    private MenuEntry? PinEntry(OpenDocument doc) => doc.Path is { } path && Pins.RelativeOf(path) is not null
        ? Pins.IsPinned(path)
            ? new("Unpin from project home", "pin", () => Pins.UnpinAsync(path))
            : new("Pin to project home", "pin", () => Pins.PinAsync(path))
        : null;

    private List<PaletteCommand> PinCommands()
    {
        var why = Front?.Path is { } path && Pins.RelativeOf(path) is not null ? null : NotPinnable;
        var pinned = why is null && Pins.IsPinned(Front!.Path);
        return
        [
            new("doc.pin", "Documents", "Pin to project home", () => Pins.PinAsync(Front!.Path!), WhyNot: why ?? (pinned ? "It is pinned" : null)),
            new("doc.unpin", "Documents", "Unpin from project home", () => Pins.UnpinAsync(Front!.Path!), WhyNot: why ?? (pinned ? null : "It is not pinned")),
        ];
    }

    private void ReviewChanged()
    {
        Screen.Touch();
        StateHasChanged();
    }

    private List<PaletteCommand> ReviewCommands()
    {
        var none = Front is null ? NoDocument : Front.Review.Count == 0 ? "This document has no open annotations" : null;
        var clear = none ?? (Front!.Review.Kept ? "Saved with the project: resolve them instead" : null);
        return
        [
            new("review.comment", "Annotations", "Annotate the selection…", () => Front is { } doc ? doc.Review.AskAsync(ReviewPartInFront(doc)) : Task.CompletedTask, "Ctrl+Alt+M", NeedsDocument),
            new("review.send", "Annotations", "Send the annotations to the agent", () => Front?.ReviewPanel?.SendAsync() ?? Task.CompletedTask, WhyNot: none),
            new("review.clear", "Annotations", "Clear the annotations", () => Front?.ReviewPanel?.ClearAsync() ?? Task.CompletedTask, WhyNot: clear),
        ];
    }

    private static string ReviewPartInFront(OpenDocument doc) => doc.NotebookView?.Selected is { } cell ? $"cell {cell.Number}" : string.Empty;

    private Task<CommandAnswer?> ReviewAnswerAsync(string command, JsonElement args) => command switch
    {
        "comments" => Task.FromResult<CommandAnswer?>(ReviewAt(ReviewDocument(args))),
        "comments.add" or "comments.remove" => throw new InvalidOperationException(TheServerAnswers),
        "review.send" or "review.clear" => throw new InvalidOperationException(OnlyTheUserSends),
        _ => Task.FromResult<CommandAnswer?>(null),
    };

    // {"path"}: the open document of that path; none named: the one in front.
    private OpenDocument ReviewDocument(JsonElement args)
    {
        var path = TextOf(args, "path");
        var found = path is { Length: > 0 }
            ? _documents.FirstOrDefault(d => string.Equals(d.ReviewPath.Replace('\\', '/'), path.Replace('\\', '/'), StringComparison.OrdinalIgnoreCase))
            : Front;
        return found ?? throw new InvalidOperationException(path is { Length: > 0 } ? $"{path} is not open on this page: \"documents\" lists what is." : NoDocument);
    }

    private static CommandAnswer ReviewAt(OpenDocument doc) => new(
        new
        {
            document = doc.ReviewPath,
            comments = doc.Review.Ordered(doc.ReviewParts())
                .Select(c => new { id = c.Key, where = c.Where, line = c.Line, end = c.End, part = c.Part, comment = c.Text, by = c.Byline, status = c.Resolved ? "resolved" : "open" })
                .ToList(),
        },
        doc.Path,
        doc.Title,
        null);
}
