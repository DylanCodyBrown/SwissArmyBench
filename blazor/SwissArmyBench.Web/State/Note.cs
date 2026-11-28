namespace SwissArmyBench.Web.State;

/// <summary>One of the page's notes: a short line (Words), or an error from background work (Error); a line may carry
/// one action (its label and what it does: Undo, Show on the Analyze board), or several (Actions: a server's notice
/// with its own, See what changed and Open as a copy).</summary>
public sealed record Note(
    string? Words,
    Exception? Error,
    string? ActionLabel = null,
    Func<Task>? Action = null,
    IReadOnlyList<NoteAction>? Actions = null);
