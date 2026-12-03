using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Pages.Workbench;
using SwissArmyBench.Web.Pages.Workbench.Docs;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Home;

public partial class PinnedReader
{
    private const string FullScreenKind = "pin-reading";
    private const string ChangedWords = "Someone else changed this file since it was opened here.";

    private readonly ReviewComments _review = new();
    private ReviewPanel? _panel;
    private TextFileView? _textView;
    private IJSObjectReference? _module;
    private IJSObjectReference? _escapes;
    private DotNetObjectReference<PinnedReader>? _self;
    private string? _text;
    private double? _modified;
    private string? _hash;
    private bool _dirty;
    private string? _elsewhere;
    private Exception? _error;
    private string _view = TextFiles.Preview;

    [Inject]
    private WorkbenchClient Workbench { get; set; } = default!;

    [Inject]
    private PinnedDocs Pins { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private PopOuts PopOuts { get; set; } = default!;

    [Inject]
    private Dialogs Dialogs { get; set; } = default!;

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    /// <summary>The pinned document's path, relative to the project.</summary>
    [Parameter, EditorRequired]
    public string Path { get; set; } = string.Empty;

    [Parameter]
    public EventCallback OnClose { get; set; }

    private string WholePath => Pins.WholeOf(Path);

    private string Title => Pins.Cards.FirstOrDefault(c => c.Path == Path)?.Title ?? Path.Split('/')[^1];

    protected override async Task OnInitializedAsync()
    {
        _view = Pins.ViewOf(Path);
        Live.NoticeArrived += OnNotice;
        _review.Changed += OnReview;
        await ReadAsync();
    }

    protected override async Task OnAfterRenderAsync(bool firstRender)
    {
        if (!firstRender)
        {
            return;
        }
        _self = DotNetObjectReference.Create(this);
        await Js.InvokeVoidAsync("sab.fullScreen", true, FullScreenKind);
        _module = await Js.InvokeAsync<IJSObjectReference>("import", "./js/documents.js");
        _escapes = await _module.InvokeAsync<IJSObjectReference>("escapes", null, _self);
    }

    private void OnReview() => _ = InvokeAsync(StateHasChanged);

    /// <summary>The file read (again): its text, time and hash; nothing unsaved after it.</summary>
    private async Task ReadAsync()
    {
        try
        {
            var opened = await Workbench.OpenScriptAsync(WholePath);
            (_text, _modified, _hash, _dirty, _elsewhere) = (opened.Text, opened.Modified, opened.Hash, false, null);
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task SetViewAsync(string view)
    {
        if (_textView is not null)
        {
            await _textView.CommitAsync(); // a block being edited written back first
        }
        _view = view;
        Pins.Remember(Path, view);
    }

    private void Typed(string text)
    {
        if (text != _text)
        {
            (_text, _dirty) = (text, true);
        }
    }

    /// <summary>A block edited in place or a task ticked: saved at once, as the Scripts page does.</summary>
    private async Task EditedInPlaceAsync(string text)
    {
        _text = text;
        await SaveAsync();
    }

    private async Task KeyAsync(string key)
    {
        if (key is "save" or "saveAs")
        {
            await SaveAsync();
        }
    }

    /// <summary>Saved over the file only as it was opened: another's change since asks Reload or Keep mine.</summary>
    private async Task SaveAsync(bool force = false)
    {
        if (_text is null)
        {
            return;
        }
        try
        {
            var saved = await Workbench.SaveScriptAsync(WholePath, _text, _modified, force);
            (_modified, _hash, _dirty, _elsewhere) = (saved.Modified, saved.Hash, false, null);
        }
        catch (ApiException error) when (error.Status == 409)
        {
            (_dirty, _elsewhere) = (true, ChangedWords);
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private async Task ReloadAsync()
    {
        await ReadAsync();
        await _review.LoadAsync(placed: true);
    }

    /// <summary>Keep mine: this text stays and its Save writes over the file as it is now.</summary>
    private async Task KeepMineAsync()
    {
        _elsewhere = null;
        await SaveAsync(force: true);
    }

    /// <summary>The file changed anywhere (the agent's edit, a teammate's save): read again at once when nothing is
    /// unsaved here, else Reload or Keep mine. This reader's own save says the same hash and is passed over.</summary>
    private void OnNotice(Notice notice)
    {
        if (notice.Type != "file_changed" || notice.Text("path") is not { } path
            || !string.Equals(path.Replace('\\', '/'), WholePath, StringComparison.OrdinalIgnoreCase))
        {
            return;
        }
        var hash = notice.Text("hash");
        if (hash is not null && hash == _hash)
        {
            return;
        }
        _ = InvokeAsync(async () =>
        {
            if (_dirty || hash is null)
            {
                _elsewhere = hash is null ? "Its file is gone." : ChangedWords;
            }
            else
            {
                await ReadAsync();
            }
            StateHasChanged();
        });
    }

    /// <summary>Into a window of its own by the app's one pop-out: the Scripts page's tab of the file.</summary>
    private async Task PopOutAsync()
    {
        if (_dirty)
        {
            await SaveAsync();
        }
        await PopOuts.PopAsync(PopOutKeys.DocumentKey(WholePath), Title, $"workbench?path={Uri.EscapeDataString(WholePath)}");
        await CloseAsync();
    }

    [JSInvokable]
    public Task Escape() => InvokeAsync(CloseAsync);

    private async Task CloseAsync()
    {
        if (_textView is not null)
        {
            await _textView.CommitAsync();
        }
        if (_dirty && !await Dialogs.AskYesNoAsync("Close", $"{Title} has changes that are not saved. Close it anyway?", "Close", danger: true))
        {
            return;
        }
        await OnClose.InvokeAsync();
    }

    public async ValueTask DisposeAsync()
    {
        Live.NoticeArrived -= OnNotice;
        _review.Changed -= OnReview;
        try
        {
            await Js.InvokeVoidAsync("sab.fullScreen", false, FullScreenKind);
            if (_escapes is not null)
            {
                await _escapes.InvokeVoidAsync("stop");
                await _escapes.DisposeAsync();
            }
            if (_module is not null)
            {
                await _module.DisposeAsync();
            }
        }
        catch (JSDisconnectedException)
        {
            // the page is going
        }
        _self?.Dispose();
    }
}
