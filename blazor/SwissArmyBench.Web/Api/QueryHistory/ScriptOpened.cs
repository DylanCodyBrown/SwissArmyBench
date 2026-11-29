namespace SwissArmyBench.Web.Api.QueryHistory;

/// <summary>POST /queries/history/script: the script to open, at its line; made when its own file was gone.</summary>
public sealed record ScriptOpened(string Path, int Line, bool Made);
