using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.SessionLog;
using SwissArmyBench.Web.Pages.Session;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>History's live log of this sitting (the Session page was; the visual review's findings 3 and 28): Everyone first and by default, so the person's
/// own work shows; Where names the page by its own name, linked, never the internal word. Made-up entries.</summary>
public sealed class SessionPageTests : AppTestContext
{
    private const string Log = """
        {"entries": [
          {"id": 2, "time": "2026-11-29T09:31:00+00:00", "actor": "user", "action": "sql_file_run", "what": "Ran top_customers.sql into top_customers", "area": "scripts"},
          {"id": 1, "time": "2026-11-29T09:30:00+00:00", "actor": "user", "action": "open_grid", "what": "Opened orders in a tab", "area": "grids",
           "target": {"place": "grid", "grid": "g1"}}],
         "who": "both", "follow": true, "counts": {"agent": 0, "user": 2}}
        """;

    private readonly CannedServer _server = new CannedServer().Answer("GET /session-log", Log);

    public SessionPageTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<SessionLogClient>();
        Services.AddScoped<SwissArmyBench.Web.Api.History.HistoryClient>();
        Services.AddScoped<SwissArmyBench.Web.Api.Git.GitClient>();
    }

    [Fact]
    public void EveryoneIsTheDefaultAndWhereIsThePagesOwnName()
    {
        var page = Render<SessionPage>();

        page.WaitForAssertion(() => Assert.Equal(2, page.FindAll(".session-log tbody tr").Count));
        var pressed = page.Find("[role=radiogroup] [aria-pressed=true]");
        Assert.Equal("Everyone", pressed.TextContent);
        var where = page.FindAll(".session-where a");
        Assert.Equal(["Scripts", "Tables"], where.Select(w => w.TextContent).ToArray());
        Assert.Equal("tables", where[1].GetAttribute("href"));
    }

    [Theory]
    [InlineData("grids", "Tables")]
    [InlineData("apps", "Canvas")]
    [InlineData("variables", "Environment")]
    [InlineData("project", "Home")]
    public void AnAreaIsNamedAsTheRailNamesIt(string area, string name) => Assert.Equal(name, SessionPage.WhereOf(area));
}
