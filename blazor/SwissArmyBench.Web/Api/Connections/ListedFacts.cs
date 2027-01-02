namespace SwissArmyBench.Web.Api.Connections;

/// <summary>A listed connection's kind as the pages treat it (domain/connection_usage.py kind_facts): the actions
/// its detail offers beside the usual.</summary>
public sealed record ListedFacts(IReadOnlyList<string>? Actions = null);
