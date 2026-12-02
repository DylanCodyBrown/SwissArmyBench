using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Annotations;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Components;

public partial class ReviewPanel
{
    // A file's own save (or another's) is read again this long after its notice, so its notes are placed on it.
    private const int SettleMilliseconds = 600;

    private bool _open = true;
    private bool _sending;
    private string? _error;
    private string? _boundTo;

    [Inject]
    private AgentInboxClient Inbox { get; set; } = default!;

    [Inject]
    private AnnotationsClient Annotations { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    [Inject]
    private Dialogs Dialogs { get; set; } = default!;

    [Parameter, EditorRequired]
    public ReviewComments Review { get; set; } = default!;

    /// <summary>The document as the agent is told of it: its path, else its tab's title.</summary>
    [Parameter, EditorRequired]
    public string Path { get; set; } = string.Empty;

    /// <summary>The document's editors from the top (a notebook's cells: "cell 3"), so the comments list in its order.</summary>
    [Parameter]
    public Func<IReadOnlyList<string>>? Parts { get; set; }

    /// <summary>The comments changed (the tab's count follows).</summary>
    [Parameter]
    public EventCallback OnChanged { get; set; }

    // A document keeps the one ReviewComments for as long as its tab is open.
    protected override void OnInitialized()
    {
        Review.Changed += OnReviewChanged;
        Live.NoticeArrived += OnNotice;
    }

    /// <summary>Its notes read from the project as its path is known (and again when it is renamed), once it is
    /// drawn: never holding the document's first render.</summary>
    protected override void OnAfterRender(bool firstRender)
    {
        if (_boundTo != Path && IsFile(Path))
        {
            _boundTo = Path;
            var path = Path;
            _ = InvokeAsync(() => Review.BindAsync(Annotations, path));
        }
    }

    private static bool IsFile(string path) => path.Contains('/', StringComparison.Ordinal) || path.Contains('\\', StringComparison.Ordinal) || path.Contains('.', StringComparison.Ordinal);

    /// <summary>The list shown (the reader's count opens it).</summary>
    public void Open()
    {
        _open = true;
        StateHasChanged();
    }

    private void OnReviewChanged() => _ = InvokeAsync(async () =>
    {
        StateHasChanged();
        await OnChanged.InvokeAsync();
    });

    private void OnNotice(Notice notice)
    {
        if (notice.Type == "annotations_changed")
        {
            _ = InvokeAsync(() => Review.LoadAsync());
        }
        else if (notice.Type == "file_changed" && notice.Text("path") is { } changed && SamePath(changed, Path))
        {
            _ = InvokeAsync(async () =>
            {
                await Task.Delay(SettleMilliseconds);
                await Review.LoadAsync(placed: true);
            });
        }
    }

    private static bool SamePath(string a, string b) => string.Equals(a.Replace('\\', '/'), b.Replace('\\', '/'), StringComparison.OrdinalIgnoreCase);

    private void ShowResolved(ChangeEventArgs e)
    {
        Review.ShowResolved = e.Value is true;
        StateHasChanged();
    }

    private void Dismiss()
    {
        _error = null;
        Review.ClearError();
    }

    /// <summary>The open annotations sent as one message; they are marked sent and stay (the project's) or, kept on
    /// this page only, cleared once they went. A send that fails keeps them and says why.</summary>
    public async Task SendAsync()
    {
        if (_sending || Review.Count == 0)
        {
            return;
        }
        _sending = true;
        _error = null;
        try
        {
            await Review.RefreshAsync();
            var open = Review.Ordered(Parts?.Invoke()).Where(c => !c.Resolved).ToList();
            var items = open.Select(c => new ReviewItem(c.Line, Math.Max(c.End, c.Line), c.Code, c.Text, c.Part, c.ByAgent ? "agent" : "user")).ToList();
            var sent = await Inbox.ReviewAsync(Path, items);
            if (Review.Kept)
            {
                await Review.MarkSentAsync(open);
            }
            else
            {
                await Review.ClearAsync();
            }
            var masked = sent.Masked > 0 ? $" ({sent.Masked} secret value{(sent.Masked == 1 ? string.Empty : "s")} masked)" : string.Empty;
            await Notes.SayAsync($"Sent {sent.Comments} annotation{(sent.Comments == 1 ? string.Empty : "s")} to the agent{masked}. They stay until someone resolves them.");
        }
        catch (ApiException error)
        {
            _error = $"Not sent: {error.Refusal.Error} The annotations are kept.";
        }
        catch (HttpRequestException)
        {
            _error = "Not sent: the app's server did not answer. The annotations are kept.";
        }
        finally
        {
            _sending = false;
        }
    }

    /// <summary>Every annotation kept on this page thrown away (a file outside the project), asked first.</summary>
    public async Task ClearAsync()
    {
        if (Review.Count > 0 && await Dialogs.AskYesNoAsync("Annotations", $"Throw away {Review.CountWords} on {Path}? They were not sent.", "Clear", danger: true))
        {
            await Review.ClearAsync();
        }
    }

    private async Task DeleteAsync(ReviewComment comment)
    {
        var whose = comment.Author.Length > 0 ? $"{comment.Byline}'s annotation" : "the annotation";
        if (await Dialogs.AskYesNoAsync("Delete annotation", $"Delete {whose} on {comment.Where}? Everyone loses it.", "Delete", danger: true))
        {
            await Review.RemoveAsync(comment.Id);
        }
    }

    public void Dispose()
    {
        Review.Changed -= OnReviewChanged;
        Live.NoticeArrived -= OnNotice;
        GC.SuppressFinalize(this);
    }
}
