using SwissArmyBench.Web.Api.Workbench;

namespace SwissArmyBench.Web.Pages.Workbench;

/// <summary>
/// One card of the page with no document open: a document of the project's, or a recent file. What its button does
/// is the server's word (GET /workbench/home's `delete`): Delete to the trash, Delete from the library (it goes for
/// good: "Delete", the owner 2026-12-02), or only Remove from Recent (off a list: "Remove"); a project card the Files pane would not delete has no button.
/// </summary>
public sealed record LandingCard(
    string Name,
    string Path,
    string Where,
    string? Delete,
    string? LibraryName,
    string? LibraryKind,
    bool IsRecent)
{
    /// <summary>The server's word for a file of the user's own: it goes to the system's trash.</summary>
    public const string Trash = "trash";

    /// <summary>The server's word for the library's connection or key vault kept in the file.</summary>
    public const string Library = "library";

    /// <summary>The question before a file of the user's own goes to the trash (a card's Delete, the Files pane's).</summary>
    public static (string Title, string Words, string Yes) TrashQuestion(string name) =>
        ($"Delete {name}?", $"{name} goes to the trash.", "Move to the trash");

    /// <summary>A recent file's card, as the server said.</summary>
    public static LandingCard Of(RecentFile recent) =>
        new(FilePaths.Name(recent.Path), recent.Path, "Recent", recent.Delete, recent.LibraryName, recent.LibraryKind, IsRecent: true);

    /// <summary>A project's document: deleted as the Files pane deletes it (its file the user's own), else no button.</summary>
    public static LandingCard Of(TreeFile file, string where) =>
        new(file.Name, file.Full ?? file.Path, where, file.ReadOnly || file.MadeFrom is not null || file.Library ? null : Trash, null, null, IsRecent: false);

    /// <summary>Whether the card has a button at all.</summary>
    public bool HasAction => Delete is Trash or Library || IsRecent;

    /// <summary>The button's accessible name and its icon.</summary>
    public (string Label, string Icon) Button => Delete switch
    {
        Trash => ($"Delete {Name}", "trash"),
        Library => ($"Delete {LibraryName ?? Name} from your library", "trash"),
        _ => ($"Remove {Name} from Recent", "close"),
    };

    /// <summary>The question asked before the button acts (title, words, the yes button), or null: Remove from Recent
    /// deletes nothing, so it asks nothing.</summary>
    public (string Title, string Words, string Yes)? Question => Delete switch
    {
        Trash => TrashQuestion(Name),
        Library when LibraryKind == "vault" => (
            $"Delete the {LibraryName} key vault?",
            "It is deleted from your library, for every project. Its variables stop being set. This cannot be undone.",
            "Delete"),
        Library => (
            $"Delete the {LibraryName} connection?",
            "It is deleted from your library, for every project, with its saved passwords. This cannot be undone.",
            "Delete"),
        _ => null,
    };
}
