using System.Globalization;

using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Web;
using Microsoft.JSInterop;

using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

public partial class HtmlDesign
{
    // The classic workbenchHtml.ts limits: the pane's heights, a design's own height at most, an arrow key's step.
    private const int MinHeight = 60;
    private const int MaxHeight = 2000;
    private const int AutoMax = 640;
    private const int Step = 16;
    private const int BigStep = 80;

    private ElementReference _stage;
    private ElementReference _grip;
    private IJSObjectReference? _module;
    private IJSObjectReference? _design;
    private DotNetObjectReference<HtmlDesign>? _self;
    private int _fit = 160;
    private string? _drawn;

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    [Inject]
    private ThemeState Theme { get; set; } = default!;

    [Parameter, EditorRequired]
    public CellModel Cell { get; set; } = default!;

    /// <summary>The user sized the pane (its height kept in the cell).</summary>
    [Parameter]
    public EventCallback OnResized { get; set; }

    private int Shown => Math.Clamp(Cell.Height ?? Math.Min(_fit, AutoMax), MinHeight, MaxHeight);

    private string StageStyle => string.Create(CultureInfo.InvariantCulture, $"height: {Shown}px");

    protected override async Task OnAfterRenderAsync(bool firstRender)
    {
        if (firstRender)
        {
            _self = DotNetObjectReference.Create(this);
            _module = await Js.InvokeAsync<IJSObjectReference>("import", "./js/workbench.js");
            _design = await _module.InvokeAsync<IJSObjectReference>("design", _stage, _self);
            await _module.InvokeVoidAsync("grip", _grip, _self);
        }
        await DrawAsync();
    }

    /// <summary>The page drawn again when it (or the theme) changed.</summary>
    private async Task DrawAsync()
    {
        var key = $"{Page}\u0000{Theme.Effective}";
        if (_design is null || key == _drawn)
        {
            return;
        }
        _drawn = key;
        await _design.InvokeVoidAsync("show", Page, Theme.Effective is "dark" or "hc-dark");
    }

    /// <summary>The whole page to draw as it is (a TSX cell's, from its route).</summary>
    [Parameter, EditorRequired]
    public string Page { get; set; } = string.Empty;

    [JSInvokable]
    public Task Fits(double height)
    {
        _fit = (int)Math.Ceiling(Math.Clamp(height, MinHeight, MaxHeight));
        return InvokeAsync(StateHasChanged);
    }

    [JSInvokable]
    public Task Resized(double height) => InvokeAsync(() => SizeAsync((int)Math.Round(height)));

    private async Task SizeAsync(int? height)
    {
        Cell.Height = height is { } h ? Math.Clamp(h, MinHeight, MaxHeight) : null;
        await OnResized.InvokeAsync();
    }

    private Task GripKeyAsync(KeyboardEventArgs e)
    {
        var step = e.ShiftKey ? BigStep : Step;
        return e.Key switch
        {
            "ArrowUp" => SizeAsync(Shown - step),
            "ArrowDown" => SizeAsync(Shown + step),
            "Home" => SizeAsync(MinHeight),
            "End" => SizeAsync(MaxHeight),
            "Enter" or " " => SizeAsync(null),
            _ => Task.CompletedTask,
        };
    }

    public async ValueTask DisposeAsync()
    {
        try
        {
            if (_design is not null)
            {
                await _design.InvokeVoidAsync("stop");
                await _design.DisposeAsync();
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
