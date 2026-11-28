namespace SwissArmyBench.Web.Api.Settings;

/// <summary>POST /team/join or /team/start with a folder: joined or started, or the question asked first.</summary>
public sealed record TeamFolderMade(string? Joined = null, string? Started = null, TeamQuestion? Ask = null);
