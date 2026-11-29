using Bunit;

using Microsoft.AspNetCore.Components;
using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Pages.Grids;
using SwissArmyBench.Web.Pages.Home;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>One header, one main (the visual review's findings 11 and 26): the shared header's name on the left and
/// actions on the right; the Tables page's header with the project's actions but no Close (closing the project is
/// Home's project card's); Home's summary with one accent main action and the tour as a quiet link. Made-up
/// project.</summary>
public sealed class PageHeaderTests : AppTestContext
{
    private readonly CannedServer _server = new CannedServer()
        .Answer("GET /project", """{"project": {"name": "Made up store", "path": "/made-up/store", "type": "bi", "dirty": true, "autosave": true}, "loose": false}""");

    public PageHeaderTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<ExportsClient>();
    }

    [Fact]
    public void TheHeaderNamesThePageLeftAndItsActionsRight()
    {
        RenderFragment actions = b => b.AddMarkupContent(0, "<button class=\"btn primary\">Go</button>");
        var header = Render<AreaHeader>(p => p.Add(h => h.Title, "Session").Add(h => h.Icon, "session").Add(h => h.ChildContent, actions));

        Assert.Equal("Session", header.Find("h1.area-page-title .page-header-title").TextContent);
        Assert.Single(header.FindAll(".area-page-actions .btn.primary"));
    }

    [Fact]
    public async Task TheTablesHeaderHasTheProjectsActionsButNoCloseAsync()
    {
        await Get<ProjectState>().RefreshAsync();
        var group = Render<ProjectGroup>();

        Assert.Equal("Tables", group.Find(".page-header-title").TextContent);
        Assert.Contains("Made up store ●", group.Find(".project-name").TextContent);
        var buttons = group.FindAll(".area-page-actions button").Select(b => b.TextContent.Trim()).ToList();
        Assert.Contains("Save", buttons);
        Assert.DoesNotContain(buttons, b => b.StartsWith("Close", StringComparison.Ordinal));
    }

    [Fact]
    public void HomesSummaryHasOneMainActionAndAQuietTour()
    {
        var summary = new ProjectSummary(new SummaryProject("Made up store", "/made-up/store", "bi", "Analysis", "local", Dirty: true, Autosave: true));
        var view = Render<SummarySections>(p => p.Add(s => s.Summary, summary));

        Assert.Single(view.FindAll(".summary-head .btn.primary"));
        Assert.Empty(view.FindAll(".summary-head .tour-btn.primary"));
        Assert.Single(view.FindAll(".summary-head button"), b => b.TextContent.Contains("Close project", StringComparison.Ordinal));
    }
}
