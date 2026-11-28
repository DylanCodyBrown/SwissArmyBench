namespace SwissArmyBench.Web.Api.Projects;

/// <summary>GET /presence (and the presence notice): who else is in the open project, and the one line.</summary>
public sealed record WhoIsHere(IReadOnlyList<PresencePerson>? Here = null, string? Words = null);
