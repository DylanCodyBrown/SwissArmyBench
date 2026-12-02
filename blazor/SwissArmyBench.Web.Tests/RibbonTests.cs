using Bunit;

using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Pages.Grids;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Tables page's logic: which Column tools apply to the selected columns, and why not.</summary>
public sealed class RibbonTests : AppTestContext
{
    private static readonly GridInfo _orders = new()
    {
        Grid = "g1",
        Dataset = "orders",
        Title = "orders",
        Columns =
        [
            new GridColumn { Name = "amount", Type = "DOUBLE" },
            new GridColumn { Name = "status", Type = "VARCHAR" },
            new GridColumn { Name = "ordered", Type = "DATE" },
        ],
    };

    private IRenderedComponent<Ribbon> Ribbon(params string[] selected) =>
        Render<Ribbon>(p => p
            .Add(x => x.Info, _orders)
            .Add(x => x.Selection, new GridSelection(selected.Length > 0 ? "columns" : "none", null, selected)));

    private static string? Reason(IRenderedComponent<Ribbon> ribbon, string tool)
    {
        var button = ribbon.Find($"[data-tool={tool}]");
        return button.HasAttribute("disabled") ? button.GetAttribute("title") : null;
    }

    [Fact]
    public void NoColumnSelectedSaysSoOnEveryColumnTool()
    {
        var ribbon = Ribbon();

        Assert.Equal("Select a column first.", Reason(ribbon, "col-sort-asc"));
        Assert.Equal("Select a column first.", Reason(ribbon, "col-filter"));
        Assert.Empty(ribbon.FindAll("[data-tool=filter]")); // Filter is the Column row's alone (2026-12-02)
        // The row says what to do, not only the tooltips (the visual review's finding 14).
        Assert.Equal("Click a column header to use these", ribbon.Find(".ribbon-target.hint").TextContent);
    }

    [Fact]
    public void TheTableRowLabelsTheMostUsedAndPutsTheRestInMore()
    {
        var ribbon = Ribbon();

        var shown = ribbon.FindAll("[data-row=table] .ribbon-btn").Select(b => b.GetAttribute("data-tool") ?? "more").ToArray();
        Assert.Equal(["sort", "steps", "export", "code", "more"], shown);
        Assert.Equal("More", ribbon.Find(".ribbon-more .ribbon-label").TextContent);

        ribbon.Find(".ribbon-more").Click();

        var more = ribbon.FindAll(".context-menu .menu-item[data-tool]").Select(b => b.GetAttribute("data-tool")).ToArray();
        Assert.Contains("keyfinder", more);
        Assert.Contains("connection", more);
        // One button for one thing (2026-12-02): Filter, Rename and Group by are the Column row's; Relationships
        // the ERD's.
        Assert.DoesNotContain("filter", more);
        Assert.DoesNotContain("rename", more);
        Assert.DoesNotContain("group_by", more);
        Assert.DoesNotContain("relationships", more);
    }

    [Fact]
    public void BucketTakesOnlyANumberOrADate()
    {
        Assert.Equal("Number or date columns only.", Reason(Ribbon("status"), "col-bucket"));
        Assert.Null(Reason(Ribbon("amount"), "col-bucket"));
        Assert.Null(Reason(Ribbon("ordered"), "col-bucket"));
    }

    [Fact]
    public void SeveralColumnsSortTogetherButFilterOneAtATime()
    {
        var ribbon = Ribbon("amount", "status", "ordered");

        Assert.Null(Reason(ribbon, "col-sort-desc"));
        Assert.Equal("Select one column.", Reason(ribbon, "col-filter"));
        Assert.Equal("amount, status +1", ribbon.Find(".ribbon-target").TextContent);
    }

    [Fact]
    public void CleanTextNeedsATextColumn()
    {
        Assert.Equal("Select a text column.", Reason(Ribbon("amount"), "col-clean"));
        Assert.Null(Reason(Ribbon("amount", "status"), "col-clean"));
    }

    [Fact]
    public void EveryButtonHasAnAccessibleName()
    {
        Assert.All(Ribbon().FindAll("button"), b => Assert.False(string.IsNullOrWhiteSpace(b.GetAttribute("aria-label"))));
    }

    [Fact]
    public void ProfilesInHeadersIsAColumnToolPressedWhileOn()
    {
        var off = Ribbon().Find("[data-tool=col-profiles]");
        Assert.Null(off.GetAttribute("aria-pressed"));
        Assert.Null(off.GetAttribute("disabled"));

        var on = Render<Ribbon>(p => p
            .Add(x => x.Info, _orders)
            .Add(x => x.Selection, GridSelection.None)
            .Add(x => x.ProfilesOn, true)).Find("[data-tool=col-profiles]");
        Assert.Equal("true", on.GetAttribute("aria-pressed"));
        Assert.Equal("Hide the column profiles in the headers", on.GetAttribute("title"));
    }
}
