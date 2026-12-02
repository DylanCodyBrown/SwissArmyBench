namespace SwissArmyBench.Web.Api.History;

/// <summary>GET /history/lines: a file's runs of lines, each with its last change.</summary>
public sealed record HistoryLines(string Path, IReadOnlyList<HistoryLineRange> Lines, int Known = 0);
