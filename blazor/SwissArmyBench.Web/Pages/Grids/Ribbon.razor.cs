using Microsoft.AspNetCore.Components;

using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Components;

namespace SwissArmyBench.Web.Pages.Grids;

public partial class Ribbon
{
    // The caption names the first two columns, then how many more.
    private const int NamedInCaption = 2;

    // The More menu opens this far below the pointer (the button's own height, about).
    private const double MenuDrop = 12;

    [Parameter, EditorRequired]
    public GridInfo Info { get; set; } = default!;

    [Parameter, EditorRequired]
    public GridSelection Selection { get; set; } = GridSelection.None;

    /// <summary>"Connection: Finance", or "Connection…" while it is read.</summary>
    [Parameter]
    public string ConnectionLabel { get; set; } = "Connection…";

    /// <summary>The steps strip, drawn as the Transformations row.</summary>
    [Parameter]
    public RenderFragment? Steps { get; set; }

    /// <summary>The Compare row, drawn only while two grids are side by side.</summary>
    [Parameter]
    public RenderFragment? Compare { get; set; }

    /// <summary>Whether the headers show the column profiles (Profiles in headers pressed).</summary>
    [Parameter]
    public bool ProfilesOn { get; set; }

    /// <summary>A tool was pressed: its id (the page runs it on the selected columns).</summary>
    [Parameter]
    public EventCallback<string> OnTool { get; set; }

    private IReadOnlyList<string> Target => Selection.Target;

    private string ColumnCaption => Target.Count switch
    {
        0 => NoColumnHint,
        <= NamedInCaption => string.Join(", ", Target),
        _ => $"{string.Join(", ", Target.Take(NamedInCaption))} +{Target.Count - NamedInCaption}",
    };

    /// <summary>The Column row's words while no column is picked: what to do, not a greyed row with no reason (the
    /// visual review's finding 14).</summary>
    public const string NoColumnHint = "Click a column header to use these";

    private (double X, double Y)? _more;

    private IEnumerable<RibbonTool> TableTools => RibbonTools.LabelledTools(Info, ConnectionLabel);

    private IReadOnlyList<MenuEntry> MoreEntries =>
        [.. RibbonTools.More(Info, ConnectionLabel).Select(t => new MenuEntry(t.Label, t.Icon, () => OnTool.InvokeAsync(t.Id), t.Disabled, Id: t.Id))];

    private void OpenMore(MouseEventArgs e) => _more = (e.ClientX, e.ClientY + MenuDrop);

    private IEnumerable<RibbonTool> ColumnTools => RibbonTools.Column(Info, Target, ProfilesOn);
}
