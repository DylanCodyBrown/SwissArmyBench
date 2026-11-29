using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Routing;

using SwissArmyBench.Web.Navigation;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Layout;

public partial class Rail : IDisposable
{
    private const int MostShown = 99;

    [Inject]
    private NavigationManager Nav { get; set; } = default!;

    [Inject]
    private RailState RailState { get; set; } = default!;

    [Inject]
    private Commands Commands { get; set; } = default!;

    private string ToggleWords => RailState.Names ? "Icons only" : "Show names";

    /// <summary>The area the address names (a page off the rail marks the area it belongs to).</summary>
    private string? Current => Areas.AreaOfPath(Nav.ToBaseRelativePath(Nav.Uri));

    /// <summary>The base's areas, Canvas and Widgets only while a mode offers them, an extension's areas before
    /// Session (each drawn as a page of its own from its data).</summary>
    private IEnumerable<RailArea> Shown
    {
        get
        {
            var extensions = RailState.ExtensionAreas
                .Where(extra => extra.Shown)
                .Select(extra => new RailArea(extra.Area, extra.Name, extra.Icon, extra.Route));
            var shown = Areas.All
                .Where(area => RailState.CanvasOn || area.Area is not (Areas.Canvas or Areas.Widgets))
                .Where(area => RailState.CodeAppOn || area.Area != Areas.CodeApp)
                .ToList();
            var session = shown.FindIndex(area => area.Area == Areas.Session);
            return shown
                .Take(session)
                .Concat(extensions)
                .Concat(shown.Skip(session));
        }
    }

    protected override void OnInitialized()
    {
        Nav.LocationChanged += OnLocationChanged;
        RailState.Changed += OnRailChanged;
        Commands.SetPlaces(Places);
    }

    /// <summary>The palette's way to every page of the rail (on every page: the owner, 2026-11-29, "One palette
    /// everywhere"), to every built-in area, shown on the rail or not, and each one's action.</summary>
    private IReadOnlyList<PaletteCommand> Places() =>
    [
        .. Shown.Where(area => RailState.ExtensionAreas.All(extra => extra.Area != area.Area))
            .Select(area => new PaletteCommand($"goto.{area.Area}", "Go to", area.Name, () => Go(area.Route.Length > 0 ? area.Route : "./"), area.Keys)),
        .. RailState.ExtensionAreas.Select(area => new PaletteCommand($"go.{area.Area}", "Go to", area.Name, () => Go(area.Route))),
        .. RailState.Actions.Select(action => new PaletteCommand($"do.{action.To}", "Project", action.Title, () => Go(action.To))),
    ];

    private Task Go(string to)
    {
        Nav.NavigateTo(to);
        return Task.CompletedTask;
    }

    private string LabelOf(RailArea area) =>
        area.Area == Areas.Session && RailState.Unseen > 0 ? $"Session, {RailState.Unseen} new" : area.Name;

    private Task ToggleNamesAsync() => RailState.SetNamesAsync(!RailState.Names);

    private void OnLocationChanged(object? sender, LocationChangedEventArgs e) => StateHasChanged();

    private void OnRailChanged() => InvokeAsync(StateHasChanged);

    public void Dispose()
    {
        Nav.LocationChanged -= OnLocationChanged;
        RailState.Changed -= OnRailChanged;
        Commands.SetPlaces(null);
        GC.SuppressFinalize(this);
    }
}
