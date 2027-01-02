using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Apis;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Apis;

public sealed partial class ApiLearnedSection : IDisposable
{
    private const int SettleMilliseconds = 200;

    private static readonly Dictionary<string, string> _maps = new()
    {
        ["table"] = "a table",
        ["grid"] = "a grid",
        ["detail"] = "a detail card",
        ["form"] = "a form",
        ["metric"] = "a metric",
        ["download"] = "a download",
        ["text"] = "text",
    };

    private ActionContract? _contract;
    private Exception? _error;
    private bool _running;
    private CancellationTokenSource? _settle;

    [Inject]
    private ApisClient Apis { get; set; } = default!;

    [Inject]
    private LiveUpdates Live { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    [Parameter, EditorRequired]
    public string Api { get; set; } = string.Empty;

    /// <summary>The action (the operation's id).</summary>
    [Parameter, EditorRequired]
    public string Action { get; set; } = string.Empty;

    /// <summary>A write (POST, PUT, PATCH, DELETE): no Run here.</summary>
    [Parameter]
    public bool Writes { get; set; }

    /// <summary>The inputs as typed on the operation's form, for Run.</summary>
    [Parameter]
    public Func<IReadOnlyDictionary<string, string>> Inputs { get; set; } = () => new Dictionary<string, string>();

    protected override void OnInitialized() => Live.NoticeArrived += OnNotice;

    protected override Task OnParametersSetAsync() => DrawAsync();

    private async Task DrawAsync()
    {
        try
        {
            _contract = (await Apis.DescribeAsync(Api, Action)).Contract;
            _error = null;
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private static string MapsWords(ActionContract c) =>
        c.MapsTo.Count > 0 ? $" · maps to {string.Join(" or ", c.MapsTo.Select(m => _maps.GetValueOrDefault(m, m)))}" : string.Empty;

    private static string TypeWords(ActionField f) =>
        f.Type + (f.Format is { Length: > 0 } format && format != "mixed" ? (format == "text" ? " in text" : $" ({format})") : string.Empty)
        + (f.Empty ? ", can be empty" : string.Empty);

    private async Task AnswerAsync(ActionOffer offer, bool take)
    {
        await GuardAsync(() => Apis.OfferAsync(Api, Action, offer, take));
        await DrawAsync();
    }

    private async Task RunAsync()
    {
        _running = true;
        await GuardAsync(async () =>
        {
            var got = await Apis.RunActionAsync(Api, Action, Inputs());
            if (!got.Ok && got.Error is { } refused)
            {
                _error = new ApiException(got.Status, new Refusal(refused.Error), string.Empty);
                return;
            }
            var records = got.Records is { } r ? $", {r.Count} record{(r.Count == 1 ? string.Empty : "s")}" : string.Empty;
            _ = Notes.SayAsync($"{got.Status}: {got.Kind}{records} in {got.Paging.Pages} page{(got.Paging.Pages == 1 ? string.Empty : "s")}");
        });
        _running = false;
        await DrawAsync();
    }

    private async Task GuardAsync(Func<Task> work)
    {
        try
        {
            await work();
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    /// <summary>Its shape learned or drifted elsewhere (the agent's run): shown here too.</summary>
    private void OnNotice(Notice notice)
    {
        if (notice.Type != "api_shape_changed" || notice.Text("api") != Api || (notice.Text("action") is { Length: > 0 } of && of != Action))
        {
            return;
        }
        _settle?.Cancel();
        _settle = new CancellationTokenSource();
        var token = _settle.Token;
        _ = InvokeAsync(async () =>
        {
            try
            {
                await Task.Delay(SettleMilliseconds, token);
            }
            catch (TaskCanceledException)
            {
                return;
            }
            await DrawAsync();
            StateHasChanged();
        });
    }

    public void Dispose()
    {
        Live.NoticeArrived -= OnNotice;
        _settle?.Cancel();
        _settle?.Dispose();
    }
}
