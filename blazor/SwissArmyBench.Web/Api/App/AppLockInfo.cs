namespace SwissArmyBench.Web.Api.App;

/// <summary>One lock of the whole app as the server says it (services/app_lock.py): what is happening in words, who
/// started it, how long it has run, its step and share when known, and whether Cancel can stop it.</summary>
public sealed record AppLockInfo(string Id, string Words)
{
    public string Who { get; init; } = "user";

    public double Seconds { get; init; }

    public string Step { get; init; } = string.Empty;

    public int? Percent { get; init; }

    public bool Cancellable { get; init; }
}
