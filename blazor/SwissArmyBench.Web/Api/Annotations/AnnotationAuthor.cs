namespace SwissArmyBench.Web.Api.Annotations;

/// <summary>Who wrote an annotation: the name shown (an agent's is its model's name) and whether it is the agent's.</summary>
public sealed record AnnotationAuthor(string Name, string Login, bool Agent = false);
