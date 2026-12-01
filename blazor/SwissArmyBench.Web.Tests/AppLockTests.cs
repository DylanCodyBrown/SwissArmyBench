using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Layout;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The ONE lock of the whole app (State/AppLock, Layout/AppLockOverlay): it waits 300 ms before it shows,
/// locks nest, Cancel asks the server, and a failure lets go with its one sentence.</summary>
public sealed class AppLockTests : AppTestContext
{
    private readonly CannedServer _server = new CannedServer()
        .Answer("GET /app/locks", """{"locks": [], "locked": false}""")
        .Answer("POST /app/locks/lock2/cancel", """{"cancelled": "lock2", "by": "user"}""");

    private DateTimeOffset _now = new(2026, 12, 1, 10, 0, 0, TimeSpan.Zero);

    public AppLockTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
    }

    private AppLock Lock()
    {
        var held = Get<AppLock>();
        held.Now = () => _now;
        return held;
    }

    private static string Start(string id, string words, bool cancellable = false) =>
        $$"""{"type": "app_lock", "event": "start", "id": "{{id}}", "words": "{{words}}", "who": "user", "seconds": 0, "step": "", "percent": null, "cancellable": {{(cancellable ? "true" : "false")}}}""";

    [Fact]
    public void QuickWorkNeverFlashesTheLockShowsAfterItsWait()
    {
        var held = Lock();
        var overlay = Render<AppLockOverlay>();
        Get<LiveUpdates>().Notice(Start("lock1", "Opening larkfield…"));

        Assert.True(held.IsLocked);
        Assert.False(held.Showing);
        Assert.Empty(overlay.FindAll(".app-lock"));

        _now += TimeSpan.FromMilliseconds(350);
        overlay.Render();
        Assert.Contains("Opening larkfield…", overlay.Find(".app-lock").TextContent);

        Get<LiveUpdates>().Notice("""{"type": "app_lock", "event": "end", "id": "lock1", "words": "Opening larkfield…", "seconds": 1}""");
        overlay.Render();
        Assert.False(held.IsLocked);
        Assert.Empty(overlay.FindAll(".app-lock"));
    }

    [Fact]
    public void LocksNestAndTheAppUnlocksWhenTheLastEnds()
    {
        var held = Lock();
        held.ShowAfter = TimeSpan.Zero;
        var overlay = Render<AppLockOverlay>();
        var live = Get<LiveUpdates>();
        live.Notice(Start("lock1", "Opening larkfield…"));
        live.Notice(Start("lock2", "Installing 3 libraries…", cancellable: true));
        live.Notice("""{"type": "app_lock", "event": "progress", "id": "lock2", "words": "Installing 3 libraries…", "step": "pandas", "percent": 40, "cancellable": true}""");
        overlay.Render();

        Assert.Equal(2, overlay.FindAll(".app-lock-item").Count);
        Assert.Contains("pandas", overlay.Find("[data-lock=lock2]").TextContent);
        Assert.Equal("40", overlay.Find("[data-lock=lock2] progress").GetAttribute("value"));

        live.Notice("""{"type": "app_lock", "event": "end", "id": "lock1", "words": "Opening larkfield…"}""");
        overlay.Render();
        Assert.True(held.IsLocked);
        Assert.Single(overlay.FindAll(".app-lock-item"));
    }

    [Fact]
    public void CancelAsksTheServerToStopTheOperation()
    {
        var held = Lock();
        held.ShowAfter = TimeSpan.Zero;
        var overlay = Render<AppLockOverlay>();
        Get<LiveUpdates>().Notice(Start("lock2", "Installing 3 libraries…", cancellable: true));
        overlay.Render();

        overlay.Find(".app-lock-cancel").Click();

        overlay.WaitForAssertion(() => Assert.Contains(_server.Asked, a => a.Route == "POST /app/locks/lock2/cancel"));
    }

    [Fact]
    public void AFailureLetsGoWithItsOneSentence()
    {
        var held = Lock();
        var notes = Get<Notes>();
        Render<AppLockOverlay>();
        var live = Get<LiveUpdates>();
        live.Notice(Start("lock1", "Opening larkfield…"));

        live.Notice("""{"type": "app_lock", "event": "end", "id": "lock1", "words": "Opening larkfield…", "error": "The folder is not there."}""");

        Assert.False(held.IsLocked);
        Assert.Contains(notes.Shown, n => n.Error is Api.ApiException { Refusal.Error: "The folder is not there." });
    }
}
