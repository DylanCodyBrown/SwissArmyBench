namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A CHECK constraint: its name and the condition every row must meet (Spark SQL, as Delta keeps it).</summary>
public sealed record DeltaConstraint(string Name, string Check);
