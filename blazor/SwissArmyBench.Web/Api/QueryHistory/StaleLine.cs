namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>One line of how out of date a table is: ran, script or source, its words, and whether it says stale.</summary>
public sealed record StaleLine(string Kind, string Words, bool Stale);
