using SwissArmyBench.Web.Api;

namespace SwissArmyBench.Web.Pages.Canvas;

/// <summary>The canvas's wiring: an In's source or an Event's actions sent as one change.</summary>
public partial class CanvasPage
{
    /// <summary>An In's source or an Event's actions; refused in place with the server's reason.</summary>
    private async Task WireAsync(WireChange change)
    {
        if (_view.State is not { } state)
        {
            return;
        }
        var body = new Dictionary<string, object?>
        {
            ["kind"] = "wire",
            ["id"] = change.Id,
            ["port"] = change.Port,
            ["wire"] = change.Wire,
            ["version"] = state.Version,
            ["window"] = Window,
        };
        try
        {
            Take(await Canvases.CommandAsync(state.Canvas, body));
        }
        catch (ApiException error) when (error.Status == Conflict)
        {
            await ReloadAsync();
            throw;
        }
    }
}
