using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Pages.Grids.Query;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>The open project's tables being read again in the background as it opened (2026-12-01: the open answers
/// first; a connection's tables follow, each its own child process): a tab each that says so until it arrives.</summary>
public partial class GridsPage
{
    private IReadOnlyList<string> _reading = [];

    /// <summary>The tables the project is still reading again (GET /project's problems of the loading kind).</summary>
    private async Task LoadReadingAsync()
    {
        try
        {
            var answer = await Api.GetAsync<ProjectAnswer>("/project");
            _reading = answer.Project?.Problems?.Where(p => p.Fix.Kind == FixRow.LoadingKind).Select(p => p.Table).ToList() ?? [];
        }
        catch (ApiException)
        {
            // The tabs being read are a convenience: each arrives as its own tab either way.
            _reading = [];
        }
    }
}
