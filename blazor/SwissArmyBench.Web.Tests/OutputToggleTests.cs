using Bunit;

using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Components;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Script | Output slider (the owner, 2026-12-03: "a slider at the top here and we can switch between the
/// IDE script view and the output"; "Make sure that toggle at the top looks good"): a radio group, its thumb on the
/// side shown, Left and Right switch, the hover says how to make an output that never ran.</summary>
public sealed class OutputToggleTests : AppTestContext
{
    [Fact]
    public void It_is_a_radio_group_with_the_side_shown_checked()
    {
        var toggle = Render<OutputToggle>(p => p.Add(x => x.Side, OutputToggle.ScriptSide));
        var group = toggle.Find(".output-toggle");
        Assert.Equal("radiogroup", group.GetAttribute("role"));
        Assert.Equal("script", group.GetAttribute("data-side"));
        Assert.Equal("true", toggle.Find(".output-toggle-script").GetAttribute("aria-checked"));
        Assert.Equal("false", toggle.Find(".output-toggle-output").GetAttribute("aria-checked"));
        Assert.Equal("0", toggle.Find(".output-toggle-script").GetAttribute("tabindex")); // one stop for Tab
        Assert.Equal("-1", toggle.Find(".output-toggle-output").GetAttribute("tabindex"));
    }

    [Fact]
    public void Never_run_its_output_says_to_run_the_file()
    {
        var toggle = Render<OutputToggle>(p => p.Add(x => x.Side, OutputToggle.ScriptSide).Add(x => x.Ran, false));
        Assert.Equal("Run the file (F5) to see its output", toggle.Find(".output-toggle-output").GetAttribute("title"));
        Assert.Equal("false", toggle.Find(".output-toggle-output").GetAttribute("data-ran"));
        Assert.Empty(toggle.FindAll(".tab-stale"));
    }

    [Fact]
    public void A_click_and_the_arrow_keys_pick_a_side()
    {
        var picked = new List<string>();
        var toggle = Render<OutputToggle>(p => p.Add(x => x.Side, OutputToggle.ScriptSide).Add(x => x.OnChange, side => picked.Add(side)));
        toggle.Find(".output-toggle-output").Click();
        toggle.Find(".output-toggle").KeyDown(new KeyboardEventArgs { Key = "ArrowLeft" });
        toggle.Find(".output-toggle").KeyDown(new KeyboardEventArgs { Key = "ArrowRight" });
        Assert.Equal(["output", "output"], picked); // the side shown (Script) is never picked again
    }

    [Fact]
    public void A_notebook_names_its_output_tables()
    {
        var toggle = Render<OutputToggle>(p => p.Add(x => x.Side, OutputToggle.OutputSide).Add(x => x.OutputWord, "Tables").Add(x => x.Ran, true));
        Assert.Contains("Tables", toggle.Find(".output-toggle-output").TextContent, StringComparison.Ordinal);
        Assert.Equal("output", toggle.Find(".output-toggle").GetAttribute("data-side"));
    }
}
