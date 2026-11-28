namespace SwissArmyBench.Web.Api.Projects;

/// <summary>Someone else in the open project now: their name, computer, page and file (names only).</summary>
public sealed record PresencePerson(
    string Name,
    string Computer = "",
    string Page = "",
    string File = "",
    int SecondsAgo = 0);
