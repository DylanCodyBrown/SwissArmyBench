namespace SwissArmyBench.Web.State;

/// <summary>One of a note's actions: its label and what it does.</summary>
public sealed record NoteAction(string Label, Func<Task> Run);
