using SwissArmyBench.Web.Api.App;

namespace SwissArmyBench.Web.State;

/// <summary>A lock the app holds, and when it began on this window's clock.</summary>
public sealed record HeldLock(AppLockInfo Info, DateTimeOffset Since);
