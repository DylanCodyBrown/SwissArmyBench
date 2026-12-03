using System.Globalization;

using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Home;

public partial class PinnedDocuments
{
    private (string Title, double X, double Y, IReadOnlyList<MenuEntry> Entries)? _menu;

    [Inject]
    private PinnedDocs Pins { get; set; } = default!;

    [Inject]
    private ScreenState Screen { get; set; } = default!;

    [Inject]
    private NavigationManager Nav { get; set; } = default!;

    protected override async Task OnInitializedAsync()
    {
        Pins.Changed += OnPins;
        Screen.Show(this, Read);
        await Pins.RefreshAsync();
    }

    private void OnPins() => _ = InvokeAsync(() =>
    {
        StateHasChanged();
        Screen.Touch();
    });

    /// <summary>The cards and the one read full screen, for the agent's app_screen: names and counts, never the text.</summary>
    private IReadOnlyDictionary<string, object?> Read()
    {
        var reading = Pins.Cards.FirstOrDefault(c => c.Path == Pins.Reading);
        return new Dictionary<string, object?>
        {
            ["home"] = new Dictionary<string, object?>
            {
                ["pinned"] = Pins.Cards.Select(c => new { path = c.Path, title = c.Title, annotations = c.Annotations, gone = c.Gone }).ToList(),
                ["reading"] = reading is null ? null : new { path = reading.Path, title = reading.Title, view = Pins.ViewOf(reading.Path), annotations = reading.Annotations },
            },
        };
    }

    private void Open(string path) => Pins.Read(path);

    private void Close() => Pins.Read(null);

    private void Menu(MouseEventArgs at, PinCard card)
    {
        var index = Pins.Cards.ToList().FindIndex(c => c.Path == card.Path);
        var first = index == 0 ? "It is the first" : null;
        var last = index == Pins.Cards.Count - 1 ? "It is the last" : null;
        _menu = (card.Title, at.ClientX, at.ClientY,
        [
            new("Open", "eye", () => Done(() => Open(card.Path))),
            new("Open in the Workbench", "code", () => Done(() => Nav.NavigateTo($"workbench?path={Uri.EscapeDataString(Pins.WholeOf(card.Path))}"))),
            MenuEntry.Separator,
            new("Move left", "back", () => Pins.MoveAsync(card.Path, "left"), first),
            new("Move right", "forward", () => Pins.MoveAsync(card.Path, "right"), last),
            MenuEntry.Separator,
            new("Unpin", "pin", () => Pins.UnpinAsync(card.Path)),
        ]);
    }

    private static Task Done(Action act)
    {
        act();
        return Task.CompletedTask;
    }

    /// <summary>"Changed 2 hours ago by Sam Ortiz"; by whom only where it is known.</summary>
    public static string ChangedWords(PinCard card)
    {
        if (card.Changed is not { } seconds)
        {
            return string.Empty;
        }
        var at = DateTimeOffset.FromUnixTimeMilliseconds((long)(seconds * 1000));
        var ago = DateTimeOffset.Now - at;
        var when = ago.TotalMinutes < 1 ? "just now"
            : ago.TotalHours < 1 ? $"{(int)ago.TotalMinutes} min ago"
            : ago.TotalDays < 1 ? $"{(int)ago.TotalHours} h ago"
            : at.ToLocalTime().ToString("d MMM", CultureInfo.InvariantCulture);
        return card.By is { Length: > 0 } by ? $"Changed {when} by {by}" : $"Changed {when}";
    }

    public void Dispose()
    {
        Pins.Changed -= OnPins;
        Screen.Hide(this);
        GC.SuppressFinalize(this);
    }
}
