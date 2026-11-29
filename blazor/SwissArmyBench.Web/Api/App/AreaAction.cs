namespace SwissArmyBench.Web.Api.App;

/// <summary>What makes a rail area relevant now (Connect to releases): its words and where it goes in this app.</summary>
public sealed record AreaAction(string Title, string To);
