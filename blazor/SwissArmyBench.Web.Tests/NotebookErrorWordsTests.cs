using System.Text.Json;

using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Pages.Workbench;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>An error's words in the Workbench (the owner, 2026-11-29): a notebook's In your code names the cell by
/// its own number and name, never its run's number (finding 8); a script's fixes are a script's: Go to the first use
/// finds the name's first line (finding 10). Made-up code.</summary>
public sealed class NotebookErrorWordsTests : AppTestContext
{
    private static JsonElement Detail(string fixKind) => JsonDocument.Parse($$"""
        {"where": "cell [13], line 2", "chain": [{"type": "NameError", "message": "name 'totl' is not defined", "hint": "",
          "relation": null, "notes": [], "group": [], "your_frame": 0, "title": "", "explanation": "",
          "frames": [{"where": "cell", "cell": 13, "file": null, "module": "", "function": "<module>", "line": 2, "col": 1,
                      "code": "print(totl)", "values": [], "locals": []}],
          "fixes": [{"kind": "{{fixKind}}", "title": "Go to the first use of 'totl'", "name": "totl"}]}]}
        """).RootElement;

    public NotebookErrorWordsTests()
    {
        Services.AddScoped<Api.Workbench.WorkbenchClient>();
        Services.AddScoped<State.PythonSession>();
    }

    [Fact]
    public void InYourCodeNamesTheCellByItsOwnNumberAndName()
    {
        var panel = Render<ErrorPanel>(p => p
            .Add(e => e.Detail, Detail("define"))
            .Add(e => e.CellNamed, run => run == 13 ? "#2 load orders" : null));

        Assert.Equal("In your code: cell #2 load orders, line 2", panel.Find(".wb-err-where").TextContent.Trim());
        Assert.DoesNotContain("[13]", panel.Markup);
    }

    [Fact]
    public void WithNoNotebookTheServersWordsStand()
    {
        var panel = Render<ErrorPanel>(p => p.Add(e => e.Detail, Detail("define")));

        Assert.Equal("In your code: cell [13], line 2", panel.Find(".wb-err-where").TextContent.Trim());
    }

    [Fact]
    public void AScriptsGoToFixFindsTheNamesFirstLine()
    {
        var panel = Render<ErrorPanel>(p => p.Add(e => e.Detail, Detail("goto")));

        Assert.Contains("Go to the first use of 'totl'", panel.Find(".wb-err-fixes button").TextContent);
        Assert.Equal(3, ScriptView.FirstUse("total = 1\n# a total\nprint(totl)\ntotl\n", "totl"));
        Assert.Null(ScriptView.FirstUse("totals = 1\n", "total"));
    }
}
