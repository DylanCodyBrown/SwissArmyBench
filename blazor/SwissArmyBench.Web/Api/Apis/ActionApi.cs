namespace SwissArmyBench.Web.Api.Apis;

/// <summary>One API's actions.</summary>
public sealed record ActionApi(string Api, IReadOnlyList<ActionLearned> Actions);
