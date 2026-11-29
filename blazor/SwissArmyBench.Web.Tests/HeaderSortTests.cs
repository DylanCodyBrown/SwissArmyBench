using System.Text.Json;

using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Pages.Grids;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The headers' arrows show the table's one sort step, the one a header click edits (the visual review's
/// finding 6). Made-up steps.</summary>
public sealed class HeaderSortTests
{
    private static GridStep Step(string kind, string parameters = "{}", bool enabled = true) =>
        new() { Kind = kind, Params = JsonDocument.Parse(parameters).RootElement, Enabled = enabled };

    [Fact]
    public void TheLastSortStepWithTheSameColumnsAfterItIsTheOne()
    {
        IReadOnlyList<GridStep> steps =
        [
            Step("filter"),
            Step("sort", """{"keys": [["amount", "desc"], ["id", "asc"]]}"""),
            Step("limit", """{"n": 10}"""),
        ];

        var keys = HeaderSort.Keys(steps);

        Assert.Equal(2, keys.Count);
        Assert.Equal(["amount", "desc"], keys[0]);
        Assert.Equal(["id", "asc"], keys[1]);
    }

    [Fact]
    public void ASortBeforeAStepThatChangesTheColumnsIsNotTheHeaders()
    {
        Assert.Empty(HeaderSort.Keys([Step("sort", """{"keys": [["amount", "desc"]]}"""), Step("columns")]));
        Assert.Empty(HeaderSort.Keys([Step("sort", """{"keys": [["amount", "desc"]]}""", enabled: false)]));
        Assert.Empty(HeaderSort.Keys([]));
    }
}
