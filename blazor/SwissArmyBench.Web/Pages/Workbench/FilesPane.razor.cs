using Microsoft.AspNetCore.Components;
using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

public partial class FilesPane
{
    /// <summary>The file actions the page carries out (FileActionsDialog): rename, duplicate, delete, and a package's.</summary>
    public const string Rename = "rename";
    public const string Duplicate = "duplicate";
    public const string Delete = "delete";
    public const string RenamePackage = "rename-package";
    public const string NewPackageHere = "new-package";
    public const string DeletePackage = "delete-package";

    private readonly HashSet<string> _unfolded = [];
    private string _find = string.Empty;
    private ShownMenu? _menu;

    [Parameter, EditorRequired]
    public string Page { get; set; } = "scripts";

    /// <summary>The project's pinned documents: a Markdown file's right click pins or unpins it.</summary>
    [Inject]
    private PinnedDocs Pins { get; set; } = default!;

    [Parameter]
    public CodeTree? Tree { get; set; }

    /// <summary>The document in front (marked in the list).</summary>
    [Parameter]
    public string? Current { get; set; }

    [Parameter]
    public EventCallback OnRefresh { get; set; }

    [Parameter]
    public EventCallback OnNew { get; set; }

    /// <summary>A symbol's line: its file opened there.</summary>
    [Parameter]
    public EventCallback<(string Path, int Line)> OnOpenAt { get; set; }

    /// <summary>A file action (its file, or null for a new package in scripts/), for the page.</summary>
    [Parameter]
    public EventCallback<(TreeFile? File, string Action)> OnAction { get; set; }

    protected override Task OnInitializedAsync() => Pins.Loaded ? Task.CompletedTask : Pins.RefreshAsync();

    private (string Title, string One) Words => Page == "scripts" ? ("Workbench", "script") : ("Notebooks", "notebook");

    /// <summary>The groups with the files Find matches (a path, a module, or a symbol of its outline).</summary>
    private List<(TreeGroup Group, List<TreeFile> Files)> Shown
    {
        get
        {
            var q = _find.Trim();
            return (Tree?.Groups ?? [])
                .Select(g => (Group: g, Files: q.Length == 0 ? g.Files.ToList() : g.Files.Where(f => Matches(f.Path) || Matches(f.Module ?? string.Empty) || (f.Outline ?? []).Any(SymbolMatches)).ToList()))
                .Where(g => g.Files.Count > 0 || q.Length == 0)
                .ToList();
        }
    }

    private bool Matches(string text) => text.Contains(_find.Trim(), StringComparison.OrdinalIgnoreCase);

    private bool SymbolMatches(TreeSymbol s) => Matches(s.Name) || s.Children.Any(SymbolMatches);

    private static IEnumerable<(TreeSymbol Symbol, int Depth)> Flat(IEnumerable<TreeSymbol> symbols, int depth) =>
        symbols.SelectMany(s => Flat(s.Children, depth + 1).Prepend((s, depth)));

    private void Fold(string full)
    {
        if (!_unfolded.Remove(full))
        {
            _unfolded.Add(full);
        }
    }

    private bool Same(string path) => string.Equals(path, Current, StringComparison.Ordinal);

    /// <summary>A module or a SQL file of the user's own: it has the right click's actions (never a made, library or
    /// other file).</summary>
    private bool Own(TreeFile file) => Page == "scripts" && !file.ReadOnly && file.MadeFrom is null && !file.Library
        && (file.Path.EndsWith(".py", StringComparison.Ordinal) || IsSql(file));

    // A SQL file or a Power Query file: renamed and deleted from here, never duplicated as a module is.
    private static bool IsSql(TreeFile file) => file.Path.EndsWith(".sql", StringComparison.OrdinalIgnoreCase) || PowerQueryFileView.IsFile(file.Path);

    /// <summary>A file opens on its kind's page (a notebook on Notebooks, a .py on Scripts).</summary>
    private static string AddressOf(string path) =>
        $"{(path.EndsWith(".ipynb", StringComparison.OrdinalIgnoreCase) ? "notebooks" : "scripts")}?path={Uri.EscapeDataString(path)}";

    /// <summary>A Markdown file of the project's own: its right click pins it to the project's Home, or unpins it.</summary>
    private bool Pinnable(TreeFile file) => !file.ReadOnly && !file.Library && Pins.RelativeOf(file.Path) is not null;

    private bool HasMenu(TreeFile file) => Own(file) || Pinnable(file);

    private MenuEntry PinEntry(TreeFile file) => Pins.IsPinned(file.Path)
        ? new("Unpin from project home", "pin", () => Pins.UnpinAsync(file.Path))
        : new("Pin to project home", "pin", () => Pins.PinAsync(file.Path));

    private async Task MenuAsync(MouseEventArgs at, TreeFile file)
    {
        if (Pinnable(file))
        {
            await Pins.RefreshAsync();
            _menu = new ShownMenu($"{file.Name} actions", [PinEntry(file)], at.ClientX, at.ClientY);
            return;
        }
        if (!Own(file))
        {
            return;
        }
        Func<Task> act(string action) => () => OnAction.InvokeAsync((file, action));
        List<MenuEntry> entries = IsSql(file)
            ? [new("Rename…", "edit", act(Rename)), new("Delete", "trash", act(Delete))]
            :
            [
                new("Rename…", "edit", act(Rename)),
                new("Duplicate", "copy", act(Duplicate)),
                new("Delete", "trash", act(Delete)),
            ];
        if (file.Name == "__init__.py")
        {
            entries.AddRange([MenuEntry.Separator, new("Rename package…", "edit", act(RenamePackage)), new("New package here…", "folder", act(NewPackageHere)), new("Delete package", "trash", act(DeletePackage))]);
        }
        _menu = new ShownMenu($"{file.Name} actions", entries, at.ClientX, at.ClientY);
    }

    private Task KeyAsync(KeyboardEventArgs e, TreeFile file) => !Own(file)
        ? Task.CompletedTask
        : e.Key switch
        {
            "F2" => OnAction.InvokeAsync((file, Rename)),
            "Delete" => OnAction.InvokeAsync((file, Delete)),
            _ => Task.CompletedTask,
        };
}
