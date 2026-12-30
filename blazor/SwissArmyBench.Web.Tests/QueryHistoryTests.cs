using System.Globalization;

using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Connections;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Api.QueryHistory;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Components.QueryHistory;
using SwissArmyBench.Web.Pages.Connections;
using SwissArmyBench.Web.Pages.Grids.Query;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The query history (the owner, 2026-11-29: "a query history and tie it to a table so when a project and its
/// tables are reopened we can read the SQL that created that table and how out of date it is"): a table's query panel
/// with its maker and the three lines, the tab's out-of-date mark, the Queries window's History tab, and the diff side
/// by side, Git style ("I want a side by side diff" / "Git style with highlights").</summary>
public sealed class QueryHistoryTests : AppTestContext
{
    private const string Entry = """
        {"id": "a1b2c3d4e5f6", "ran_at": "2026-11-26T09:00:00.000Z", "text": "SELECT * FROM orders WHERE region = 'North'",
         "language": "sql", "connection": null, "source": {"kind": "file", "path": "scripts/north.sql", "line": 2},
         "who": "user", "ms": 12, "rows": 1, "error": null, "table": "north", "first_line": "SELECT * FROM orders WHERE region = 'North'",
         "from": "north.sql, line 2", "ago": "3 days ago", "made": true}
        """;

    private readonly CannedServer _server = new();

    public QueryHistoryTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<ApiClient>();
        Services.AddScoped<QueryHistoryClient>();
        Services.AddScoped<QueriesClient>();
        Services.AddScoped<GridsClient>();
        Services.AddScoped<Api.Workbench.ScriptIdeClient>();
    }

    private static string Table(bool stale) => $$"""
        {"table": "north", "entry": {{Entry}}, "formatted": "SELECT\n  *\nFROM orders", "maker": "Made by north.sql, line 2",
         "script": "/made/up/sales/scripts/north.sql", "checked_at": null, "runs": 2,
         "lines": [{"kind": "ran", "words": "Ran 3 days ago", "stale": false},
                   {"kind": "script", "words": "north.sql changed since this ran", "stale": {{(stale ? "true" : "false")}}},
                   {"kind": "source", "words": "The source has newer data (orders.csv changed 2 hours after this ran)", "stale": {{(stale ? "true" : "false")}}}],
         "stale": {{(stale ? "true" : "false")}}, "reason": "north.sql changed since this ran"}
        """;

    [Fact]
    public void A_query_table_says_who_made_it_and_how_out_of_date_it_is()
    {
        _server.Answer("GET /queries/table/north", Table(true));
        var shown = Render<QueryShown>(p => p.Add(q => q.Sql, "SELECT * FROM orders").Add(q => q.Table, "north"));
        shown.WaitForAssertion(() => Assert.Equal("Made by north.sql, line 2", shown.Find(".query-made-by").TextContent));
        var lines = shown.FindAll(".query-stale-line");
        Assert.Equal(["Ran 3 days ago", "north.sql changed since this ran", "The source has newer data (orders.csv changed 2 hours after this ran)"],
            lines.Select(l => l.TextContent));
        Assert.False(lines[0].ClassList.Contains("stale")); // the time always shows; it is not a reason by itself
        Assert.True(lines[1].ClassList.Contains("stale") && lines[2].ClassList.Contains("stale"));
        Assert.NotNull(shown.Find(".query-open-script"));
        Assert.NotNull(shown.Find(".query-diff-button"));
        Assert.NotNull(shown.Find(".query-copy"));
        Assert.NotNull(shown.Find(".query-run-again"));
        Assert.NotNull(shown.Find(".query-history-button"));

        _server.Answer("POST /queries/table/north/check", Table(false));
        shown.Find(".query-check").Click();
        shown.WaitForAssertion(() => Assert.Empty(shown.FindAll(".query-stale-line.stale")));
    }

    [Fact]
    public void A_table_with_no_run_in_the_history_shows_its_query_only()
    {
        var shown = Render<QueryShown>(p => p.Add(q => q.Sql, "SELECT 1").Add(q => q.Table, "one"));
        Assert.Empty(shown.FindAll(".query-made"));
        Assert.Equal("SELECT 1", shown.Find(".query-shown-sql").TextContent);
    }

    [Fact]
    public void An_out_of_date_output_carries_a_mark_with_the_reason()
    {
        var toggle = Render<OutputToggle>(p => p
            .Add(x => x.Side, OutputToggle.OutputSide)
            .Add(x => x.Ran, true)
            .Add(x => x.Stale, true));
        var mark = toggle.Find(".output-toggle-output .tab-stale");
        Assert.Equal("Out of date: the script changed since it ran", mark.GetAttribute("aria-label"));
        Assert.StartsWith("Out of date: the script changed since it ran.", toggle.Find(".output-toggle-output").GetAttribute("title"), StringComparison.Ordinal);
    }

    [Fact]
    public void A_table_out_of_date_by_its_source_says_the_query_historys_reason()
    {
        var toggle = Render<OutputToggle>(p => p
            .Add(x => x.Side, OutputToggle.OutputSide)
            .Add(x => x.Ran, true)
            .Add(x => x.StaleWhy, "north.sql changed since this ran"));
        var mark = toggle.Find(".output-toggle-output .tab-stale");
        Assert.Equal("Out of date: north.sql changed since this ran", mark.GetAttribute("title"));
    }

    [Fact]
    public void The_diff_is_side_by_side_git_style_with_each_side_labelled()
    {
        var diff = new HistoryDiff(
            new DiffSide("As it ran", DateTime.UtcNow.AddHours(-3).ToString("o", CultureInfo.InvariantCulture), "SELECT * FROM orders WHERE region = 'North'\n", "a1b2c3d4e5f6"),
            new DiffSide("north.sql now", null, "SELECT * FROM orders WHERE region = 'South'\n", Path: "/made/up/north.sql"),
            "north.sql", "sql", 1, 1, "1 line added, 1 removed");
        var shown = Render<QueryDiff>(p => p.Add(d => d.Diff, diff));
        Assert.Contains("1 line added, 1 removed", shown.Find(".query-diff-count").TextContent, StringComparison.Ordinal);
        Assert.Equal("+1", shown.Find(".query-diff-count .added").TextContent);
        Assert.Equal("−1", shown.Find(".query-diff-count .removed").TextContent);
        Assert.StartsWith("As it ran", shown.Find(".side-left").TextContent, StringComparison.Ordinal);
        Assert.Contains("ago", shown.Find(".side-left").TextContent, StringComparison.Ordinal);
        Assert.Equal("north.sql now", shown.Find(".side-right").TextContent);
        Assert.False(shown.Find(".diff-inline input").HasAttribute("checked")); // side by side by default
        Assert.NotNull(shown.Find(".diff-next"));
        Assert.NotNull(shown.Find(".diff-previous"));
        Assert.Contains("inline", shown.Find(".query-diff-narrow").TextContent, StringComparison.Ordinal);
        // Monaco's diff editor made Git style: the highlights, the markers, every space, the folds.
        var made = JSInterop.Invocations.Where(i => i.Identifier == "createDiff").ToList();
        Assert.NotEmpty(made);
        Assert.Contains("git = True", made[0].Arguments[1]?.ToString() ?? string.Empty, StringComparison.Ordinal);
        shown.Find(".diff-inline input").Change(true);
        Assert.True(shown.Find(".query-diff-sides").HasAttribute("hidden"));
    }

    [Fact]
    public void The_history_tab_lists_the_runs_with_filters_and_opens_one()
    {
        _server.Answer("GET /queries/history", $$"""{"entries": [{{Entry}}], "count": 1, "kept_in": "project", "connections": ["Warehouse"]}""");
        var tab = Render<QueryHistoryTab>();
        tab.WaitForAssertion(() => Assert.Single(tab.FindAll(".history-row")));
        Assert.Equal("1 run kept in this project", tab.Find(".history-kept").TextContent);
        var row = tab.Find(".history-row");
        Assert.Contains("north.sql, line 2", row.TextContent, StringComparison.Ordinal);
        Assert.Contains("3 days ago", row.TextContent, StringComparison.Ordinal);
        Assert.Equal("north", tab.Find(".history-table-link").TextContent);
        tab.Find(".filter-made").Click();
        tab.WaitForAssertion(() => Assert.Equal("true", tab.Find(".filter-made").GetAttribute("aria-pressed")));
        Assert.True(_server.Asked.Count(a => a.Route == "GET /queries/history") >= 2);
        tab.Find(".history-row").Click();
        Assert.Contains("'North'", tab.Find(".history-detail pre").TextContent, StringComparison.Ordinal);
        Assert.NotNull(tab.Find(".history-detail .query-copy"));
    }
}
