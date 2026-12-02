namespace SwissArmyBench.Web.Api.History;

/// <summary>A session: who (a person, the agent's model name, or Outside Swiss Army Bench), when and how long, the
/// app's title and summary, a person's name for it, the agent's purpose, its count of changes; a search's found ones.</summary>
public sealed record HistorySession(
    string Id,
    string Who = "",
    bool Agent = false,
    string Kind = "person",
    string Started = "",
    string Ended = "",
    bool Open = false,
    int Seconds = 0,
    string Name = "",
    string Purpose = "",
    string Title = "",
    string Summary = "",
    string Words = "",
    int Changes = 0,
    IReadOnlyList<HistoryChange>? Found = null);
