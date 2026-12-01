using System.Text.Json;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.App;

namespace SwissArmyBench.Web.State;

/// <summary>
/// The ONE lock of the whole app (the owner, 2026-12-01: "one uniform way to lock the whole app when something is
/// processing"). The server announces each long operation (the app_lock notice: start, progress, end); this keeps
/// the locks held and when each began, and the shell's AppLockOverlay draws them once, over every page. Locks nest:
/// the app is locked while any is held. A lock never stays: its end (with a failure's sentence, said as an error),
/// and the socket coming back (the server asked again) both let go.
/// </summary>
public sealed class AppLock : IDisposable
{
    /// <summary>Quick work never flashes: the overlay waits this long after a lock begins (the click's own Busy
    /// mark shows at once meanwhile).</summary>
    public static readonly TimeSpan DefaultShowAfter = TimeSpan.FromMilliseconds(300);

    private readonly ApiClient _api;
    private readonly LiveUpdates _live;
    private readonly Notes _notes;
    private readonly List<HeldLock> _held = [];

    public AppLock(ApiClient api, LiveUpdates live, Notes notes)
    {
        _api = api;
        _live = live;
        _notes = notes;
        _live.NoticeArrived += OnNotice;
        _live.Changed += OnConnection;
    }

    public event Action? Changed;

    /// <summary>The overlay's wait after a lock begins (tests set it).</summary>
    public TimeSpan ShowAfter { get; set; } = DefaultShowAfter;

    /// <summary>The clock (tests set it).</summary>
    public Func<DateTimeOffset> Now { get; set; } = () => DateTimeOffset.UtcNow;

    public IReadOnlyList<HeldLock> Held => _held;

    public bool IsLocked => _held.Count > 0;

    /// <summary>Whether the overlay shows now: a lock held longer than ShowAfter.</summary>
    public bool Showing => _held.Any(h => Now() - h.Since >= ShowAfter);

    /// <summary>The locks the server holds now, asked once (a window that opens while one is held).</summary>
    public async Task StartAsync()
    {
        try
        {
            var answer = await _api.GetAsync<AppLocksAnswer>("/app/locks");
            _held.Clear();
            _held.AddRange(answer.Locks.Select(l => new HeldLock(l, Now() - TimeSpan.FromSeconds(l.Seconds))));
            Changed?.Invoke();
        }
        catch (ApiException)
        {
            // an older server: no locks
        }
    }

    /// <summary>Cancel the lock's operation (where it can stop); a refusal is said as an error.</summary>
    public async Task CancelAsync(string id)
    {
        try
        {
            await _api.PostAsync($"/app/locks/{Uri.EscapeDataString(id)}/cancel");
        }
        catch (ApiException error)
        {
            _notes.Error(error);
        }
    }

    private void OnConnection()
    {
        if (_live.Connected && _held.Count > 0)
        {
            _ = StartAsync(); // the server may have ended it while the socket was down
        }
    }

    private void OnNotice(Notice notice)
    {
        if (notice.Type != "app_lock")
        {
            return;
        }
        AppLockInfo? info;
        try
        {
            info = notice.Body.Deserialize<AppLockInfo>(ApiClient.Json);
        }
        catch (JsonException)
        {
            return;
        }
        if (info is null)
        {
            return;
        }
        var at = _held.FindIndex(h => h.Info.Id == info.Id);
        switch (notice.Text("event"))
        {
            case "end":
                if (at >= 0)
                {
                    _held.RemoveAt(at);
                }
                if (notice.Text("error") is { Length: > 0 } words)
                {
                    _notes.Error(new ApiException(0, new Refusal(words), string.Empty));
                }
                break;
            default:
                if (at >= 0)
                {
                    _held[at] = _held[at] with { Info = info };
                }
                else
                {
                    _held.Add(new HeldLock(info, Now() - TimeSpan.FromSeconds(info.Seconds)));
                }
                break;
        }
        Changed?.Invoke();
    }

    public void Dispose()
    {
        _live.NoticeArrived -= OnNotice;
        _live.Changed -= OnConnection;
    }
}
