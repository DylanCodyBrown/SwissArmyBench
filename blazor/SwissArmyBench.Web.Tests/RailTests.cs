using Bunit;

using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Layout;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

public sealed class RailTests : AppTestContext
{
    [Fact]
    public void TheAreasAreInTheClassicOrderAndTheCurrentOneIsMarked()
    {
        Get<NavigationManager>().NavigateTo("workbench");
        var rail = Render<Rail>();

        var areas = rail.FindAll(".nav-rail-item").Select(a => a.GetAttribute("data-area")).ToList();
        Assert.Equal(["projects", "connections", "apis", "environment", "data", "erd", "scripts", "notebooks"], areas.Take(8));
        Assert.DoesNotContain("grids", areas); // the Tables page went into the Workbench (2026-12-03)
        Assert.Equal("page", rail.Find(".nav-rail-item[data-area=scripts]").GetAttribute("aria-current"));
        Assert.Equal("Workbench", rail.Find(".nav-rail-item[data-area=scripts]").GetAttribute("aria-label"));
        // Canvas and Widgets only while a mode offers them.
        Assert.DoesNotContain("canvas", areas);
        Assert.All(rail.FindAll(".nav-rail-item"), a => Assert.False(string.IsNullOrEmpty(a.GetAttribute("aria-label"))));
    }

    [Fact]
    public void TheOldTablesAndGridsAddressesMarkTheWorkbench()
    {
        Get<NavigationManager>().NavigateTo("grids?grid=g1");
        var rail = Render<Rail>();

        Assert.Equal("page", rail.Find(".nav-rail-item[data-area=scripts]").GetAttribute("aria-current"));
    }

    [Fact]
    public async Task TheRailLetsGoOfItsEventsWhenItClosesAsync()
    {
        var state = Get<RailState>();
        var rail = Render<Rail>();
        Assert.Equal(1, Subscribers(state, nameof(RailState.Changed)));

        await DisposeComponentsAsync();

        Assert.Equal(0, Subscribers(state, nameof(RailState.Changed)));
        Assert.NotNull(rail);
    }
}
