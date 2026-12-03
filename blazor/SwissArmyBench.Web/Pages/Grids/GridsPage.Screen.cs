using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Grids;

// What a table's view shows (the Workbench's Output), for the agent's app_screen (State/ScreenState): the table in front, the tabs, a split.
public partial class GridsPage
{
    [Inject]
    private ScreenState Screen { get; set; } = default!;

    private Dictionary<string, object?> ScreenPart() => new()
    {
        ["table"] = _info is { } info
            ? TableScreen.Of(info, _selection, _total, _onScreen)
                .Append(new("split", _split?.Where(_infos.ContainsKey).Select(id => _infos[id].Dataset).ToList()))
                .Append(new("query", QueryScreen()))
                .Append(new("stale", _stale.Keys.ToList()))
                .ToDictionary(part => part.Key, part => part.Value)
            : null,
    };
}
