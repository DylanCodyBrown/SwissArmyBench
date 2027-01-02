namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>What the lake counts before a change is written: its name and its words.</summary>
public sealed record DeltaCheck(string Name, string Words);
