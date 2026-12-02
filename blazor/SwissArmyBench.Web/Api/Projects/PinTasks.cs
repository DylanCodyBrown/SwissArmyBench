namespace SwissArmyBench.Web.Api.Projects;

/// <summary>A pinned to-do list's tasks: done of all, and "4 of 9 done".</summary>
public sealed record PinTasks(int Done, int All, string Words);
