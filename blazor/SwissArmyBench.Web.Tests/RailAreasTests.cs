using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Layout;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The rail draws a built-in area only while the backend says it is relevant (the owner, 2026-11-29: "Show
/// when relevant"), follows the notices that change it, and the palette keeps every one, with the way to make one
/// relevant (Connect to releases). Made-up areas only.</summary>
public sealed class RailAreasTests : AppTestContext
{
    private const string NotConnected = """
        {"areas": [
          {"area": "scm", "name": "Releases", "icon": "tag", "mark": "/git/mark", "when": "the open project is connected to a repository",
           "shown": false, "action": {"title": "Connect to releases", "to": "x-scm"}},
          {"area": "powerbi", "name": "Power BI", "icon": "powerbi", "panel": "/powerbi/panel", "shown": false}]}
        """;

    private const string Connected = """
        {"areas": [
          {"area": "scm", "name": "Releases", "icon": "tag", "mark": "/git/mark", "shown": true},
          {"area": "powerbi", "name": "Power BI", "icon": "powerbi", "panel": "/powerbi/panel", "shown": false}]}
        """;

    private readonly CannedServer _server = new CannedServer()
        .Answer("GET /rail", """{"labels": true}""")
        .Answer("GET /app/areas", NotConnected)
        .Answer("GET /app/modes", """{"modes": []}""");

    public RailAreasTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
    }

    [Fact]
    public async Task AnAreaShowsOnlyWhenRelevantAndThePaletteKeepsEveryOneAsync()
    {
        var state = Get<RailState>();
        await state.StartAsync();
        var rail = Render<Rail>();

        var areas = rail.FindAll(".nav-rail-item").Select(a => a.GetAttribute("data-area")).ToList();
        Assert.DoesNotContain("scm", areas);
        Assert.DoesNotContain("powerbi", areas);
        var palette = Get<Commands>().All();
        Assert.Contains(palette, c => c.Group == "Go to" && c.Title == "Releases");
        Assert.Contains(palette, c => c.Group == "Go to" && c.Title == "Power BI");
        Assert.Contains(palette, c => c.Title == "Connect to releases");
        Assert.Equal("Connect to releases", Assert.Single(state.Actions).Title);

        // The project connected: the backend says so and the rail follows the notice at once.
        _server.Answer("GET /app/areas", Connected);
        Get<LiveUpdates>().Notice("""{"type": "sync_changed"}""");
        rail.WaitForAssertion(() => Assert.NotNull(rail.Find(".nav-rail-item[data-area=scm]")));
        Assert.Empty(rail.FindAll(".nav-rail-item[data-area=powerbi]"));
        Assert.Empty(state.Actions);
        Assert.DoesNotContain(Get<Commands>().All(), c => c.Title == "Connect to releases");
    }
}
