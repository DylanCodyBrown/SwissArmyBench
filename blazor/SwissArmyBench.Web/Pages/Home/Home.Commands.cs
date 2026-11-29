using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Home;

/// <summary>Home's own commands in the palette (the owner, 2026-11-29: "One palette everywhere"): New project, Open
/// project…, Open a file as a table, Paste data and Close the project; from another page the palette comes here and
/// runs them (State/EverywhereCommands).</summary>
public partial class Home
{
    [Inject]
    private Commands Palette { get; set; } = default!;

    private IReadOnlyList<PaletteCommand> PageCommands() =>
    [
        new(EverywhereCommands.NewProject, "Project", "New project…", () => ToProjectsAnd(() => _newOpen = true)),
        new(EverywhereCommands.OpenProject, "Project", "Open project…", OpenProjectAsync),
        new(EverywhereCommands.OpenTable, "Tables", "Open a file as a table…", OpenFileAsync),
        new(EverywhereCommands.PasteData, "Tables", "Paste data as a table…", () => ToProjectsAnd(() => _pasting = true)),
        new(EverywhereCommands.CloseProject, "Project", "Close the project", CloseProjectAsync, WhyNot: Project.Current is null ? "No project is open" : null),
    ];

    // New project and Paste data are the projects page's dialogs: from the summary it is shown first.
    private Task ToProjectsAnd(Action open)
    {
        if (View != ProjectsView)
        {
            Nav.NavigateTo($"./?view={ProjectsView}");
        }
        open();
        StateHasChanged();
        return Task.CompletedTask;
    }

    private async Task CloseProjectAsync()
    {
        await GuardAsync(() => ProjectAsks.CloseAsync(Dialogs, Project, Projects));
        await LoadAsync();
    }
}
