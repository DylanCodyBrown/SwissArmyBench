namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>One side of a query's diff: its label (the run, the file now), when, and its text.</summary>
public sealed record DiffSide(string Label, string? When, string Text, string? Id = null, string? Path = null);
