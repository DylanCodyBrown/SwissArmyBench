using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Settings;

// The Settings page's commands in the one palette (Ctrl+Shift+P): each theme and Copy the agent's prompt; the
// same actions as the page's own controls, applied as they are run.
public partial class SettingsPage : IDisposable
{
    [Inject]
    private Commands Palette { get; set; } = default!;

    protected override void OnInitialized() => Palette.SetPageCommands(PageCommands);

    private IReadOnlyList<PaletteCommand> PageCommands() =>
    [
        .. ThemeState.Choices.Select(c => new PaletteCommand($"settings.theme.{c.Value}", "Settings", $"Theme: {c.Label}", () => Redrawn(() => Theme.SetAsync(c.Value)),
            WhyNot: Theme.Choice == c.Value ? $"The theme is {c.Label}" : null)),
        new("settings.agentPrompt", "Settings", "Copy the prompt that connects an agent", () => Redrawn(CopyPromptAsync)),
    ];

    private Task Redrawn(Func<Task> work) => InvokeAsync(async () =>
    {
        await work();
        StateHasChanged();
    });

    public void Dispose()
    {
        Palette.WithdrawPageCommands(PageCommands);
        GC.SuppressFinalize(this);
    }
}
