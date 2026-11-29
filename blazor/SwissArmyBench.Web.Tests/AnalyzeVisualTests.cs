using System.Text.Json;

using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Analyze;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Pages.Analyze;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Analyze page's visual fixes (the owner, 2026-11-29): no promise of a sample on the empty page
/// (finding 5), a fresh form asks for the best-fitting table and a misfit offers one (13), and a result's card
/// grows to its content with Show more past a long limit (27). Made-up tables.</summary>
public sealed class AnalyzeVisualTests : AppTestContext
{
    private const string Plan = """
        {"analysis": "benford", "label": "Do the first digits look natural?", "name": "Benford", "get": "", "rows": 24,
         "table": "customers", "slots": [], "options": [], "columns": {}, "settings": {},
         "missing": "Nothing in customers fits amounts.", "ready": false, "cautions": [], "gone": [], "refused": [],
         "fixes": [], "sentence": null, "grid": "g1", "dataset": "customers", "table_label": "customers", "steps": 0,
         "remembered": false, "one_row_per": "One row per amount.", "instead_grid": "g2", "instead_label": "orders"}
        """;

    private readonly CannedServer _server = new CannedServer()
        .Answer("GET /analyze", """{"groups": ["Describe"], "analyses": [], "tables": [], "current": null}""")
        .Answer("GET /cards", """{"cards": []}""")
        .Answer("POST /analyze/plan", Plan);

    public AnalyzeVisualTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<AnalyzeClient>();
        Services.AddScoped<BoardClient>();
        Services.AddScoped<GridsClient>();
    }

    [Fact]
    public void TheEmptyPagePromisesNoSample()
    {
        var page = Render<AnalyzePage>();
        page.WaitForElement(".empty-state");

        var words = page.Find(".empty-state p").TextContent;
        Assert.DoesNotContain("sample", words, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("No table is open", words);
    }

    [Fact]
    public void AFreshFormAsksForTheBestTableAndAMisfitOffersOneThatFits()
    {
        var form = Render<AnalyzeForm>(p => p.Add(f => f.Analysis, "benford").Add(f => f.Table, "g1").Add(f => f.Best, true));
        form.WaitForElement(".analyze-instead");

        var asked = _server.Asked.First(a => a.Route == "POST /analyze/plan").Body;
        Assert.True(JsonDocument.Parse(asked).RootElement.GetProperty("best").GetBoolean());
        var offer = form.Find(".analyze-instead button");
        Assert.Equal("Use orders instead", offer.TextContent.Trim());

        offer.Click();
        var again = JsonDocument.Parse(_server.Asked.Last(a => a.Route == "POST /analyze/plan").Body).RootElement;
        Assert.Equal("g2", again.GetProperty("table").GetString());
        Assert.False(again.GetProperty("best").GetBoolean());
    }

    [Fact]
    public void ANamedTableIsNotSwapped()
    {
        var form = Render<AnalyzeForm>(p => p.Add(f => f.Analysis, "benford").Add(f => f.Table, "g1"));
        form.WaitForElement(".analyze-instead");

        var asked = JsonDocument.Parse(_server.Asked.First(a => a.Route == "POST /analyze/plan").Body).RootElement;
        Assert.False(asked.GetProperty("best").GetBoolean());
    }

    [Fact]
    public void AResultsNoteGrowsToItsContentWithShowMorePastTheLimit()
    {
        var card = new BoardCard
        {
            Id = "c1",
            Kind = "note",
            Title = "Furthest from expected",
            Body = "| digit | chi-square |\n|---|---|\n| 1 | 2.5 |",
            Size = JsonSerializer.SerializeToElement(new { w = 6, h = 10 }),
        };
        var view = Render<BoardCardView>(p => p.Add(c => c.Card, card));

        var article = view.Find("article.board-card");
        Assert.Contains("grows", article.ClassList);
        Assert.Contains("min-height", article.GetAttribute("style"));
        Assert.Empty(view.FindAll(".board-card-more"));

        view.InvokeAsync(() => view.Instance.Tall(true));
        Assert.Contains("clipped", view.Find(".board-card-body").ClassList);
        view.Find(".board-card-more").Click();
        Assert.DoesNotContain("clipped", view.Find(".board-card-body").ClassList);
        Assert.Equal("Show less", view.Find(".board-card-more").TextContent.Trim());
    }

    [Fact]
    public void AChartKeepsTheHeightItWasGiven()
    {
        var card = new BoardCard { Id = "c2", Kind = "plotly", Title = "Digits", Body = "{}", Size = JsonSerializer.SerializeToElement(new { w = 6, h = 10 }) };
        var view = Render<BoardCardView>(p => p.Add(c => c.Card, card));

        Assert.DoesNotContain("grows", view.Find("article.board-card").ClassList);
        Assert.DoesNotContain("min-height", view.Find("article.board-card").GetAttribute("style"));
    }
}
