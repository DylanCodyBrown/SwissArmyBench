namespace SwissArmyBench.Web.Api.App;

/// <summary>GET /app/locks: the locks held now.</summary>
public sealed record AppLocksAnswer(IReadOnlyList<AppLockInfo> Locks, bool Locked);
