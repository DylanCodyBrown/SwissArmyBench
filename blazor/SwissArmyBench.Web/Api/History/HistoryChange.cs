namespace SwissArmyBench.Web.Api.History;

/// <summary>One change as a line: its words (the app's own), kind, file, counts; in a search, its rank and how it
/// was found (words, meaning or both) and where the words were.</summary>
public sealed record HistoryChange(
    string Id,
    string Session = "",
    string Time = "",
    string Kind = "file",
    string Action = "",
    string Target = "",
    string File = "",
    string Words = "",
    string Detail = "",
    int Added = 0,
    int Removed = 0,
    int Edits = 1,
    string Note = "",
    bool Restorable = false,
    int Comments = 0,
    string? Matched = null,
    IReadOnlyList<string>? Why = null);
